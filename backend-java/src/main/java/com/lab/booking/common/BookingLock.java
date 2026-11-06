package com.lab.booking.common;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.util.Collections;
import java.util.UUID;

/**
 * 预约防超卖分布式锁（Redis SET NX PX + Lua 比对释放）。
 *
 * ③ 阶段改造：createBooking 的冲突矩阵原本是"先查后插、无锁"，并发下多个请求
 * 可能同时通过全部检查、再一起 INSERT（② 压测复现了四类超卖）。这里用互斥锁把
 * "检查 + 插入"临界区按两个维度串行化：
 *   - 用户锁 booking:lock:user:{id}:{date}：保证一人一时段一单（跨实验室也生效）；
 *   - 实验室锁 booking:lock:lab:{id}:{date}：保证整间互斥、设备库存、聚合容量、
 *     实验室↔设备双向互斥（同实验室所有规则共享一把锁，粒度足够细——跨日期、
 *     跨实验室的预约互不阻塞）。
 * 锁内仍然执行原有 selectCount 检查——MySQL 是唯一数据源，语义以库为准，
 * 锁只负责消灭并发窗口。没有计数器，也就没有 Redis/MySQL 计数漂移问题。
 *
 * 为什么不用 DECR/SETNX 计数器：预约时段是任意 HH:mm 的半开区间，计数器必须把
 * 时间量化成固定桶，桶边界上的"首尾相接"预约会共享同一个桶而被误判冲突
 * （破坏"首尾相接不冲突"的语义）。锁方案对任意区间都精确。
 *
 * 加锁顺序固定 user → lab（避免死锁）；锁带 10s TTL（临界区只有几个 SELECT +
 * 1 个 INSERT，毫秒级），正常路径 finally 里用 Lua 比对 token 释放，进程崩溃
 * 时靠 TTL 自动释放，不会永久卡死。抢锁超时（排队太长）按"系统繁忙"拒绝。
 * Redis 不可用（VM 没开/网络断）时按 fail-open 降级：打 WARN 后退回无锁检查，
 * 预约功能不中断（超卖风险回到改造前水平）。配合 RedisBreaker：连续失败熔断
 * 打开后直接跳过 Redis（不再每次白付 2s 命令超时），冷却期满半开探测恢复。
 */
@Component
public class BookingLock {

    private static final Logger log = LoggerFactory.getLogger(BookingLock.class);

    /** 锁 TTL：临界区毫秒级，10s 足够覆盖偶发慢查询；崩溃后靠 TTL 自动释放 */
    private static final Duration LOCK_TTL = Duration.ofSeconds(10);
    /** 抢锁最长等待：并发排队的请求在这个窗口内轮询重试，超时按"系统繁忙"拒绝 */
    private static final long ACQUIRE_TIMEOUT_MS = 5000;
    private static final long ACQUIRE_RETRY_INTERVAL_MS = 20;

    /** 释放锁的 Lua：比对 token 才删——A 的锁过期被 B 抢到后，A 不能把 B 的锁删掉 */
    private static final DefaultRedisScript<Long> RELEASE_SCRIPT = new DefaultRedisScript<>(
            "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end",
            Long.class);

    private final StringRedisTemplate redis;
    private final RedisBreaker breaker;
    private final boolean failOpen;

    public BookingLock(StringRedisTemplate redis,
                       RedisBreaker breaker,
                       @Value("${app.booking.redis-lock.fail-open:true}") boolean failOpen) {
        this.redis = redis;
        this.breaker = breaker;
        this.failOpen = failOpen;
    }

    /** 按序抢 user 锁 + lab 锁，执行临界区，finally 释放。抢不到抛 400 系统繁忙。 */
    public void withLocks(Long userId, Long labId, String date, Runnable action) {
        String userToken = acquire("booking:lock:user:" + userId + ":" + date);
        try {
            String labToken = acquire("booking:lock:lab:" + labId + ":" + date);
            try {
                action.run();
            } finally {
                release("booking:lock:lab:" + labId + ":" + date, labToken);
            }
        } finally {
            release("booking:lock:user:" + userId + ":" + date, userToken);
        }
    }

    /** SET key token NX PX ttl，轮询到成功或超时；Redis 异常按 fail-open 处理 */
    private String acquire(String key) {
        String token = UUID.randomUUID().toString();
        // 熔断打开：直接按"抢到锁"返回（无锁检查），不做任何 Redis 调用，
        // 请求不白付 2s 命令超时；冷却期满后半开探测自动恢复
        if (!breaker.allow()) {
            log.warn("Redis 熔断中，预约锁降级为无锁检查（存在超卖风险）：{}", key);
            return token;
        }
        long deadline = System.currentTimeMillis() + ACQUIRE_TIMEOUT_MS;
        while (true) {
            try {
                Boolean ok = redis.opsForValue().setIfAbsent(key, token, LOCK_TTL);
                breaker.recordSuccess();
                if (Boolean.TRUE.equals(ok)) {
                    return token;
                }
            } catch (Exception e) {
                breaker.recordFailure();
                if (!failOpen) {
                    throw new BusinessException(503, "预约服务繁忙，请稍后重试");
                }
                log.warn("Redis 不可用，预约锁降级为无锁检查（存在超卖风险）：{}", e.getMessage());
                return token;
            }
            if (System.currentTimeMillis() > deadline) {
                throw new BusinessException(400, "预约人数较多，系统繁忙，请稍后重试");
            }
            try {
                Thread.sleep(ACQUIRE_RETRY_INTERVAL_MS);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
                throw new BusinessException(400, "预约人数较多，系统繁忙，请稍后重试");
            }
        }
    }

    /** Lua 比对 token 释放；失败无需处理（10s TTL 到期自动释放） */
    private void release(String key, String token) {
        // 熔断打开：跳过释放（锁带 10s TTL 自动回收）——释放是尽力而为，
        // 不值得在熔断期间每次白付 2s 命令超时
        if (breaker.isOpen()) {
            return;
        }
        try {
            redis.execute(RELEASE_SCRIPT, Collections.singletonList(key), token);
            breaker.recordSuccess();
        } catch (Exception e) {
            breaker.recordFailure();
            log.warn("释放预约锁失败（等 TTL 自动过期）：{} - {}", key, e.getMessage());
        }
    }
}

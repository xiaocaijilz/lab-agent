package com.lab.booking.common;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Redis 熔断器（全栈补强）：三个 Redis 组件（AppCache / BookingLock /
 * ChatRateLimiter）各自都有 fail-open 降级，但降级发生在 Lettuce 命令
 * 超时（2s）抛异常之后——Redis 主机不可达时，每个请求仍要先白等超时
 * 才走到降级（全站慢 2s × 每次 Redis 调用）。熔断器把"每次等 2s 才放弃"
 * 变成"连续失败 N 次后直接跳过 Redis，冷却期满再探测"：前几次请求付
 * 超时代价，之后全速走库。
 *
 * 三态（经典熔断器语义）：
 *   CLOSED  正常：放行所有请求，连续 failureThreshold 次失败后打开；
 *   OPEN    熔断中：cooldownSeconds 内一律跳过 Redis（各组件走各自的
 *           fail-open 兜底），不做任何 Redis 调用，请求不再白付超时；
 *   HALF_OPEN 探测：冷却期满后只放行一个请求当探针，成功恢复 CLOSED，
 *           失败重新 OPEN（冷却期重新起算）。探测名额用 CAS 抢，半开
 *           期间并发请求只有一个真正打到 Redis。
 *
 * 为什么激进超时 + 熔断是安全的：所有组件都是 fail-open（正确性以
 * MySQL 为准），熔断误判的最大代价只是"冷却期内没有缓存/锁/限流"，
 * 预约与问答功能本身永不中断——30s 后探针自动纠错。
 *
 * 开关 app.redis-breaker.enabled=false 时恒放行、不计数：
 * 熔断器自身也必须可降级（与 BookingLock fail-open 同一原则）。
 */
@Component
public class RedisBreaker {

    private static final Logger log = LoggerFactory.getLogger(RedisBreaker.class);

    private final boolean enabled;
    private final int failureThreshold;
    private final long cooldownMs;

    /** 连续失败计数：任何一次成功即清零 */
    private final AtomicInteger failureCount = new AtomicInteger();
    /** 熔断打开时刻的冷却终点：0 = 未打开（CLOSED 或从未失败） */
    private volatile long openUntilMs = 0;
    /** 半开探测名额：true = 已有一个请求在当探针 */
    private final AtomicBoolean probing = new AtomicBoolean(false);

    public RedisBreaker(@Value("${app.redis-breaker.enabled:true}") boolean enabled,
                        @Value("${app.redis-breaker.failure-threshold:3}") int failureThreshold,
                        @Value("${app.redis-breaker.cooldown-seconds:30}") long cooldownSeconds) {
        this.enabled = enabled;
        this.failureThreshold = Math.max(1, failureThreshold);
        this.cooldownMs = Math.max(1, cooldownSeconds) * 1000;
    }

    /**
     * 入口判定：false = 熔断中，跳过 Redis 走各自兜底。OPEN 期间一律 false；
     * 冷却期满进入半开，CAS 抢探测名额——并发下只有一个请求返回 true 当探针，
     * 其余请求按熔断处理（等探针的结果，下一轮自然恢复）。
     */
    public boolean allow() {
        if (!enabled) {
            return true;
        }
        long now = System.currentTimeMillis();
        if (openUntilMs == 0) {
            return true;   // CLOSED
        }
        if (now < openUntilMs) {
            return false;  // OPEN：跳过 Redis
        }
        // 冷却期满 → HALF_OPEN：只放行一个探测请求
        return probing.compareAndSet(false, true);
    }

    /**
     * 纯查熔断状态（不消耗探测名额），给"尽力而为"类操作（释放锁/删缓存）
     * 做跳过判断用：熔断中直接不调 Redis，等 TTL 自动回收。
     */
    public boolean isOpen() {
        if (!enabled) {
            return false;
        }
        long now = System.currentTimeMillis();
        return openUntilMs != 0 && now < openUntilMs;
    }

    /** 记录一次成功：计数清零、熔断关闭。只有从失败中恢复时才打日志，避免刷屏 */
    public void recordSuccess() {
        if (!enabled) {
            return;
        }
        int before = failureCount.getAndSet(0);
        if (before > 0) {
            log.info("Redis 恢复可用，熔断关闭（此前连续 {} 次失败）", before);
        }
        openUntilMs = 0;
        probing.set(false);
    }

    /**
     * 记录一次失败：计数累加，达到阈值打开熔断。已打开期间的失败（半开探针
     * 失败）会刷新冷却终点——Redis 持续不可用时熔断持续，不会每 30s 全量
     * 放行一次再集体超时。
     */
    public void recordFailure() {
        if (!enabled) {
            return;
        }
        probing.set(false);
        if (failureCount.incrementAndGet() < failureThreshold) {
            return;
        }
        boolean firstOpen = openUntilMs == 0;
        openUntilMs = System.currentTimeMillis() + cooldownMs;
        if (firstOpen) {
            log.warn("Redis 连续 {} 次失败，熔断打开：{}s 内跳过 Redis，期满后半开探测",
                    failureCount.get(), cooldownMs / 1000);
        }
    }
}

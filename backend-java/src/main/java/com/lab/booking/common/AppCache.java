package com.lab.booking.common;

import com.fasterxml.jackson.databind.JavaType;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ThreadLocalRandom;
import java.util.function.Supplier;

/**
 * 通用缓存组件（④ 阶段），按"缓存三件套"逐条处理三大失效场景：
 *
 * ① 缓存穿透——查询数据库里根本不存在的数据（恶意/笔误 id）：查库为 null 时写入
 *    {@link #NULL_MARKER} 短 TTL 空值标记（emptyTtlSeconds，默认 60s），并发空查询
 *    也走缓存，不给数据库机会。短 TTL 保证"数据刚被创建"时用户最多等 60s 就看到。
 * ② 缓存击穿——热点 key 过期瞬间，海量并发同时回源查库：SETNX 抢"单飞重建锁"，
 *    只放赢家一个线程查库写缓存，输家轮询等赢家重建完直接读结果（等不到就自己
 *    查库兜底，正确性优先）。重建锁带 5s TTL，赢家崩溃也不会永久堵住后续重建。
 * ③ 缓存雪崩——大批 key 同一时刻集体过期，回源洪峰打垮数据库：写入 TTL 在基础值
 *    上叠加 ±20% 随机抖动，把过期时间摊开。
 *
 * 降级：Redis 不可用（VM 没开/网络断）时全部 fail-open——读不到就当未命中、写不进
 * 就跳过，业务永远直连数据库照常返回。缓存是提速手段，绝不成为可用性瓶颈。
 * 配合 RedisBreaker：连续失败熔断打开后连 Redis 都不碰，直接回源（不再每次
 * 白付 2s 命令超时）；熔断期间跳过删缓存，恢复后 TTL 到期前可能短暂读到旧数据。
 * 序列化用 Spring 注入的 ObjectMapper（全局 SNAKE_CASE 策略），缓存的字节格式与
 * 线上 JSON 一致。
 */
@Component
public class AppCache {

    private static final Logger log = LoggerFactory.getLogger(AppCache.class);

    /** 空值标记：查库确实没有的数据（穿透防护），与"缓存未命中"区分 */
    static final String NULL_MARKER = "__NULL__";

    /** 单飞重建锁：SETNX 抢到才算赢家；5s TTL 防赢家崩溃后永久堵塞重建 */
    private static final Duration REBUILD_LOCK_TTL = Duration.ofSeconds(5);
    /** 输家等赢家重建的最长时间，之后自己查库兜底 */
    private static final long REBUILD_WAIT_MS = 500;
    private static final long WAIT_POLL_MS = 20;

    /** 锁的随机值：每实例一个就够，释放时 Lua 比对（不是自己的锁绝不删） */
    private static final String LOCK_VALUE = UUID.randomUUID().toString();

    /** 释放重建锁的 Lua：比对 token 才删——A 的锁过期被 B 抢到后，A 不能把 B 的锁删掉 */
    private static final DefaultRedisScript<Long> UNLOCK_SCRIPT = new DefaultRedisScript<>(
            "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end",
            Long.class);

    /** 缓存未命中的内部哨兵（区别于业务上合法的 null 空值标记，别把它暴露出去） */
    private static final Object ABSENT = new Object();

    private final StringRedisTemplate redis;
    private final RedisBreaker breaker;
    private final ObjectMapper objectMapper;
    private final Duration emptyTtl;

    public AppCache(StringRedisTemplate redis, RedisBreaker breaker, ObjectMapper objectMapper,
                    @Value("${app.cache.empty-ttl-seconds:60}") long emptyTtlSeconds) {
        this.redis = redis;
        this.breaker = breaker;
        this.objectMapper = objectMapper;
        this.emptyTtl = Duration.ofSeconds(emptyTtlSeconds);
    }

    /**
     * 读缓存，未命中时用 loader 回源查询并回填。loader 返回 null 表示"查无此数据"，
     * 按穿透防护写空值标记（对外仍然返回 null）。
     */
    @SuppressWarnings("unchecked")
    public <T> T getOrLoad(String key, Duration ttl, Supplier<T> loader, Class<T> type) {
        return (T) getOrLoadJava(key, ttl, loader::get, objectMapper.constructType(type));
    }

    /** 列表版：元素类型 elementType，内部拼 List&lt;T&gt; 的泛型类型做反序列化 */
    @SuppressWarnings("unchecked")
    public <T> List<T> getOrLoadList(String key, Duration ttl, Supplier<List<T>> loader, Class<T> elementType) {
        JavaType listType = objectMapper.getTypeFactory().constructCollectionType(List.class, elementType);
        return (List<T>) getOrLoadJava(key, ttl, loader::get, listType);
    }

    /** 删除一组缓存 key（写操作后调用）。删失败只 WARN——TTL 到期前可能短暂读到旧数据 */
    public void invalidate(String... keys) {
        // 熔断打开：跳过删除（不做任何 Redis 调用，请求不白付 2s 命令超时）。
        // 熔断恢复后 TTL 到期前可能短暂读到旧数据，与"删失败"同一代价、可接受
        if (!breaker.allow()) {
            log.warn("Redis 熔断中，跳过缓存删除 {}（恢复后 TTL 到期前可能读到旧数据）",
                    Arrays.toString(keys));
            return;
        }
        try {
            redis.delete(Arrays.asList(keys));
            breaker.recordSuccess();
        } catch (Exception e) {
            breaker.recordFailure();
            log.warn("删除缓存 {} 失败（TTL 到期前可能短暂读到旧数据）：{}",
                    Arrays.toString(keys), e.getMessage());
        }
    }

    private Object getOrLoadJava(String key, Duration ttl, Supplier<Object> loader, JavaType type) {
        // 0. 熔断打开：跳过全部 Redis 调用直接回源（fail-open 语义不变，
        //    只是不再白付 2s 命令超时），冷却期满半开探测自动恢复
        if (!breaker.allow()) {
            return loader.get();
        }
        // 1. 先读缓存：命中（含空值标记）直接返回；Redis 不可用时 read 返回 null 走回源
        Object hit = readAs(key, type);
        if (hit != ABSENT) {
            return hit;
        }
        // 2. 未命中：SETNX 抢单飞重建锁（击穿防护）。Redis 不可用时当抢到锁——
        //    反正写缓存也会失败，直接回源查库兜底
        if (tryLock(key)) {
            try {
                // 双检：排队抢锁期间赢家可能已经重建好了
                Object again = readAs(key, type);
                if (again != ABSENT) {
                    return again;
                }
                Object value = loader.get();
                write(key, value, ttl);
                return value;
            } finally {
                releaseLock(key);
            }
        }
        // 3. 没抢到锁：轮询等赢家重建完，直接读它写的结果；等不到（赢家崩溃/
        //    Redis 抖动）就自己回源——缓存是提速手段，绝不牺牲正确性
        String waited = waitForRaw(key);
        if (waited != null) {
            if (NULL_MARKER.equals(waited)) {
                return null;
            }
            try {
                return objectMapper.readValue(waited, type);
            } catch (Exception e) {
                log.warn("缓存 {} 反序列化失败，回源查库：{}", key, e.getMessage());
            }
        }
        return loader.get();
    }

    /** 读 + 反序列化。返回 ABSENT 表示"未命中"，返回 null 表示"查无此数据"（空值标记） */
    @SuppressWarnings("unchecked")
    private <T> T readAs(String key, JavaType type) {
        // 熔断在本次请求途中打开：剩余操作立即跳过（当未命中），不白付 2s 超时
        if (breaker.isOpen()) {
            return (T) ABSENT;
        }
        String raw;
        try {
            raw = redis.opsForValue().get(key);
        } catch (Exception e) {
            breaker.recordFailure();
            log.warn("读缓存 {} 失败（fail-open，回源查库）：{}", key, e.getMessage());
            return (T) ABSENT;
        }
        breaker.recordSuccess();
        if (raw == null) {
            return (T) ABSENT;
        }
        if (NULL_MARKER.equals(raw)) {
            return null;
        }
        try {
            return objectMapper.readValue(raw, type);
        } catch (Exception e) {
            // 缓存里是坏数据（DTO 结构变更等）：删掉当未命中，回源重建
            log.warn("缓存 {} 反序列化失败，删除后回源重建：{}", key, e.getMessage());
            invalidate(key);
            return (T) ABSENT;
        }
    }

    /** 回源结果写缓存：null 写短 TTL 空值标记（穿透防护），非 null 写 JSON + 抖动 TTL（雪崩防护） */
    private void write(String key, Object value, Duration ttl) {
        // 熔断在本次请求途中打开：跳过回填（fail-open 语义不变，本次仍正常返回）
        if (breaker.isOpen()) {
            return;
        }
        try {
            if (value == null) {
                redis.opsForValue().set(key, NULL_MARKER, emptyTtl);
                breaker.recordSuccess();
                return;
            }
            redis.opsForValue().set(key, objectMapper.writeValueAsString(value), jittered(ttl));
            breaker.recordSuccess();
        } catch (Exception e) {
            breaker.recordFailure();
            log.warn("写缓存 {} 失败（fail-open，本次仍正常返回）：{}", key, e.getMessage());
        }
    }

    /** 基础 TTL 叠加 ±20% 随机抖动：批量 key 的过期时间被摊开，不会同一秒集体过期 */
    private Duration jittered(Duration base) {
        double factor = 0.8 + ThreadLocalRandom.current().nextDouble() * 0.4;
        return Duration.ofMillis((long) (base.toMillis() * factor));
    }

    private boolean tryLock(String key) {
        // 熔断在本次请求途中打开：当抢到锁，直接回源（与 catch 分支同一 fail-open 语义）
        if (breaker.isOpen()) {
            return true;
        }
        try {
            boolean got = Boolean.TRUE.equals(redis.opsForValue()
                    .setIfAbsent(key + ":lock", LOCK_VALUE, REBUILD_LOCK_TTL));
            breaker.recordSuccess();
            return got;
        } catch (Exception e) {
            breaker.recordFailure();
            return true;  // Redis 不可用：当抢到锁，直接回源（fail-open）
        }
    }

    /** Lua 比对 token 释放；失败无需处理（5s TTL 自动过期） */
    private void releaseLock(String key) {
        // 熔断打开：跳过释放（锁带 5s TTL 自动过期）——不值得白付 2s 命令超时
        if (breaker.isOpen()) {
            return;
        }
        try {
            redis.execute(UNLOCK_SCRIPT, Collections.singletonList(key + ":lock"), LOCK_VALUE);
            breaker.recordSuccess();
        } catch (Exception e) {
            breaker.recordFailure();
            // 忽略：锁带 TTL，最坏等 5s 自动释放
        }
    }

    /** 轮询等赢家把缓存写出来（最长 REBUILD_WAIT_MS）；读不到返回 null */
    private String waitForRaw(String key) {
        // 熔断打开：不等了，直接回源兜底
        if (breaker.isOpen()) {
            return null;
        }
        long deadline = System.currentTimeMillis() + REBUILD_WAIT_MS;
        while (System.currentTimeMillis() < deadline) {
            try {
                String v = redis.opsForValue().get(key);
                breaker.recordSuccess();
                if (v != null) {
                    return v;
                }
            } catch (Exception e) {
                breaker.recordFailure();
                return null;  // Redis 抖动：不等了，回源兜底
            }
            try {
                Thread.sleep(WAIT_POLL_MS);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
                return null;
            }
        }
        return null;
    }
}

package com.lab.booking.handler;

import com.lab.booking.common.BusinessException;
import com.lab.booking.common.RedisBreaker;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.List;

/**
 * /api/chat 每用户限流。④ 起从纯内存固定窗口迁到 Redis：
 *
 * 计数键是固定墙钟桶（分钟桶 chat:rl:{userId}:m:{yyyyMMddHHmm}、天桶
 * chat:rl:{userId}:d:{yyyyMMdd}，Asia/Shanghai 对齐 JDBC URL 的时区约定），
 * 判定在 Redis 侧用 Lua 原子完成（先查后增：被拒绝的请求不计数，计数器恒等于
 * 已放行次数）。相比内存版：多实例共享计数、重启不清零、没有本地锁竞争。
 *
 * 窗口语义变化（有意为之）：内存版窗口起点是"窗口内第一个被放行的请求"，
 * 现在对齐墙钟整点分钟——"请约 N 秒后再试"里的 N 就是到下一个整点分钟的真实
 * 秒数，且两个窗口交界处的突发上限从"任意时刻的 2 倍"变成"恰好跨整点的 2 倍"，
 * 行为更可预测。固定桶也无法用计数器替代预约锁的区间判断（见 BookingLock 注释），
 * 限流场景用桶是精确的。
 *
 * 降级：Redis 不可用时 fail-open 直接放行——限流是 DeepSeek 配额保护，不能因为
 * 限流组件故障把 AI 问答整个搞挂。键都带 TTL（分钟桶 120s、天桶 48h），
 * 不会在 Redis 里堆积垃圾 key。
 */
@Component
public class ChatRateLimiter {

    private static final Logger log = LoggerFactory.getLogger(ChatRateLimiter.class);

    private static final ZoneId ZONE = ZoneId.of("Asia/Shanghai");
    private static final DateTimeFormatter MINUTE_KEY_FMT = DateTimeFormatter.ofPattern("yyyyMMddHHmm");
    private static final DateTimeFormatter DAY_KEY_FMT = DateTimeFormatter.ofPattern("yyyyMMdd");

    /** 分钟桶 TTL：桶只需活 60s，留 120s 余量；TTL 只决定 key 何时回收，不影响判定 */
    private static final Duration MINUTE_TTL = Duration.ofSeconds(120);
    /** 天桶 TTL：昨天的计数器过零点就没用了，留 1 天余量防时钟抖动 */
    private static final Duration DAY_TTL = Duration.ofHours(48);

    /** 先查后增的原子判定：查（GET 不存在算 0）→ 超限直接返回不计数 → 放行则 INCR
     *  并在 key 新建时补 EXPIRE。整段 Lua 在 Redis 单线程里原子执行，不存在
     *  "两个并发请求同时挤过第 N 个名额"的 TOCTOU 竞态；被拒绝的请求不计数，
     *  计数器恒等于已放行次数（内存版语义保持不变）。
     *
     *  返回 {放行标志, 分钟计数, 天计数}：标志单独一维，Java 侧只认标志判拒——
     *  计数恰好到达上限的那次请求（第 per-minute 次）是放行的，不能用"计数 >=
     *  上限"在自增后的值上判拒（会把最后一次合法请求也误杀，有效配额少 1）。 */
    private static final DefaultRedisScript<List> CHECK_INCR_SCRIPT = new DefaultRedisScript<>(
            "local m = tonumber(redis.call('GET', KEYS[1]) or '0') " +
            "local d = tonumber(redis.call('GET', KEYS[2]) or '0') " +
            "if m >= tonumber(ARGV[3]) or d >= tonumber(ARGV[4]) then return {0, m, d} end " +
            "m = redis.call('INCR', KEYS[1]) " +
            "if m == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end " +
            "d = redis.call('INCR', KEYS[2]) " +
            "if d == 1 then redis.call('EXPIRE', KEYS[2], ARGV[2]) end " +
            "return {1, m, d}",
            List.class);

    private final StringRedisTemplate redis;
    private final RedisBreaker breaker;
    private final boolean enabled;
    private final int perMinute;
    private final int perDay;
    private final boolean adminExempt;

    public ChatRateLimiter(StringRedisTemplate redis, RedisBreaker breaker,
                           @Value("${app.ai.rate-limit.enabled}") boolean enabled,
                           @Value("${app.ai.rate-limit.per-minute}") int perMinute,
                           @Value("${app.ai.rate-limit.per-day}") int perDay,
                           @Value("${app.ai.rate-limit.admin-exempt}") boolean adminExempt) {
        this.redis = redis;
        this.breaker = breaker;
        this.enabled = enabled;
        this.perMinute = perMinute;
        this.perDay = perDay;
        this.adminExempt = adminExempt;
    }

    /**
     * 放行直接返回；超限抛 BusinessException(429, 文案含上限值与重试时机)。
     * 判定在 Lua 里原子完成（见 CHECK_INCR_SCRIPT）。
     */
    @SuppressWarnings("unchecked")
    public void checkAllow(Long userId, boolean admin) {
        if (!enabled || (admin && adminExempt)) {
            return;
        }
        // 熔断打开：直接放行且不计数（与 fail-open 同一语义——限流是配额保护，
        // Redis 故障不能把 AI 问答搞挂；熔断期间配额保护暂失，冷却期满后恢复计数）
        if (!breaker.allow()) {
            log.warn("Redis 熔断中，限流放行且不计数（fail-open）");
            return;
        }
        ZonedDateTime now = ZonedDateTime.now(ZONE);
        String minKey = "chat:rl:" + userId + ":m:" + MINUTE_KEY_FMT.format(now);
        String dayKey = "chat:rl:" + userId + ":d:" + DAY_KEY_FMT.format(now);

        List<Object> res;
        try {
            res = redis.execute(CHECK_INCR_SCRIPT, List.of(minKey, dayKey),
                    String.valueOf(MINUTE_TTL.toSeconds()), String.valueOf(DAY_TTL.toSeconds()),
                    String.valueOf(perMinute), String.valueOf(perDay));
            breaker.recordSuccess();
        } catch (Exception e) {
            breaker.recordFailure();
            // fail-open：限流是配额保护，Redis 故障不能把 AI 问答搞挂
            log.warn("限流 Redis 不可用，本次放行（fail-open）：{}", e.getMessage());
            return;
        }
        long allowed = ((Number) res.get(0)).longValue();
        if (allowed == 1) {
            return;
        }
        // 被 Lua 判拒：不计数，计数不变。先查分钟（提示"约 N 秒后"比"明天"更可操作）；
        // 墙钟桶下 N 就是到下一个整点分钟的真实秒数
        long minute = ((Number) res.get(1)).longValue();
        long day = ((Number) res.get(2)).longValue();
        if (minute >= perMinute) {
            long remainingSec = 60 - now.getSecond() + 1;
            throw new BusinessException(429,
                    "提问过于频繁，请约 " + remainingSec + " 秒后再试（每分钟最多 " + perMinute + " 次）");
        }
        if (day >= perDay) {
            throw new BusinessException(429,
                    "今日提问次数已达上限（" + perDay + " 次），请明天再试");
        }
    }
}

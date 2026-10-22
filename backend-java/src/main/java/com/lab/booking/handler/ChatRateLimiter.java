package com.lab.booking.handler;

import com.lab.booking.common.BusinessException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.time.LocalDate;
import java.time.ZoneId;
import java.util.concurrent.ConcurrentHashMap;

/**
 * /api/chat 每用户限流：纯内存固定窗口计数，重启清零（课程项目用户量小，接受此取舍）。
 * 时间窗：每分钟 per-minute 次（防循环刷爆 DeepSeek 配额）、每天 per-day 次（预算保护）。
 * 固定窗口特性：窗口起点 = 窗口内第一个被放行的请求，两个窗口交界处的突发
 * 可能合计通过约 2 倍限制（第 59 秒 10 次 + 第 60 秒 10 次），按需求接受。
 */
@Component
public class ChatRateLimiter {

    private static final long MINUTE_MILLIS = 60_000L;

    // 天窗按北京时区对齐 JDBC URL 的 serverTimezone=Asia/Shanghai 约定，
    // 让"请明天再试"永远是北京时间零点，不随服务器 JVM 默认时区漂移
    private static final ZoneId ZONE = ZoneId.of("Asia/Shanghai");

    private final boolean enabled;
    private final int perMinute;
    private final int perDay;
    private final boolean adminExempt;

    /** userId -> 该用户的计数窗口。用户量小无需清理，重启即清零。 */
    private final ConcurrentHashMap<Long, Window> windows = new ConcurrentHashMap<>();

    public ChatRateLimiter(
            @Value("${app.ai.rate-limit.enabled}") boolean enabled,
            @Value("${app.ai.rate-limit.per-minute}") int perMinute,
            @Value("${app.ai.rate-limit.per-day}") int perDay,
            @Value("${app.ai.rate-limit.admin-exempt}") boolean adminExempt) {
        this.enabled = enabled;
        this.perMinute = perMinute;
        this.perDay = perDay;
        this.adminExempt = adminExempt;
    }

    /**
     * 放行直接返回；超限抛 BusinessException(429, 文案含上限值与重试时机)。
     * "先查后增"在临界区内原子完成：被拒绝的请求不计数，计数器恒等于
     * 已放行次数，也没有"两个并发请求同时挤过第 N 个名额"的 TOCTOU 竞态。
     */
    public void checkAllow(Long userId, boolean admin) {
        if (!enabled || (admin && adminExempt)) {
            return;
        }
        long now = System.currentTimeMillis();
        LocalDate today = LocalDate.now(ZONE);
        Window w = windows.computeIfAbsent(userId, id -> new Window(now, today));
        synchronized (w) {
            if (now - w.minuteStart >= MINUTE_MILLIS) {
                w.minuteStart = now;
                w.minuteCount = 0;
            }
            if (!today.equals(w.day)) {
                w.day = today;
                w.dayCount = 0;
            }
            // 先查分钟（提示"约 N 秒后"比"明天"更可操作）
            if (w.minuteCount >= perMinute) {
                long remainingSec = (w.minuteStart + MINUTE_MILLIS - now) / 1000 + 1;
                throw new BusinessException(429,
                        "提问过于频繁，请约 " + remainingSec + " 秒后再试（每分钟最多 " + perMinute + " 次）");
            }
            if (w.dayCount >= perDay) {
                throw new BusinessException(429,
                        "今日提问次数已达上限（" + perDay + " 次），请明天再试");
            }
            w.minuteCount++;
            w.dayCount++;
        }
    }

    /** 可变状态只允许在 synchronized (w) 临界区内读写，不需要 volatile。 */
    private static final class Window {
        long minuteStart;  // 当前分钟窗起点（epoch millis）
        int minuteCount;   // 当前分钟窗内已放行次数
        LocalDate day;     // 当前天窗（Asia/Shanghai）
        int dayCount;      // 当前天窗内已放行次数

        Window(long minuteStart, LocalDate day) {
            this.minuteStart = minuteStart;
            this.day = day;
        }
    }
}

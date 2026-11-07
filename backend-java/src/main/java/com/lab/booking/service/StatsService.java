package com.lab.booking.service;

import com.lab.booking.common.Result;
import com.lab.booking.dto.response.AiStatsOut;
import com.lab.booking.dto.response.LabTopOut;
import com.lab.booking.dto.response.StatsOverviewOut;
import com.lab.booking.dto.response.StatusPointOut;
import com.lab.booking.dto.response.TrendPointOut;
import com.lab.booking.mapper.StatsMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * ⑮ 首页看板统计：聚合 StatsMapper 的裸计数/分组结果，做三件 SQL 不好做的事——
 * 1. 趋势补零（近 7 天没预约的天 GROUP BY 不会出现，图表缺天会误导）；
 * 2. 待审核数前先跑一次惰性过期（⑬ expireStaleSweep），保证口径准确；
 * 3. AI 成本换算（0.22/0.66 每 1M，与 ⑨ usage_stats.py 同款定价常量）。
 */
@Service
public class StatsService {

    private static final Logger log = LoggerFactory.getLogger(StatsService.class);

    /** ⑨ usage_stats.py 同款定价：DeepSeek 非高峰价（美元/1M token） */
    private static final double PRICE_PROMPT_PER_1M = 0.22;
    private static final double PRICE_COMPLETION_PER_1M = 0.66;

    /** AI 面板统计窗口（天） */
    private static final int AI_WINDOW_DAYS = 7;

    private static final DateTimeFormatter DAY_FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd");

    private final StatsMapper statsMapper;
    private final BookingService bookingService;

    public StatsService(StatsMapper statsMapper, BookingService bookingService) {
        this.statsMapper = statsMapper;
        this.bookingService = bookingService;
    }

    /** 看板总览（管理员）：五个 KPI + 趋势 + 状态分布 + 实验室热度 TOP5 */
    public Result<StatsOverviewOut> overview() {
        // 先过期再数待审核：刚过时段的待审核单立刻反映到 KPI，不等 10 分钟定时任务
        int expired = bookingService.expireStaleSweep();
        if (expired > 0) {
            log.info("看板统计前惰性过期: {} 单", expired);
        }

        Map<String, Long> byDay = new LinkedHashMap<>();
        for (TrendPointOut p : statsMapper.trend7d()) {
            byDay.put(p.getDate(), p.getCount());
        }
        List<TrendPointOut> trend = new ArrayList<>();
        LocalDate today = LocalDate.now();
        for (int i = 6; i >= 0; i--) {
            String day = today.minusDays(i).format(DAY_FMT);
            trend.add(new TrendPointOut(day, byDay.getOrDefault(day, 0L)));
        }

        List<StatusPointOut> statusDist = statsMapper.statusDist();
        List<LabTopOut> labTop = statsMapper.labTop30d();

        StatsOverviewOut out = new StatsOverviewOut(
                statsMapper.countLabs(),
                statsMapper.countEquipment(),
                statsMapper.countUsers(),
                statsMapper.countTodayBookings(),
                statsMapper.countPendingBookings(),
                trend, statusDist, labTop);
        return Result.success(out);
    }

    /** AI 面板（管理员）：近 7 天会话数/token/成本/平均工具轮数/RAG 命中 */
    public Result<AiStatsOut> aiStats() {
        Map<String, Object> row = statsMapper.aiUsage7d();
        long sessions = ((Number) row.get("sessions")).longValue();
        long prompt = ((Number) row.get("prompt_tokens")).longValue();
        long completion = ((Number) row.get("completion_tokens")).longValue();
        double avgRounds = ((Number) row.get("avg_rounds")).doubleValue();
        long ragHits = ((Number) row.get("rag_hits")).longValue();
        double costYuan = prompt / 1_000_000.0 * PRICE_PROMPT_PER_1M
                + completion / 1_000_000.0 * PRICE_COMPLETION_PER_1M;
        return Result.success(new AiStatsOut(AI_WINDOW_DAYS, sessions, prompt, completion,
                costYuan, avgRounds, ragHits));
    }
}

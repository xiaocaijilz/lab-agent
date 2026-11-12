package com.lab.booking.service;

import com.lab.booking.common.BusinessException;
import com.lab.booking.dto.response.AiStatsOut;
import com.lab.booking.dto.response.StatsOverviewOut;
import com.lab.booking.dto.response.TrendPointOut;
import com.lab.booking.mapper.StatsMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.within;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * ⑮ 看板统计服务白盒单测（纯 Mockito，不起容器不连库）：
 * 三个最容易写错、SQL 覆盖不到的点——趋势补零、待审核口径先过期、
 * 成本换算常量与 ⑨ usage_stats.py 一致。
 * ⑳.5 新增：趋势窗口 7/30 参数校验与 30 天补零、AI 工具成功率/响应耗时字段透传。
 */
@ExtendWith(MockitoExtension.class)
class StatsServiceTest {

    private static final DateTimeFormatter DAY = DateTimeFormatter.ofPattern("yyyy-MM-dd");

    @Mock
    private StatsMapper statsMapper;
    @Mock
    private BookingService bookingService;

    private StatsService service;

    @BeforeEach
    void setUp() {
        service = new StatsService(statsMapper, bookingService);
    }

    @Test
    @DisplayName("趋势补零：GROUP BY 没命中的天补 0，7 天按日期升序")
    void trendFillsMissingDaysWithZero() {
        String today = LocalDate.now().format(DAY);
        String fiveDaysAgo = LocalDate.now().minusDays(5).format(DAY);
        // 故意只给两天有数据：今天 3 单、5 天前 1 单，其余 5 天 GROUP BY 不出现
        when(statsMapper.trendSince(anyString())).thenReturn(List.of(
                new TrendPointOut(today, 3),
                new TrendPointOut(fiveDaysAgo, 1)));

        StatsOverviewOut out = service.overview(7).data();

        assertThat(out.getTrend()).hasSize(7);
        assertThat(out.getTrend().get(0).getDate()).isEqualTo(LocalDate.now().minusDays(6).format(DAY));
        assertThat(out.getTrend().get(6).getDate()).isEqualTo(today);
        assertThat(out.getTrend().get(6).getCount()).isEqualTo(3);
        assertThat(out.getTrend().get(1).getCount()).isEqualTo(1);
        assertThat(out.getTrend().get(0).getCount()).isZero();
    }

    @Test
    @DisplayName("30 天窗口：补零后 30 个点且起点是 29 天前（前端近 30 天切换的数据契约）")
    void trend30dFillsThirtyDays() {
        when(statsMapper.trendSince(anyString())).thenReturn(List.of());

        StatsOverviewOut out = service.overview(30).data();

        assertThat(out.getTrend()).hasSize(30);
        assertThat(out.getTrend().get(0).getDate())
                .isEqualTo(LocalDate.now().minusDays(29).format(DAY));
        assertThat(out.getTrend().get(29).getDate()).isEqualTo(LocalDate.now().format(DAY));
        assertThat(out.getTrend()).allSatisfy(p -> assertThat(p.getCount()).isZero());
        // SQL 起点参数 = 29 天前（服务层算好传给 mapper，不在 SQL 里做 INTERVAL 拼接）
        verify(statsMapper).trendSince(LocalDate.now().minusDays(29).format(DAY));
    }

    @Test
    @DisplayName("趋势窗口校验：只接受 7/30，其它值 400（前端传错立刻暴露）")
    void trendRejectsUnsupportedDays() {
        assertThatThrownBy(() -> service.overview(15))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("7 或 30");
    }

    @Test
    @DisplayName("待审核口径：统计前先跑一次惰性过期（⑬ 联动）")
    void expiresStaleBeforeCountingPending() {
        when(statsMapper.trendSince(anyString())).thenReturn(List.of());
        when(statsMapper.statusDist()).thenReturn(List.of());
        when(statsMapper.labTop30d()).thenReturn(List.of());

        service.overview(7);

        // 顺序证据：先过期再数——刚过时段的待审核单立刻反映到 KPI
        verify(bookingService).expireStaleSweep();
        verify(statsMapper).countPendingBookings();
    }

    @Test
    @DisplayName("AI 成本换算：与 usage_stats.py 同款 0.22/0.66 每 1M（off-peak）")
    void aiCostUsesOffpeakPriceConstants() {
        Map<String, Object> row = aiRow(10L, 1_000_000L, 2_000_000L, 2.5, 8L, 12L, 3L, 950.0);
        when(statsMapper.aiUsage7d()).thenReturn(row);

        AiStatsOut out = service.aiStats().data();

        assertThat(out.getDays()).isEqualTo(7);
        assertThat(out.getSessions()).isEqualTo(10);
        assertThat(out.getCostYuan()).isCloseTo(0.22 + 2 * 0.66, within(1e-9));
        assertThat(out.getAvgRounds()).isEqualTo(2.5);
        assertThat(out.getRagHits()).isEqualTo(8);
    }

    @Test
    @DisplayName("AI 运行概览：工具成败计数与平均响应耗时透传（成功率分子分母不在这里算）")
    void aiStatsPassesToolAndLatencyFields() {
        Map<String, Object> row = aiRow(5L, 100L, 200L, 1.0, 0L, 12L, 3L, 1234.5);
        when(statsMapper.aiUsage7d()).thenReturn(row);

        AiStatsOut out = service.aiStats().data();

        assertThat(out.getToolSuccess()).isEqualTo(12);
        assertThat(out.getToolFail()).isEqualTo(3);
        assertThat(out.getAvgResponseMs()).isEqualTo(1234.5);
    }

    @Test
    @DisplayName("AI 聚合缺列兜底：老数据行没有新 key 时按 0 处理不炸")
    void aiStatsToleratesMissingNewKeys() {
        Map<String, Object> row = new HashMap<>();
        row.put("sessions", 1L);
        row.put("prompt_tokens", 0L);
        row.put("completion_tokens", 0L);
        row.put("avg_rounds", 0.0);
        row.put("rag_hits", 0L);
        when(statsMapper.aiUsage7d()).thenReturn(row);

        AiStatsOut out = service.aiStats().data();

        assertThat(out.getToolSuccess()).isZero();
        assertThat(out.getToolFail()).isZero();
        assertThat(out.getAvgResponseMs()).isZero();
    }

    /** 构造 aiUsage7d 的 mock 返回行（key 与 SQL 别名一致） */
    private Map<String, Object> aiRow(long sessions, long prompt, long completion,
                                      double avgRounds, long ragHits,
                                      long toolSuccess, long toolFail, double avgResponseMs) {
        Map<String, Object> row = new HashMap<>();
        row.put("sessions", sessions);
        row.put("prompt_tokens", prompt);
        row.put("completion_tokens", completion);
        row.put("avg_rounds", avgRounds);
        row.put("rag_hits", ragHits);
        row.put("tool_success", toolSuccess);
        row.put("tool_fail", toolFail);
        row.put("avg_response_ms", avgResponseMs);
        return row;
    }
}

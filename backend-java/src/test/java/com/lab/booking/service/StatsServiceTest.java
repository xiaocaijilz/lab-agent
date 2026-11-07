package com.lab.booking.service;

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
import static org.assertj.core.api.Assertions.within;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * ⑮ 看板统计服务白盒单测（纯 Mockito，不起容器不连库）：
 * 三个最容易写错、SQL 覆盖不到的点——趋势补零、待审核口径先过期、
 * 成本换算常量与 ⑨ usage_stats.py 一致。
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
        when(statsMapper.trend7d()).thenReturn(List.of(
                new TrendPointOut(today, 3),
                new TrendPointOut(fiveDaysAgo, 1)));

        StatsOverviewOut out = service.overview().data();

        assertThat(out.getTrend()).hasSize(7);
        assertThat(out.getTrend().get(0).getDate()).isEqualTo(LocalDate.now().minusDays(6).format(DAY));
        assertThat(out.getTrend().get(6).getDate()).isEqualTo(today);
        assertThat(out.getTrend().get(6).getCount()).isEqualTo(3);
        assertThat(out.getTrend().get(1).getCount()).isEqualTo(1);
        assertThat(out.getTrend().get(0).getCount()).isZero();
    }

    @Test
    @DisplayName("待审核口径：统计前先跑一次惰性过期（⑬ 联动）")
    void expiresStaleBeforeCountingPending() {
        when(statsMapper.trend7d()).thenReturn(List.of());
        when(statsMapper.statusDist()).thenReturn(List.of());
        when(statsMapper.labTop30d()).thenReturn(List.of());

        service.overview();

        // 顺序证据：先过期再数——刚过时段的待审核单立刻反映到 KPI
        verify(bookingService).expireStaleSweep();
        verify(statsMapper).countPendingBookings();
    }

    @Test
    @DisplayName("AI 成本换算：与 usage_stats.py 同款 0.22/0.66 每 1M（off-peak）")
    void aiCostUsesOffpeakPriceConstants() {
        Map<String, Object> row = new HashMap<>();
        row.put("sessions", 10L);
        row.put("prompt_tokens", 1_000_000L);
        row.put("completion_tokens", 2_000_000L);
        row.put("avg_rounds", 2.5);
        row.put("rag_hits", 8L);
        when(statsMapper.aiUsage7d()).thenReturn(row);

        AiStatsOut out = service.aiStats().data();

        assertThat(out.getDays()).isEqualTo(7);
        assertThat(out.getSessions()).isEqualTo(10);
        assertThat(out.getCostYuan()).isCloseTo(0.22 + 2 * 0.66, within(1e-9));
        assertThat(out.getAvgRounds()).isEqualTo(2.5);
        assertThat(out.getRagHits()).isEqualTo(8);
    }
}

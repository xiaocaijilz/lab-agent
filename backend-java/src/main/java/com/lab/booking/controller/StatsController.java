package com.lab.booking.controller;

import com.lab.booking.common.Result;
import com.lab.booking.dto.response.AiSessionOut;
import com.lab.booking.dto.response.AiStatsOut;
import com.lab.booking.dto.response.AiTraceOut;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.dto.response.StatsOverviewOut;
import com.lab.booking.handler.RequireAdmin;
import com.lab.booking.service.AiMonitorService;
import com.lab.booking.service.StatsService;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import io.swagger.v3.oas.annotations.tags.Tag;

/**
 * ⑮ 首页看板统计接口：GET /api/stats/overview + /api/stats/ai，
 * AI trace 下钻（2026-11-15）：/ai/sessions 会话明细分页 + /ai/sessions/{id}/trace
 * 五层链路详情。全部管理员专属（@RequireAdmin，对应 Python 的 Depends(require_admin)）：
 * 用户总数/待审核数/成本/日志链路是管理侧数据，学生无任何统计接口。
 */
@RestController
@RequestMapping("/api/stats")
@Validated
@Tag(name = "统计看板", description = "KPI/趋势/AI 会话 trace 下钻")
public class StatsController {

    private final StatsService statsService;
    private final AiMonitorService aiMonitorService;

    public StatsController(StatsService statsService, AiMonitorService aiMonitorService) {
        this.statsService = statsService;
        this.aiMonitorService = aiMonitorService;
    }

    /** 看板总览：五个 KPI + 近 N 天趋势 + 状态分布 + 实验室热度 TOP5。
     *  days = 趋势窗口（7/30，默认 7；前端"近 7 天/近 30 天"切换用） */
    @RequireAdmin
    @GetMapping("/overview")
    public Result<StatsOverviewOut> overview(
            @RequestParam(value = "days", defaultValue = "7") int days) {
        return statsService.overview(days);
    }

    /** AI 面板：近 7 天会话用量聚合（ai_usage 表，Python AI 服务写入） */
    @RequireAdmin
    @GetMapping("/ai")
    public Result<AiStatsOut> aiStats() {
        return statsService.aiStats();
    }

    /** AI 会话明细分页（trace 下钻列表，近 7 天 + user_id 非空，id 倒序）。
     *  page/page_size 参数校验对齐其它分页接口惯例；page_size 上限 100 防刷整表。 */
    @RequireAdmin
    @GetMapping("/ai/sessions")
    public Result<PageData<AiSessionOut>> aiSessions(
            @RequestParam(value = "page", defaultValue = "1") @Min(1) long page,
            @RequestParam(value = "page_size", defaultValue = "10") @Min(1) @Max(100) long pageSize) {
        return Result.success(aiMonitorService.sessions(page, pageSize));
    }

    /** AI 会话 trace 详情：按 trace_id 还原五层链路日志（优雅降级见 AiTraceOut） */
    @RequireAdmin
    @GetMapping("/ai/sessions/{id}/trace")
    public Result<AiTraceOut> aiTrace(@PathVariable("id") Long id) {
        return Result.success(aiMonitorService.trace(id));
    }
}

package com.lab.booking.controller;

import com.lab.booking.common.Result;
import com.lab.booking.dto.response.AiStatsOut;
import com.lab.booking.dto.response.StatsOverviewOut;
import com.lab.booking.handler.RequireAdmin;
import com.lab.booking.service.StatsService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * ⑮ 首页看板统计接口：GET /api/stats/overview + /api/stats/ai。
 * 两个都是管理员专属（@RequireAdmin，对应 Python 的 Depends(require_admin)）：
 * 用户总数/待审核数/成本是管理侧数据，学生看自己首页的轻量版走
 * /api/booking/my 现有接口，不需要任何统计接口。
 */
@RestController
@RequestMapping("/api/stats")
public class StatsController {

    private final StatsService statsService;

    public StatsController(StatsService statsService) {
        this.statsService = statsService;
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
}

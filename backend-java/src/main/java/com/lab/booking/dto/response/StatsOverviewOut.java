package com.lab.booking.dto.response;

import java.util.List;

/**
 * ⑮ 首页看板总览（GET /api/stats/overview，管理员专属）：
 * 五个 KPI 数字 + 近 7 天趋势（服务层补零）+ 状态分布 + 实验室热度 TOP5。
 * 字段命名走全局 snake_case 序列化，前端按 snake_case 读。
 */
public class StatsOverviewOut {

    private long labs;
    private long equipment;
    private long users;
    private long todayBookings;
    private long pendingBookings;
    /** ㉕ 待处理报修数（equipment_repair.status=0） */
    private long pendingRepairs;
    private List<TrendPointOut> trend;
    private List<StatusPointOut> statusDist;
    private List<LabTopOut> labTop;

    public StatsOverviewOut() {
    }

    public StatsOverviewOut(long labs, long equipment, long users, long todayBookings, long pendingBookings,
                            long pendingRepairs, List<TrendPointOut> trend, List<StatusPointOut> statusDist,
                            List<LabTopOut> labTop) {
        this.labs = labs;
        this.equipment = equipment;
        this.users = users;
        this.todayBookings = todayBookings;
        this.pendingBookings = pendingBookings;
        this.pendingRepairs = pendingRepairs;
        this.trend = trend;
        this.statusDist = statusDist;
        this.labTop = labTop;
    }

    public long getLabs() {
        return labs;
    }

    public long getEquipment() {
        return equipment;
    }

    public long getUsers() {
        return users;
    }

    public long getTodayBookings() {
        return todayBookings;
    }

    public long getPendingBookings() {
        return pendingBookings;
    }

    public long getPendingRepairs() {
        return pendingRepairs;
    }

    public List<TrendPointOut> getTrend() {
        return trend;
    }

    public List<StatusPointOut> getStatusDist() {
        return statusDist;
    }

    public List<LabTopOut> getLabTop() {
        return labTop;
    }
}

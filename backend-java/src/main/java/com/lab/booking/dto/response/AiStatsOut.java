package com.lab.booking.dto.response;

/**
 * ⑮ 看板 AI 面板（GET /api/stats/ai，管理员专属）：近 7 天 AI 会话用量聚合。
 * 只统计 user_id 非空的行——评测脚本直连 8001 的流量写 NULL，天然排除。
 * cost_yuan 用 ⑨ usage_stats.py 同款定价常量（DeepSeek off-peak：
 * prompt $0.22/1M、completion $0.66/1M），展示口径在注释里说明。
 * ⑳.5 toolSuccess/toolFail/avgResponseMs 来自 ai_usage 新增列（Python 落库）：
 * 成功率由前端按 success/(success+fail) 计算，0/0 展示"—"；
 * avgResponseMs = 会话平均总耗时（请求→流结束，含工具轮/RAG）。
 */
public class AiStatsOut {

    private int days;
    private long sessions;
    private long promptTokens;
    private long completionTokens;
    private double costYuan;
    private double avgRounds;
    private long ragHits;
    private long toolSuccess;
    private long toolFail;
    private double avgResponseMs;

    public AiStatsOut() {
    }

    public AiStatsOut(int days, long sessions, long promptTokens, long completionTokens,
                      double costYuan, double avgRounds, long ragHits,
                      long toolSuccess, long toolFail, double avgResponseMs) {
        this.days = days;
        this.sessions = sessions;
        this.promptTokens = promptTokens;
        this.completionTokens = completionTokens;
        this.costYuan = costYuan;
        this.avgRounds = avgRounds;
        this.ragHits = ragHits;
        this.toolSuccess = toolSuccess;
        this.toolFail = toolFail;
        this.avgResponseMs = avgResponseMs;
    }

    public int getDays() {
        return days;
    }

    public long getSessions() {
        return sessions;
    }

    public long getPromptTokens() {
        return promptTokens;
    }

    public long getCompletionTokens() {
        return completionTokens;
    }

    public double getCostYuan() {
        return costYuan;
    }

    public double getAvgRounds() {
        return avgRounds;
    }

    public long getRagHits() {
        return ragHits;
    }

    public long getToolSuccess() {
        return toolSuccess;
    }

    public long getToolFail() {
        return toolFail;
    }

    public double getAvgResponseMs() {
        return avgResponseMs;
    }
}

package com.lab.booking.dto.response;

/**
 * ⑮ 看板 AI 面板（GET /api/stats/ai，管理员专属）：近 7 天 AI 会话用量聚合。
 * 只统计 user_id 非空的行——评测脚本直连 8001 的流量写 NULL，天然排除。
 * cost_yuan 用 ⑨ usage_stats.py 同款定价常量（DeepSeek off-peak：
 * prompt $0.22/1M、completion $0.66/1M），展示口径在注释里说明。
 */
public class AiStatsOut {

    private int days;
    private long sessions;
    private long promptTokens;
    private long completionTokens;
    private double costYuan;
    private double avgRounds;
    private long ragHits;

    public AiStatsOut() {
    }

    public AiStatsOut(int days, long sessions, long promptTokens, long completionTokens,
                      double costYuan, double avgRounds, long ragHits) {
        this.days = days;
        this.sessions = sessions;
        this.promptTokens = promptTokens;
        this.completionTokens = completionTokens;
        this.costYuan = costYuan;
        this.avgRounds = avgRounds;
        this.ragHits = ragHits;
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
}

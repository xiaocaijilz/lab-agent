package com.lab.booking.dto.response;

import java.time.LocalDateTime;

/**
 * AI 会话明细行（GET /api/stats/ai/sessions，管理员专属）：ai_usage 一行 = 一次
 * AI 对话（正常结束或中断）。列表口径与 /api/stats/ai 聚合一致——user_id 非空
 * （排除评测直连流量）+ 近 7 天 + id 倒序；详情接口不限 7 天（点进去的会话永远可查）。
 *
 * 用普通 POJO 而不是 record：由 MyBatis @Select 的 resultType 直接映射
 * （no-arg 构造 + setter，与 RepairOut/BookingOut 同款理由）；
 * cost_usd 不是 SQL 列——服务层按 ⑨ 同款定价（0.22/0.66 美元/1M token）
 * 算好 set 入，序列化输出 snake_case（全局 Jackson 策略）。
 * trace_id 是本表 2026-11-15 新增列：五层链路下钻的钥匙，NULL=改造前存量会话。
 */
public class AiSessionOut {

    private Long id;
    private Long userId;
    private String userName;
    private String userAccount;
    private Long promptTokens;
    private Long completionTokens;
    private Long toolRounds;
    private Long ragHits;
    private Integer finished;
    private Long toolSuccess;
    private Long toolFail;
    private Long responseMs;
    private String traceId;
    private LocalDateTime createTime;
    /** 单会话 token 成本（美元，服务层算好 set 入；存量 cost_yuan 字段名口径不清，新字段用美元明确标注） */
    private Double costUsd;

    public AiSessionOut() {
    }

    public Long getId() {
        return id;
    }

    public void setId(Long id) {
        this.id = id;
    }

    public Long getUserId() {
        return userId;
    }

    public void setUserId(Long userId) {
        this.userId = userId;
    }

    public String getUserName() {
        return userName;
    }

    public void setUserName(String userName) {
        this.userName = userName;
    }

    public String getUserAccount() {
        return userAccount;
    }

    public void setUserAccount(String userAccount) {
        this.userAccount = userAccount;
    }

    public Long getPromptTokens() {
        return promptTokens;
    }

    public void setPromptTokens(Long promptTokens) {
        this.promptTokens = promptTokens;
    }

    public Long getCompletionTokens() {
        return completionTokens;
    }

    public void setCompletionTokens(Long completionTokens) {
        this.completionTokens = completionTokens;
    }

    public Long getToolRounds() {
        return toolRounds;
    }

    public void setToolRounds(Long toolRounds) {
        this.toolRounds = toolRounds;
    }

    public Long getRagHits() {
        return ragHits;
    }

    public void setRagHits(Long ragHits) {
        this.ragHits = ragHits;
    }

    public Integer getFinished() {
        return finished;
    }

    public void setFinished(Integer finished) {
        this.finished = finished;
    }

    public Long getToolSuccess() {
        return toolSuccess;
    }

    public void setToolSuccess(Long toolSuccess) {
        this.toolSuccess = toolSuccess;
    }

    public Long getToolFail() {
        return toolFail;
    }

    public void setToolFail(Long toolFail) {
        this.toolFail = toolFail;
    }

    public Long getResponseMs() {
        return responseMs;
    }

    public void setResponseMs(Long responseMs) {
        this.responseMs = responseMs;
    }

    public String getTraceId() {
        return traceId;
    }

    public void setTraceId(String traceId) {
        this.traceId = traceId;
    }

    public LocalDateTime getCreateTime() {
        return createTime;
    }

    public void setCreateTime(LocalDateTime createTime) {
        this.createTime = createTime;
    }

    public Double getCostUsd() {
        return costUsd;
    }

    public void setCostUsd(Double costUsd) {
        this.costUsd = costUsd;
    }
}

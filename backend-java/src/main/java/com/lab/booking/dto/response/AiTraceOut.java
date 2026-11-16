package com.lab.booking.dto.response;

import java.util.List;

/**
 * AI 会话 trace 下钻响应（GET /api/stats/ai/sessions/{id}/trace，管理员专属）：
 * 按 ai_usage.trace_id 去 Java/Python 两侧日志 grep 还原五层链路。
 *
 * 优雅降级三态（degraded_reason，任何异常都不报 500——可观测性功能绝不能拖垮主流程）：
 *   no_trace_id    改造前存量会话（trace_id 为 NULL），不读文件，只回 session+metrics(null)
 *   log_not_found  两个日志尾部都没找到该 trace 的行（重启截断/文件缺失），logs 为空
 *   null           正常：logs 按时间升序，metrics 在 Python 账本行解析到时为非 null
 *
 * 用 record（纯响应组装，不经 MyBatis 映射），与 StatsOverviewOut 同款理由。
 */
public record AiTraceOut(AiSessionOut session, AiTraceMetricsOut metrics,
                         List<AiTraceLogOut> logs, String degradedReason) {

    /** Python 账本行（usage 汇总）解析出的分段指标；未解析到=null（前端隐藏指标卡） */
    public record AiTraceMetricsOut(Long promptTokens, Long completionTokens, Long calls,
                                    Long rounds, Long hits, Long toolOk, Long toolFail,
                                    Long ms, Long ragMs, Long toolMs, Long llmMs,
                                    String question, String answer) {
    }

    /** 链路中的一行日志。time 解析失败=null（前端显示"—"），行原样保留在 raw 不丢 */
    public record AiTraceLogOut(String time, String source, String layer, String text, String raw) {
    }
}

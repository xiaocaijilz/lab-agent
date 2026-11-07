package com.lab.booking.config;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.MDC;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.UUID;

/**
 * ⑧ trace_id 入口过滤器：每个请求一个 trace_id，放进 MDC 供 logback pattern
 * 打印（logging.pattern.console 里的 %X{traceId}），并写回响应头 X-Trace-Id。
 *
 * 取值规则：请求带 X-Trace-Id 头就沿用（Python AI 服务调 Java 工具接口时
 * 会把对话的 trace 带回来——一次对话的第五层日志与前三层同一个 id）；
 * 不带（前端直连请求）则生成一个（uuid 前 12 位，16^12≈2.8×10^14，
 * 请求量级下碰撞可忽略，比完整 UUID 短、日志不臃肿）。
 *
 * 过滤器比拦截器（AuthInterceptor / RateLimitInterceptor）更早执行，
 * 所以它们打的日志也带 trace。SSE 流式接口（/api/chat）的响应是逐帧
 * 提交的，trace 头必须在流开始前设置——过滤器位置正好满足。
 */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE)
public class TraceIdFilter extends OncePerRequestFilter {

    /** trace_id 的 request attribute 名：ChatController 从这里取，转发给 Python 8001 */
    public static final String ATTR = "traceId";

    @Override
    protected void doFilterInternal(HttpServletRequest request,
                                    HttpServletResponse response,
                                    FilterChain chain)
            throws ServletException, IOException {
        String traceId = request.getHeader("X-Trace-Id");
        if (traceId == null || traceId.isBlank()) {
            traceId = UUID.randomUUID().toString().replace("-", "").substring(0, 12);
        }
        MDC.put("traceId", traceId);
        request.setAttribute(ATTR, traceId);
        response.setHeader("X-Trace-Id", traceId);
        try {
            chain.doFilter(request, response);
        } finally {
            // 线程复用：不清 MDC 会把上一个请求的 trace 串到下一个请求的日志里
            MDC.remove("traceId");
        }
    }
}

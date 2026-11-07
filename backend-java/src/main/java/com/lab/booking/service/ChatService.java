package com.lab.booking.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.lab.booking.common.BusinessException;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.ChatMessageRequest;
import com.lab.booking.dto.request.ChatRequest;
import io.netty.channel.ChannelOption;
import jakarta.servlet.ServletOutputStream;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.buffer.DataBuffer;
import org.springframework.core.io.buffer.DataBufferUtils;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.client.reactive.ReactorClientHttpConnector;
import org.springframework.stereotype.Service;
import org.springframework.web.reactive.function.client.WebClient;
import org.springframework.web.reactive.function.client.WebClientRequestException;
import reactor.core.publisher.Mono;
import reactor.netty.http.client.HttpClient;

import java.io.IOException;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * AI 对话流式代理：POST /api/chat 透传给 127.0.0.1:8001 的 Python AI 服务，
 * SSE 帧逐块原样转发给前端。
 *
 * 与 Python 版（前端直连 8000）的差异只有一层转发，行为对齐：
 *   · 连接不上 8001（未启动/拒绝连接/3 秒连接超时）→ 503 信封
 *     "AI 服务未启动，请稍后重试"（Java 独有，Python 没有这个中转层）
 *   · 上游非 200（8001 的 401/422/503 信封，如"AI 助手未配置：……"）→
 *     原状态码 + 原 body 逐字节透传
 *   · 上游 200 → text/event-stream 逐块 write+flush（SSE 必须逐帧到达）
 *
 * HttpClient 只设连接超时 3 秒，不设 responseTimeout/ReadTimeout——那会掐长流。
 */
@Service
public class ChatService {

    private static final Logger log = LoggerFactory.getLogger(ChatService.class);

    private final ObjectMapper objectMapper;
    private final WebClient webClient;

    public ChatService(ObjectMapper objectMapper, @Value("${app.ai.base-url}") String baseUrl) {
        this.objectMapper = objectMapper;
        HttpClient httpClient = HttpClient.create()
                .option(ChannelOption.CONNECT_TIMEOUT_MILLIS, 3000);
        this.webClient = WebClient.builder()
                .baseUrl(baseUrl)
                .clientConnector(new ReactorClientHttpConnector(httpClient))
                .build();
    }

    public void proxy(ChatRequest data, String authHeader, String traceId, HttpServletResponse response) {
        // messages 缺省归一空表（对齐 Pydantic default_factory=list）
        List<ChatMessageRequest> messages =
                data.messages() == null ? List.of() : data.messages();
        String body;
        try {
            body = objectMapper.writeValueAsString(new ChatRequest(messages));
        } catch (JsonProcessingException e) {
            // 字段全是简单类型，序列化不可能失败；兜底走统一 500
            throw new BusinessException(500, "服务器内部错误");
        }

        log.info("AI 对话开始: traceId={}, 历史消息 {} 条", traceId, messages.size());
        AtomicBoolean responseStarted = new AtomicBoolean(false);
        try {
            webClient.post()
                    .uri("/api/chat")
                    // String bodyValue 默认走 text/plain，FastAPI 会把它当纯文本塞给
                    // Pydantic 模型 → "Input should be a valid dictionary..."；必须显式 JSON
                    .contentType(MediaType.APPLICATION_JSON)
                    .headers(h -> {
                        // 原样转发 Authorization 头：8001 会再验一遍 token
                        if (authHeader != null && !authHeader.isEmpty()) {
                            h.set(HttpHeaders.AUTHORIZATION, authHeader);
                        }
                        // ⑧ 对话 trace 带给 Python：两侧日志同一 id；Python 的
                        // 工具调用再把这个头带回 Java 工具接口（链路第五层）
                        if (traceId != null && !traceId.isEmpty()) {
                            h.set("X-Trace-Id", traceId);
                        }
                    })
                    .bodyValue(body)
                    .exchangeToMono(clientResponse -> {
                        responseStarted.set(true);
                        if (clientResponse.statusCode().is2xxSuccessful()) {
                            // SSE：设置流式响应头后逐块透传
                            response.setStatus(200);
                            response.setContentType("text/event-stream");
                            response.setHeader(HttpHeaders.CACHE_CONTROL, "no-cache");
                            response.setHeader("X-Accel-Buffering", "no");
                            final ServletOutputStream out;
                            try {
                                out = response.getOutputStream();
                            } catch (IOException e) {
                                return Mono.error(e);
                            }
                            return clientResponse.bodyToFlux(DataBuffer.class)
                                    .doOnNext(buffer -> {
                                        try {
                                            byte[] bytes = new byte[buffer.readableByteCount()];
                                            buffer.read(bytes);
                                            out.write(bytes);
                                            out.flush();
                                        } catch (IOException e) {
                                            // 客户端中途断开：响应已提交，只能中断流
                                            throw new ClientAbortedException(e);
                                        } finally {
                                            DataBufferUtils.release(buffer);
                                        }
                                    })
                                    .then();
                        }
                        // 上游非 200：原状态码 + 原 body 逐字节透传
                        response.setStatus(clientResponse.statusCode().value());
                        MediaType upstreamType = clientResponse.headers().contentType().orElse(null);
                        response.setContentType(upstreamType != null
                                ? upstreamType.toString() : MediaType.APPLICATION_JSON_VALUE);
                        return clientResponse.bodyToMono(byte[].class)
                                .flatMap(bytes -> {
                                    try {
                                        response.getOutputStream().write(bytes);
                                        response.getOutputStream().flush();
                                    } catch (IOException e) {
                                        return Mono.error(e);
                                    }
                                    return Mono.empty();
                                });
                    })
                    .onErrorResume(WebClientRequestException.class, e -> {
                        // 连接不上 8001：流还没开，还能返回统一 JSON 信封
                        if (!responseStarted.get()) {
                            writeJson(response, 503, Result.error(503, "AI 服务未启动，请稍后重试"));
                        } else {
                            // ⑧ 这里在 Reactor 线程上回调：MDC 是线程局部变量，
                            // 不跨 reactive 边界传播，所以显式拼 traceId（见计划文档 ⑧）
                            log.warn("AI 服务连接中断: traceId={}, {}", traceId, e.getMessage());
                        }
                        return Mono.empty();
                    })
                    .onErrorResume(e -> {
                        if (!responseStarted.get()) {
                            writeJson(response, 500, Result.error(500, "服务器内部错误"));
                        } else {
                            // 客户端 abort / 写入失败：响应已提交，只能记日志
                            log.warn("chat 响应流写入中断: traceId={}, {}", traceId, e.getMessage());
                        }
                        return Mono.empty();
                    })
                    .block();
        } catch (Exception e) {
            log.error("chat 代理异常: traceId={}", traceId, e);
            if (!response.isCommitted()) {
                writeJson(response, 500, Result.error(500, "服务器内部错误"));
            }
        }
    }

    private void writeJson(HttpServletResponse response, int status, Result<Void> result) {
        try {
            response.setStatus(status);
            response.setContentType(MediaType.APPLICATION_JSON_VALUE);
            response.getOutputStream().write(objectMapper.writeValueAsBytes(result));
            response.getOutputStream().flush();
        } catch (Exception e) {
            log.warn("写错误信封失败（响应可能已提交）: {}", e.getMessage());
        }
    }

    /** 客户端中途断开：区别于上游错误，只是终止流 */
    private static class ClientAbortedException extends RuntimeException {
        ClientAbortedException(IOException cause) {
            super(cause);
        }
    }
}

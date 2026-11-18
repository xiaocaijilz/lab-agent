package com.lab.booking.controller;

import com.lab.booking.config.TraceIdFilter;
import com.lab.booking.dto.request.ChatRequest;
import com.lab.booking.service.ChatService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import io.swagger.v3.oas.annotations.tags.Tag;

/**
 * AI 对话接口（对齐 api/chat.py）：登录即可用，流式返回。
 * 本控制器只做透传（SSE 代理到 8001 的 Python AI 服务）——流式写入在
 * ChatService 里完成，方法返回 void；校验失败（422）由 @Valid +
 * 全局异常处理器在开流之前拦截，仍是统一 JSON 信封。
 * ⑧ trace_id 由 TraceIdFilter 生成/沿用（已在 MDC 里），这里取出转发给
 * Python，两侧日志同一 id 可 grep。
 */
@RestController
@RequestMapping("/api/chat")
@Tag(name = "AI 聊天", description = "SSE 透传代理到 Python 8001")
public class ChatController {

    private final ChatService chatService;

    public ChatController(ChatService chatService) {
        this.chatService = chatService;
    }

    @PostMapping("")
    public void chat(@Valid @RequestBody ChatRequest data,
                     @RequestHeader(value = "Authorization", required = false) String authorization,
                     HttpServletRequest request,
                     HttpServletResponse response) {
        String traceId = (String) request.getAttribute(TraceIdFilter.ATTR);
        chatService.proxy(data, authorization, traceId, response);
    }
}

package com.lab.booking.dto.request;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Size;

import java.util.List;

/**
 * 聊天请求体（对齐 ChatRequest）：messages 上限 20 条，防止超长上下文打爆
 * 大模型接口的 token 上限。缺省时服务层归一为空表（对齐 Pydantic default_factory=list）。
 */
public record ChatRequest(
        @Size(max = 20) List<@Valid ChatMessageRequest> messages) {
}

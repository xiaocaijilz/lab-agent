package com.lab.booking.dto.request;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * 单条对话消息（对齐 ChatMessage）。role 只允许 user/assistant——system 提示词由
 * 后端自己拼，不允许前端传（谁都能改系统设定就乱套了）。
 */
public record ChatMessageRequest(
        @NotNull @Pattern(regexp = "^(user|assistant)$", message = "Input should be 'user' or 'assistant'") String role,
        @NotNull @Size(min = 1, max = 4000) String content) {
}

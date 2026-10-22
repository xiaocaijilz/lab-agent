package com.lab.booking.dto.request;

import jakarta.validation.constraints.Size;

/** 修改个人资料请求体（对齐 UserUpdate）：所有字段可选，null=不改（同 Pydantic 语义） */
public record UserUpdateRequest(
        @Size(max = 50) String name,
        @Size(max = 100) String email,
        @Size(max = 20) String phone,
        @Size(max = 255) String avatar) {
}

package com.lab.booking.dto.request;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/**
 * 注册请求体（对齐 UserRegister）。没有 role：注册进来一律 student，
 * 管理员账号由后台创建。email/phone 可选（null 跳过查重；空串按原样存，同 Pydantic）。
 */
public record RegisterRequest(
        @NotNull @Size(min = 3, max = 50) String account,
        @NotNull @Size(min = 6, max = 255) String password,
        @NotNull @Size(min = 1, max = 50) String name,
        @Size(max = 100) String email,
        @Size(max = 20) String phone) {
}

package com.lab.booking.dto.request;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/**
 * 管理员新增用户请求体（对齐 UserCreate）：role 可选（缺省 student，服务层默认），
 * 没有 avatar（默认头像 null）、没有 status（一律 1=正常）。
 */
public record UserCreateRequest(
        @NotNull @Size(min = 3, max = 50) String account,
        @NotNull @Size(min = 6, max = 255) String password,
        @NotNull @Size(min = 1, max = 50) String name,
        @Size(max = 20) String role,
        @Size(max = 100) String email,
        @Size(max = 20) String phone) {
}

package com.lab.booking.dto.request;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/** 登录请求体（对齐 schemas/auth.py 的 UserLogin：account 1~50，password 1~255） */
public record LoginRequest(
        @NotNull @Size(min = 1, max = 50) String account,
        @NotNull @Size(min = 1, max = 255) String password) {
}

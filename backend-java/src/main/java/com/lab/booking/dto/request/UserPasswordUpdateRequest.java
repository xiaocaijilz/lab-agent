package com.lab.booking.dto.request;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/** 修改密码请求体（对齐 UserPasswordUpdate）：old_password 1~255，new_password 6~255 */
public record UserPasswordUpdateRequest(
        @NotNull @Size(min = 1, max = 255) String oldPassword,
        @NotNull @Size(min = 6, max = 255) String newPassword) {
}

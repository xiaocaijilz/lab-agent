package com.lab.booking.dto.request;

import jakarta.validation.constraints.Size;

/**
 * 管理员编辑用户请求体（对齐 UserAdminUpdate）：
 *   email/phone 空串=清空（写回 null）；password 非 null 才重置（6~255）；
 *   name/role/status null=不改；role/status 取值在服务层把关。
 */
public record UserAdminUpdateRequest(
        @Size(max = 50) String name,
        @Size(max = 20) String role,
        @Size(max = 100) String email,
        @Size(max = 20) String phone,
        Integer status,
        @Size(min = 6, max = 255) String password) {
}

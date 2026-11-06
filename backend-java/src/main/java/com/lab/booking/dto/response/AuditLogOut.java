package com.lab.booking.dto.response;

import java.time.LocalDateTime;

/**
 * 审计日志列表响应项（全栈补强 ③）。全局 SNAKE_CASE 自动产出 snake_case 键
 * （user_id/error_msg/create_time），前端直接按 snake 键读。
 * 只读接口专用：没有请求 DTO、没有写端点。
 */
public record AuditLogOut(
        Long id,
        Long userId,
        String userName,
        String module,
        String action,
        String detail,
        Integer success,
        String errorMsg,
        String ip,
        LocalDateTime createTime) {
}

package com.lab.booking.dto.response;

import java.time.LocalDateTime;

/**
 * 用户信息响应体（对齐 UserOut）："安全版"用户数据，刻意没有 password /
 * update_time（多个接口共用，加字段会连累其它接口的响应）。
 * 服务层手工构造，等价于 Pydantic model_validate 的白名单过滤。
 */
public record UserOut(
        Long id,
        String account,
        String name,
        String role,
        String email,
        String phone,
        String avatar,
        Integer status,
        LocalDateTime createTime) {
}

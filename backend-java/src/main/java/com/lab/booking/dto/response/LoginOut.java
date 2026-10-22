package com.lab.booking.dto.response;

/** 登录成功响应数据（对齐 LoginOut）：token + 用户信息 */
public record LoginOut(String token, UserOut user) {
}

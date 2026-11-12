package com.lab.booking.handler;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/**
 * ㉓ 学生专属接口标记，与 @RequireAdmin 对称（403 仅学生可操作）。
 * 通知接口（未读列表/全部已读）是学生的私有信箱，管理员没有订阅语义
 * （审核推送只发给学生），直接 403 而不是空列表——权限边界说清楚，
 * 前端 studentOnly 守卫 + 后端本注解双层拦截。
 * 方法级优先、类级兜底，规则与 @RequireAdmin 一致。
 */
@Target({ElementType.TYPE, ElementType.METHOD})
@Retention(RetentionPolicy.RUNTIME)
public @interface RequireStudent {
}

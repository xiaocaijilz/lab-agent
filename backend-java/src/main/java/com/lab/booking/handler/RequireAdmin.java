package com.lab.booking.handler;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/**
 * 管理员专属接口标记，对应 Python 的 Depends(require_admin)（403 仅管理员可操作）。
 * 方法级优先、类级兜底：标在控制器类上则整个类都要管理员，标在方法上只对该方法生效。
 */
@Target({ElementType.TYPE, ElementType.METHOD})
@Retention(RetentionPolicy.RUNTIME)
public @interface RequireAdmin {
}

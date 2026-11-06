package com.lab.booking.audit;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/**
 * 操作审计注解（全栈补强 ③）：标注在管理员的敏感写接口上，由 {@link AuditLogAspect}
 * 拦下记录操作人/参数/结果到 audit_log 表（异步写，绝不拖慢业务）。
 *
 * module/action 存中文标签直接落库（如 预约审核/通过），查询页免映射层。
 * 只支持方法级：每个受审计操作显式声明自己的标签，不给 class 级合并留复杂度。
 *
 * 命名：AuditOperation（受审计的"操作"）区别于实体 entity.AuditLog（"日志记录"），
 * 同名会撞单类型导入。
 */
@Target(ElementType.METHOD)
@Retention(RetentionPolicy.RUNTIME)
public @interface AuditOperation {

    /** 模块中文标签，如 "预约审核" / "实验室管理" / "用户管理" */
    String module();

    /** 动作中文标签，如 "通过" / "新增" / "删除" */
    String action();
}

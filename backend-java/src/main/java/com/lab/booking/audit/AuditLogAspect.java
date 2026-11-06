package com.lab.booking.audit;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.lab.booking.entity.AuditLog;
import com.lab.booking.entity.User;
import com.lab.booking.handler.UserContext;
import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;

/**
 * 操作审计切面（全栈补强 ③）：拦下所有 @AuditLog 标注的 controller 写接口，
 * 记操作人/参数/结果/IP 后异步落库。
 *
 * 为什么切在 controller 层而不是 service 层：
 * ① service 方法带 @Transactional——切面在事务外，业务回滚抛异常时审计 insert
 *    跑在独立线程的独立 autocommit 事务里，绝不随业务数据一起回滚；
 * ② 审计目标是"管理员通过 HTTP 做了什么"，controller 层才有完整参数/IP 上下文。
 *
 * 时序保证：AuthInterceptor.preHandle 在本切面之前执行，UserContext 已填充；
 * 拦截器抛的 401/403 发生在 AOP 链之前，切面看不到——认证失败不留痕，正确。
 * 快照全部在请求线程完成：异步线程绝不碰 UserContext（afterCompletion 会清掉），
 * create_time 也在这填（操作时间而非异步写入时间，分页排序不漂）。
 */
@Aspect
@Component
public class AuditLogAspect {

    private final ObjectMapper objectMapper;   // Spring 管理的单例：SNAKE_CASE + LocalDateTime 格式
    private final AuditLogWriter auditLogWriter;

    public AuditLogAspect(ObjectMapper objectMapper, AuditLogWriter auditLogWriter) {
        this.objectMapper = objectMapper;
        this.auditLogWriter = auditLogWriter;
    }

    /**
     * 必须声明 throws Throwable 并原样重抛：BusinessException 是本应用唯一的失败信号，
     * GlobalExceptionHandler 按 e.code 映射 HTTP 状态码——吞掉会把它变成 200，
     * 包装会把它变成 500，都会改线上契约。
     */
    @Around("@annotation(operation)")
    public Object around(ProceedingJoinPoint pjp, AuditOperation operation) throws Throwable {
        User user = UserContext.get();
        AuditLog entity = new AuditLog();
        entity.setUserId(user == null ? null : user.getId());
        entity.setUserName(user == null ? "未知"
                : (user.getName() != null ? user.getName() : user.getAccount()));
        entity.setIp(UserContext.getIp());
        entity.setModule(operation.module());
        entity.setAction(operation.action());
        entity.setCreateTime(LocalDateTime.now());

        try {
            Object result = pjp.proceed();
            entity.setSuccess(1);
            return result;
        } catch (Throwable t) {
            entity.setSuccess(0);
            entity.setErrorMsg(AuditDetailUtil.errorMessage(t));
            throw t;   // 原样重抛，不改契约
        } finally {
            entity.setDetail(AuditDetailUtil.buildDetail(pjp, objectMapper));
            auditLogWriter.asyncInsert(entity);
        }
    }
}

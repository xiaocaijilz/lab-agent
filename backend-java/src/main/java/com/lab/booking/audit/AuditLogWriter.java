package com.lab.booking.audit;

import com.lab.booking.entity.AuditLog;
import com.lab.booking.mapper.AuditLogMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Component;

/**
 * 审计日志异步落库（全栈补强 ③）：切面把全物化好的实体丢给专用线程池写库，
 * 业务请求不等待数据库写入。审计是留痕手段，绝不能成为业务瓶颈。
 *
 * 两条铁律：
 * ① 实体必须已在请求线程全物化（操作人/IP/时间/参数快照）——本类绝不碰
 *    UserContext 等 ThreadLocal（异步线程上它们是空的）。
 * ② 必须跨 bean 调用（切面 → 本类）：同 bean 内部调用会绕过 @Async 代理，
 *    退化成同步执行。
 *
 * 写失败只 WARN：审计链路故障时丢日志可以接受（队列满时 AsyncConfig 也会丢弃），
 * 业务结果绝不受影响。
 */
@Component
public class AuditLogWriter {

    private static final Logger log = LoggerFactory.getLogger(AuditLogWriter.class);

    private final AuditLogMapper auditLogMapper;

    public AuditLogWriter(AuditLogMapper auditLogMapper) {
        this.auditLogMapper = auditLogMapper;
    }

    /** 异步写一条日志（autocommit 独立事务：业务回滚不影响审计留痕） */
    @Async("auditExecutor")
    public void asyncInsert(AuditLog auditLog) {
        try {
            auditLogMapper.insert(auditLog);
        } catch (Exception e) {
            log.warn("审计日志写入失败（本次操作将无留痕）：{}", e.getMessage());
        }
    }
}

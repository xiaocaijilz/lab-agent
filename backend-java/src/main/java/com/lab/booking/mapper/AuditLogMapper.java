package com.lab.booking.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.lab.booking.entity.AuditLog;

/**
 * 审计日志 Mapper：纯 BaseMapper CRUD（插入 + selectPage 查询），无需自定义 SQL。
 * 无 @Mapper 注解——@MapperScan("com.lab.booking.mapper") 统一扫描。
 */
public interface AuditLogMapper extends BaseMapper<AuditLog> {
}

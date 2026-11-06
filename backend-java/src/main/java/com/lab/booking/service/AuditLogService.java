package com.lab.booking.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.lab.booking.common.Result;
import com.lab.booking.dto.response.AuditLogOut;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.entity.AuditLog;
import com.lab.booking.mapper.AuditLogMapper;
import org.springframework.stereotype.Service;

import java.util.List;

/**
 * 审计日志查询（全栈补强 ③，只读）：管理员按关键字/结果分页查看操作留痕。
 * append-only 设计：本服务没有任何 insert/update/delete 方法，数据只由切面写入。
 */
@Service
public class AuditLogService {

    private final AuditLogMapper auditLogMapper;

    public AuditLogService(AuditLogMapper auditLogMapper) {
        this.auditLogMapper = auditLogMapper;
    }

    /**
     * 分页查询。keyword 同时 LIKE 操作人/模块/动作三列；success 非 null 才筛选。
     * 排序 create_time DESC + id DESC：时间相同（同秒多操作）时按 id 稳定倒序，
     * 分页不会因排序不稳定而重复/漏行。LIKE 无索引全表扫描——审计表本就不大，可接受。
     */
    public Result<PageData<AuditLogOut>> listLogs(long page, long pageSize, String keyword, Integer success) {
        // 关键词 None / 空串 / 全空格都按"不筛选"处理（对齐 listUsers 的 strip 约定）
        LambdaQueryWrapper<AuditLog> qw = new LambdaQueryWrapper<>();
        String kw = keyword == null ? "" : keyword.strip();
        if (!kw.isEmpty()) {
            qw.and(w -> w.like(AuditLog::getUserName, kw)
                    .or().like(AuditLog::getModule, kw)
                    .or().like(AuditLog::getAction, kw));
        }
        qw.eq(success != null, AuditLog::getSuccess, success);
        qw.orderByDesc(AuditLog::getCreateTime).orderByDesc(AuditLog::getId);

        Page<AuditLog> p = auditLogMapper.selectPage(new Page<>(page, pageSize), qw);
        List<AuditLogOut> items = p.getRecords().stream().map(this::toOut).toList();
        return Result.success(new PageData<>(p.getTotal(), items));
    }

    private AuditLogOut toOut(AuditLog a) {
        return new AuditLogOut(a.getId(), a.getUserId(), a.getUserName(), a.getModule(),
                a.getAction(), a.getDetail(), a.getSuccess(), a.getErrorMsg(), a.getIp(),
                a.getCreateTime());
    }
}

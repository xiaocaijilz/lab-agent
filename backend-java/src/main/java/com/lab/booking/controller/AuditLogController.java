package com.lab.booking.controller;

import com.lab.booking.common.Result;
import com.lab.booking.dto.response.AuditLogOut;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.handler.RequireAdmin;
import com.lab.booking.service.AuditLogService;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Size;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import io.swagger.v3.oas.annotations.tags.Tag;

/**
 * 操作审计日志接口（全栈补强 ③，只读 + 管理员专属）：
 * 数据只由 AuditLogAspect 写入，本控制器只有查询，没有任何写端点（append-only 硬约束）。
 * 查询参数约定 1:1 对齐 UserController.listUsers / BookingController.adminListBookings。
 */
@Validated
@RestController
@RequestMapping("/api/audit-log")
@Tag(name = "审计日志", description = "AOP 操作审计查询")
public class AuditLogController {

    private final AuditLogService auditLogService;

    public AuditLogController(AuditLogService auditLogService) {
        this.auditLogService = auditLogService;
    }

    /** 管理员分页查询操作日志（可按关键字/结果筛选） */
    @RequireAdmin
    @GetMapping("/list")
    public Result<PageData<AuditLogOut>> listLogs(
            @RequestParam(value = "page", defaultValue = "1") @Min(1) long page,
            @RequestParam(value = "page_size", defaultValue = "10") @Min(1) @Max(100) long pageSize,
            @RequestParam(value = "keyword", required = false) @Size(max = 50) String keyword,
            @RequestParam(value = "success", required = false) @Min(0) @Max(1) Integer success) {
        return auditLogService.listLogs(page, pageSize, keyword, success);
    }
}

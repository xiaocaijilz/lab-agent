package com.lab.booking.controller;

import com.lab.booking.audit.AuditOperation;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.RepairAcceptRequest;
import com.lab.booking.dto.request.RepairAssignRequest;
import com.lab.booking.dto.request.RepairCompleteRequest;
import com.lab.booking.dto.request.RepairCreateRequest;
import com.lab.booking.dto.request.RepairFaultCountRequest;
import com.lab.booking.dto.request.RepairProgressRequest;
import com.lab.booking.dto.request.RepairRejectRequest;
import com.lab.booking.dto.request.RepairStartRequest;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.dto.response.RepairAcceptOut;
import com.lab.booking.dto.response.RepairCompleteOut;
import com.lab.booking.dto.response.RepairDetailOut;
import com.lab.booking.dto.response.RepairOut;
import com.lab.booking.dto.response.RepairSummaryOut;
import com.lab.booking.handler.RequireAdmin;
import com.lab.booking.handler.RequireStudent;
import com.lab.booking.handler.UserContext;
import com.lab.booking.service.RepairService;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import io.swagger.v3.oas.annotations.tags.Tag;

/**
 * ㉕ 设备报修接口。学生三个接口（提交/我的列表/我的详情）用 @RequireStudent
 * （报修人只能是学生——管理员发现故障直接走设备管理停用，不走报修流程）；
 * 管理接口用 @RequireAdmin，写操作全带 @AuditOperation（③ 审计留痕）。
 *
 * 与需求文档 /api/admin/repairs 独立前缀的偏离：本项目无 admin 前缀惯例，
 * 统一挂在 /api/repair 下用 @RequireAdmin 方法级控制（BookingController 同款）。
 * 文档 10 节的"维修进度公开可见"砍掉——详情含维修过程描述，学生可见即可。
 */
@Validated
@RestController
@RequestMapping("/api/repair")
@Tag(name = "设备报修", description = "报修五态状态机/追加报修单")
public class RepairController {

    private final RepairService repairService;

    public RepairController(RepairService repairService) {
        this.repairService = repairService;
    }

    /** 学生提交报修（带图 file_ids 可选，最多 3 张）。新单一律待受理（0） */
    @RequireStudent
    @PostMapping("")
    public Result<RepairOut> submit(@Valid @RequestBody RepairCreateRequest data) {
        return repairService.submit(data, UserContext.get());
    }

    /** 学生"我的报修"分页（可选 status 筛选 0~4，不传=全部） */
    @RequireStudent
    @GetMapping("/my")
    public Result<PageData<RepairOut>> listMy(
            @RequestParam(value = "page", defaultValue = "1") @Min(1) long page,
            @RequestParam(value = "page_size", defaultValue = "10") @Min(1) @Max(100) long pageSize,
            @RequestParam(value = "status", required = false) @Min(0) @Max(4) Integer status) {
        return repairService.listMy(page, pageSize, status, UserContext.get());
    }

    /** 学生报修详情：主单 + 维修时间线 + 图片（他人报修单 404，不暴露存在性） */
    @RequireStudent
    @GetMapping("/my/{repair_id}")
    public Result<RepairDetailOut> myDetail(@PathVariable("repair_id") Long repairId) {
        return repairService.myDetail(repairId, UserContext.get());
    }

    /** 管理员报修列表：六维筛选 + 关键词（keyword 匹配报修人姓名/账号/设备名；
     *  date = YYYY-MM-DD 创建日期半开区间，格式错误 400） */
    @RequireAdmin
    @GetMapping("/admin/list")
    public Result<PageData<RepairOut>> listAdmin(
            @RequestParam(value = "page", defaultValue = "1") @Min(1) long page,
            @RequestParam(value = "page_size", defaultValue = "10") @Min(1) @Max(100) long pageSize,
            @RequestParam(value = "status", required = false) @Min(0) @Max(4) Integer status,
            @RequestParam(value = "priority", required = false) @Min(0) @Max(1) Integer priority,
            @RequestParam(value = "lab_id", required = false) @Min(1) Long labId,
            @RequestParam(value = "equipment_id", required = false) @Min(1) Long equipmentId,
            @RequestParam(value = "keyword", required = false) String keyword,
            @RequestParam(value = "date", required = false) String date) {
        return repairService.listAdmin(page, pageSize, status, priority, labId, equipmentId,
                keyword, date);
    }

    /** 管理页四态统计（待受理/已受理/维修中/已完成），列表页顶部统计卡用 */
    @RequireAdmin
    @GetMapping("/admin/summary")
    public Result<RepairSummaryOut> summary() {
        return repairService.summary();
    }

    /** 管理员报修详情（无归属限制） */
    @RequireAdmin
    @GetMapping("/admin/{repair_id}")
    public Result<RepairDetailOut> adminDetail(@PathVariable("repair_id") Long repairId) {
        return repairService.adminDetail(repairId);
    }

    /** 受理：待受理（0）→ 已受理（1）；勾选"设备需停用"则联动停用设备 */
    @RequireAdmin
    @AuditOperation(module = "报修管理", action = "受理")
    @PostMapping("/{repair_id}/accept")
    public Result<RepairAcceptOut> accept(@PathVariable("repair_id") Long repairId,
                                          @Valid @RequestBody RepairAcceptRequest data) {
        return repairService.accept(repairId, data, UserContext.get());
    }

    /** 驳回：待受理（0）→ 已驳回（4），原因必填，不碰设备；
     *  待确认追加（5）→ 已驳回（4）；驳回主单时级联驳回其名下待确认追加单 */
    @RequireAdmin
    @AuditOperation(module = "报修管理", action = "驳回")
    @PostMapping("/{repair_id}/reject")
    public Result<Void> reject(@PathVariable("repair_id") Long repairId,
                               @Valid @RequestBody RepairRejectRequest data) {
        return repairService.reject(repairId, data, UserContext.get());
    }

    /** ㉗·续 采纳追加报修：原单须已受理/维修中，追加单 5→6，fault_count 合并进原单 */
    @RequireAdmin
    @AuditOperation(module = "报修管理", action = "采纳追加报修")
    @PostMapping("/{repair_id}/appends/{append_id}/accept")
    public Result<Void> acceptAppend(@PathVariable("repair_id") Long repairId,
                                     @PathVariable("append_id") Long appendId) {
        return repairService.acceptAppend(repairId, appendId, UserContext.get());
    }

    /** 分配维修负责人：仅已受理/维修中可分配，不流转状态 */
    @RequireAdmin
    @AuditOperation(module = "报修管理", action = "分配维修负责人")
    @PostMapping("/{repair_id}/assign")
    public Result<Void> assign(@PathVariable("repair_id") Long repairId,
                               @Valid @RequestBody RepairAssignRequest data) {
        return repairService.assign(repairId, data, UserContext.get());
    }

    /** 开始维修：已受理（1）→ 维修中（2） */
    @RequireAdmin
    @AuditOperation(module = "报修管理", action = "开始维修")
    @PostMapping("/{repair_id}/start")
    public Result<Void> start(@PathVariable("repair_id") Long repairId,
                              @Valid @RequestBody RepairStartRequest data) {
        return repairService.start(repairId, data, UserContext.get());
    }

    /** 追加维修进度：仅已受理/维修中可追加，append-only 时间线 */
    @RequireAdmin
    @AuditOperation(module = "报修管理", action = "追加维修进度")
    @PostMapping("/{repair_id}/progress")
    public Result<Void> addProgress(@PathVariable("repair_id") Long repairId,
                                    @Valid @RequestBody RepairProgressRequest data) {
        return repairService.addProgress(repairId, data, UserContext.get());
    }

    /** ㉗ 调整影响台数：仅已受理/维修中（先后发现新故障时管理员追加台数），
     *  预约侧有效库存立即按新值扣减；不流转状态，记 ADJUST_FAULT 日志 */
    @RequireAdmin
    @AuditOperation(module = "报修管理", action = "调整影响台数")
    @PostMapping("/{repair_id}/fault-count")
    public Result<Void> adjustFaultCount(@PathVariable("repair_id") Long repairId,
                                         @Valid @RequestBody RepairFaultCountRequest data) {
        return repairService.adjustFaultCount(repairId, data, UserContext.get());
    }

    /** 确认维修完成：维修中（2）→ 已完成（3）；勾选"恢复可预约"则按本单恢复设备 */
    @RequireAdmin
    @AuditOperation(module = "报修管理", action = "确认完成")
    @PostMapping("/{repair_id}/complete")
    public Result<RepairCompleteOut> complete(@PathVariable("repair_id") Long repairId,
                                              @Valid @RequestBody RepairCompleteRequest data) {
        return repairService.complete(repairId, data, UserContext.get());
    }
}

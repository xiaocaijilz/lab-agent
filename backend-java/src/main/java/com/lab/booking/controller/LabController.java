package com.lab.booking.controller;

import com.lab.booking.audit.AuditOperation;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.LabCreateRequest;
import com.lab.booking.dto.request.LabUpdateRequest;
import com.lab.booking.dto.response.LabOption;
import com.lab.booking.dto.response.LabOut;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.handler.RequireAdmin;
import com.lab.booking.service.LabService;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Size;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import io.swagger.v3.oas.annotations.tags.Tag;

/**
 * 实验室接口（对齐 api/lab.py）：管理接口（list / POST / PUT / DELETE）管理员专属；
 * /options、/student、/student/{lab_id} 登录即可（学生只读）。
 */
@Validated
@RestController
@RequestMapping("/api/lab")
@Tag(name = "实验室", description = "实验室列表与可约性")
public class LabController {

    private final LabService labService;

    public LabController(LabService labService) {
        this.labService = labService;
    }

    /** 管理员分页列表 + 模糊搜索 */
    @RequireAdmin
    @GetMapping("/list")
    public Result<PageData<LabOut>> listLabs(
            @RequestParam(value = "page", defaultValue = "1") @Min(1) long page,
            @RequestParam(value = "page_size", defaultValue = "10") @Min(1) @Max(100) long pageSize,
            @RequestParam(value = "keyword", required = false) @Size(max = 50) String keyword) {
        return labService.listLabs(page, pageSize, keyword);
    }

    /** 实验室下拉选项（设备页"按实验室筛选"用）：登录即可，裸数组按名字排序 */
    @GetMapping("/options")
    public Result<List<LabOption>> listOptions() {
        return labService.listOptions();
    }

    /** 学生实验室列表：与管理员 /list 同一套数据（停用的也返回，前端贴"停用"角标） */
    @GetMapping("/student")
    public Result<PageData<LabOut>> listStudentLabs(
            @RequestParam(value = "page", defaultValue = "1") @Min(1) long page,
            @RequestParam(value = "page_size", defaultValue = "10") @Min(1) @Max(100) long pageSize,
            @RequestParam(value = "keyword", required = false) @Size(max = 50) String keyword) {
        return labService.listLabs(page, pageSize, keyword);
    }

    /** 学生查单个实验室（设备页头部信息用：实验室可能一台设备都没有） */
    @GetMapping("/student/{lab_id}")
    public Result<LabOut> getStudentLab(@PathVariable("lab_id") Long labId) {
        return labService.getLab(labId);
    }

    /** 管理员新增实验室：新建一律开放（1） */
    @RequireAdmin
    @AuditOperation(module = "实验室管理", action = "新增")
    @PostMapping("")
    public Result<LabOut> createLab(@Valid @RequestBody LabCreateRequest data) {
        return labService.createLab(data);
    }

    /** 管理员编辑实验室：传哪个字段改哪个（description/img 空串=清空） */
    @RequireAdmin
    @AuditOperation(module = "实验室管理", action = "编辑")
    @PutMapping("/{lab_id}")
    public Result<LabOut> updateLab(@PathVariable("lab_id") Long labId,
                                    @Valid @RequestBody LabUpdateRequest data) {
        return labService.updateLab(labId, data);
    }

    /** 管理员删除实验室（还有设备挂靠 / 有预约记录的不让删） */
    @RequireAdmin
    @AuditOperation(module = "实验室管理", action = "删除")
    @DeleteMapping("/{lab_id}")
    public Result<Void> deleteLab(@PathVariable("lab_id") Long labId) {
        return labService.deleteLab(labId);
    }
}

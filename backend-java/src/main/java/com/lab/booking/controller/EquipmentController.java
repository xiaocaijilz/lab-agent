package com.lab.booking.controller;

import com.lab.booking.audit.AuditOperation;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.EquipmentCreateRequest;
import com.lab.booking.dto.request.EquipmentUpdateRequest;
import com.lab.booking.dto.response.EquipmentOut;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.handler.RequireAdmin;
import com.lab.booking.service.EquipmentService;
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
import io.swagger.v3.oas.annotations.tags.Tag;

/**
 * 设备接口（对齐 api/equipment.py）：读（GET /list）登录即可——学生在实验室
 * 设备页要看设备；写（POST / PUT / DELETE）管理员专属。
 */
@Validated
@RestController
@RequestMapping("/api/equipment")
@Tag(name = "设备", description = "设备列表与实时库存")
public class EquipmentController {

    private final EquipmentService equipmentService;

    public EquipmentController(EquipmentService equipmentService) {
        this.equipmentService = equipmentService;
    }

    /** 设备分页列表 + 模糊搜索 + 按实验室筛选（lab_id 与 keyword 是 AND 关系） */
    @GetMapping("/list")
    public Result<PageData<EquipmentOut>> listEquipment(
            @RequestParam(value = "page", defaultValue = "1") @Min(1) long page,
            @RequestParam(value = "page_size", defaultValue = "10") @Min(1) @Max(100) long pageSize,
            @RequestParam(value = "keyword", required = false) @Size(max = 50) String keyword,
            @RequestParam(value = "lab_id", required = false) @Min(1) Long labId) {
        return equipmentService.listEquipment(page, pageSize, keyword, labId);
    }

    /** 管理员新增设备：新建一律正常（1） */
    @RequireAdmin
    @AuditOperation(module = "设备管理", action = "新增")
    @PostMapping("")
    public Result<EquipmentOut> createEquipment(@Valid @RequestBody EquipmentCreateRequest data) {
        return equipmentService.createEquipment(data);
    }

    /** 管理员编辑设备：传哪个字段改哪个（description/img 空串=清空；lab_id 可改） */
    @RequireAdmin
    @AuditOperation(module = "设备管理", action = "编辑")
    @PutMapping("/{equip_id}")
    public Result<EquipmentOut> updateEquipment(@PathVariable("equip_id") Long equipId,
                                                @Valid @RequestBody EquipmentUpdateRequest data) {
        return equipmentService.updateEquipment(equipId, data);
    }

    /** 管理员删除设备（有预约记录的不让删） */
    @RequireAdmin
    @AuditOperation(module = "设备管理", action = "删除")
    @DeleteMapping("/{equip_id}")
    public Result<Void> deleteEquipment(@PathVariable("equip_id") Long equipId) {
        return equipmentService.deleteEquipment(equipId);
    }
}

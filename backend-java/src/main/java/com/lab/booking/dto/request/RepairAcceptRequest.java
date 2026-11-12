package com.lab.booking.dto.request;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Size;

/**
 * ㉕ 受理报修请求体。
 * disable_equipment 缺省按 true（勾选"设备需停用维修"默认勾选）：故障设备
 * 默认不该继续可预约，管理员判断"不影响使用"时显式取消勾选（fail-closed，
 * 需求文档 6.3 的"管理员根据影响决定"）。
 */
public record RepairAcceptRequest(
        @Size(max = 255) String acceptRemark,
        Long assigneeId,
        @Min(0) @Max(1) Integer priority,
        Boolean disableEquipment) {
}

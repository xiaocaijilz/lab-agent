package com.lab.booking.dto.request;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/**
 * 新增设备请求体（对齐 EquipmentCreate）。status 不在请求体里：新建一律正常（1）；
 * lab_id 的实验室存在性由服务层校验（404 实验室不存在）。
 */
public record EquipmentCreateRequest(
        @NotNull Long labId,
        @NotNull @Size(min = 1, max = 100) String name,
        @NotNull @Size(min = 1, max = 100) String spec,
        @NotNull @Min(0) @Max(10000) Integer quantity,
        @Size(max = 2000) String description,
        @Size(max = 255) String img) {
}

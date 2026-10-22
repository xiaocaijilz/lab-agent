package com.lab.booking.dto.request;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Size;

/**
 * 编辑设备请求体（对齐 EquipmentUpdate）：全可选，null=不改；
 * description/img 空串=清空；status 取值、新实验室存在性、已有预约不可换实验室
 * 都在服务层把关。
 */
public record EquipmentUpdateRequest(
        Long labId,
        @Size(max = 100) String name,
        @Size(max = 100) String spec,
        @Min(0) @Max(10000) Integer quantity,
        @Size(max = 2000) String description,
        @Size(max = 255) String img,
        Integer status) {
}

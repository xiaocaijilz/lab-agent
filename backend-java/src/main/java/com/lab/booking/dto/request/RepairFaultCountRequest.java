package com.lab.booking.dto.request;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;

/**
 * ㉗ 调整影响台数请求体：维修过程中先后发现新故障（同型号第二台也坏了）时，
 * 管理员把本单影响台数追加上去——预约侧有效库存立即按新值扣减，堵住
 * "受理后第二台才坏 → fault_count 少算 → 放行坏设备"的 under-count 洞。
 * 仅已受理/维修中可调；1..设备库存（上限由服务层校验）。
 */
public record RepairFaultCountRequest(
        @NotNull @Min(1) Integer faultCount) {
}

package com.lab.booking.dto.request;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import java.time.LocalDate;

/**
 * 预约请求体（对齐 BookingCreate）：status 不在请求体里（新预约一律 1=待审核）。
 * lab_id/equipment 的存在与停用、日期不早于今天、结束晚于开始、开放时间内、
 * 时段冲突全部由服务层校验（要查库）。
 */
public record BookingCreateRequest(
        @NotNull Long labId,
        Long equipmentId,
        @NotNull LocalDate bookDate,
        @NotNull @Pattern(regexp = "^([01]\\d|2[0-3]):[0-5]\\d$") String startTime,
        @NotNull @Pattern(regexp = "^([01]\\d|2[0-3]):[0-5]\\d$") String endTime,
        @Size(max = 255) String remark) {
}

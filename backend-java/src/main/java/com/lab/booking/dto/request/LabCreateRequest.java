package com.lab.booking.dto.request;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** 新增实验室请求体（对齐 LabCreate）。status 不在请求体里：新建一律开放（1）。 */
public record LabCreateRequest(
        @NotNull @Size(min = 1, max = 100) String name,
        @Size(max = 2000) String description,
        @Size(max = 255) String img,
        @NotNull @Size(min = 1, max = 100) String location,
        @NotNull @Min(1) @Max(10000) Integer capacity,
        @NotNull @Pattern(regexp = "^([01]\\d|2[0-3]):[0-5]\\d$") String openTime,
        @NotNull @Pattern(regexp = "^([01]\\d|2[0-3]):[0-5]\\d$") String closeTime) {
}

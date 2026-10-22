package com.lab.booking.dto.request;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * 编辑实验室请求体（对齐 LabUpdate）：全可选，null=不改；
 * description/img 空串=清空；status 取值 0/1 与"关闭晚于开放"在服务层把关
 * （只改一个时间字段时要和库里的旧值合并再比，schema 层做不了）。
 */
public record LabUpdateRequest(
        @Size(max = 100) String name,
        @Size(max = 2000) String description,
        @Size(max = 255) String img,
        @Size(max = 100) String location,
        @Min(1) @Max(10000) Integer capacity,
        @Pattern(regexp = "^([01]\\d|2[0-3]):[0-5]\\d$") String openTime,
        @Pattern(regexp = "^([01]\\d|2[0-3]):[0-5]\\d$") String closeTime,
        Integer status) {
}

package com.lab.booking.dto.response;

/** 实验室下拉选项（对齐 LabOption）：只带下拉框用得上的 id + name */
public record LabOption(Long id, String name) {
}

package com.lab.booking.dto.response;

import java.time.LocalDateTime;

/** 实验室信息响应体（对齐 LabOut），刻意没有 update_time（理由同 UserOut） */
public record LabOut(
        Long id,
        String name,
        String description,
        String img,
        String location,
        Integer capacity,
        String openTime,
        String closeTime,
        Integer status,
        LocalDateTime createTime) {
}

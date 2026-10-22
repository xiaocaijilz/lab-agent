package com.lab.booking.dto.response;

import java.time.LocalDateTime;

/** 上传成功后的文件信息（对齐 FileOut） */
public record FileOut(
        Long id,
        String filename,
        Integer size,
        String contentType,
        String url,
        Long uploaderId,
        LocalDateTime createTime) {
}

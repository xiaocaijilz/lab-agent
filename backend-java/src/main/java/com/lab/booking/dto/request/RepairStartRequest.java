package com.lab.booking.dto.request;

import jakarta.validation.constraints.Size;

/**
 * ㉕ 开始维修请求体。进度说明可空（受理说明里可能已写过），
 * 状态流转：已受理（1）→ 维修中（2）。
 */
public record RepairStartRequest(
        @Size(max = 1000) String content) {
}

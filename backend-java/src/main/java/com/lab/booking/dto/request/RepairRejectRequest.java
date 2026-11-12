package com.lab.booking.dto.request;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/**
 * ㉕ 驳回报修请求体。驳回原因必填（学生要能看到为什么被驳回），
 * 驳回不删除记录（append-only，需求文档 4.4）。
 */
public record RepairRejectRequest(
        @NotBlank @Size(max = 255) String rejectReason) {
}

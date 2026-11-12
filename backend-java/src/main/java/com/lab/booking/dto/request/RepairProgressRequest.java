package com.lab.booking.dto.request;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/**
 * ㉕ 追加维修进度请求体。进度说明必填——维修日志是 append-only 的业务
 * 时间线，空白进度没有记录价值。不流转状态（old/new_status 都是 NULL），
 * 仅已受理/维修中的报修单可追加。
 */
public record RepairProgressRequest(
        @NotBlank @Size(max = 1000) String content) {
}

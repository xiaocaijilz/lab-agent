package com.lab.booking.dto.request;

import jakarta.validation.constraints.NotNull;

/**
 * ㉕ 分配维修负责人请求体。assignee 指向现有 user 表（管理员本人或指定
 * 负责人，需求文档 2.3：V1 不建独立维修人员角色）。仅已受理/维修中的
 * 报修单可分配。
 */
public record RepairAssignRequest(
        @NotNull Long assigneeId) {
}

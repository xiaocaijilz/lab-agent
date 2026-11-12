package com.lab.booking.dto.response;

import java.time.LocalDateTime;

/**
 * ㉕ 维修日志单条（报修详情时间线的节点）。record：服务层手工组装
 * （JOIN user 取操作人姓名），不走 XML resultType。
 */
public record RepairLogOut(
        Long id,
        String actionType,
        Integer oldStatus,
        Integer newStatus,
        String content,
        Long operatorId,
        String operatorName,
        LocalDateTime createTime) {
}

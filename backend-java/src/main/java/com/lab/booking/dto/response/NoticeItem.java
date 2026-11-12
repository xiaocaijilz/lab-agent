package com.lab.booking.dto.response;

import java.time.LocalDateTime;

/**
 * ㉓ 未读通知单条（GET /api/notifications/unread 的 items 元素）。
 * 刻意只给展示必需字段：title + message 够弹窗和徽标用，
 * booking_id/repair_id 供前端按类型跳转（我的预约/我的报修）联动，
 * create_time 给列表排序展示。两类通知各带各的 ID，另一类恒 NULL。
 */
public record NoticeItem(
        Long id,
        String type,
        Long bookingId,
        Long repairId,
        String title,
        String message,
        LocalDateTime createTime) {
}

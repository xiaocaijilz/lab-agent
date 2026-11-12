package com.lab.booking.dto.response;

import java.util.List;

/**
 * ㉓ 未读通知信封（GET /api/notifications/unread）：
 * count = 全部未读数（首页徽标 = 消息总入口），
 * bookingCount / repairCount = 分类型未读（㉖ 徽标分流：我的预约只亮
 * booking_review、我的报修只亮 repair_update——此前三菜单共用 count，
 * 预约审核通知也会点亮"我的报修"），
 * items = 最新至多 5 条（登录弹窗/展示）。
 * count 和 items 分开算——徽标要全量计数，列表只要最近的几屏，不用全查。
 */
public record UnreadNotificationsOut(
        int count,
        int bookingCount,
        int repairCount,
        List<NoticeItem> items) {
}

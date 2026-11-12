package com.lab.booking.dto.response;

import java.util.List;

/**
 * ㉓ 未读通知信封（GET /api/notifications/unread）：
 * count = 全部未读数（菜单徽标），items = 最新至多 5 条（登录弹窗/展示）。
 * count 和 items 分开算——徽标要全量计数，列表只要最近的几屏，不用全查。
 */
public record UnreadNotificationsOut(int count, List<NoticeItem> items) {
}

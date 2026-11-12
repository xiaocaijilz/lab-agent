/**
 * ㉓ 审核通知信箱接口封装：后端 /api/notifications/*（学生专属，管理员 403）
 *
 * WS 只负责"在线秒达"；学生离线期间的审核结果落在 notification 表里，
 * 这里两个接口补上离线缺口（登录时拉未读 + 查看后标记已读）。
 *
 * 分层约定同 api/booking.js：页面 → api（接口封装）→ request（axios）。
 * 后端对应：controller/NotificationController（@RequireStudent，仅学生可操作）。
 */
import request from '@/utils/request'

/**
 * 拉未读通知：GET /api/notifications/unread。
 * 返回 data：{ count = 全部未读数（菜单徽标），items = 最新至多 5 条
 * [{id, type, booking_id, title, message, create_time}]（登录弹窗展示最新一条）} */
export function getUnreadNotifications() {
  return request.get('/api/notifications/unread')
}

/**
 * 标记已读：POST /api/notifications/read-all。
 * 学生进首页 = 全部；㉖ 起可传 config { params: { type } } 只清一类
 * （进我的预约 type=booking_review、进我的报修 type=repair_update）。
 */
export function markAllNotificationsRead(config) {
  return request.post('/api/notifications/read-all', null, config)
}

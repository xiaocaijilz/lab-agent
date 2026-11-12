/**
 * ⑲ 审核通知的全局状态（Pinia store）：WS 消息 → 界面联动的中转站。
 * ㉓ 离线补偿：徽标改为"DB 未读数"为底（登录拉取），WS 推送只是在线增量。
 *
 * WS 客户端（utils/ws.js）不碰 UI，它把消息交给 Layout 的 handler；
 * handler 按 type 分发，booking_review 消息调 pushNotice 进这里。界面三处
 * 订阅它：
 *   - Layout 的菜单徽标：unread 未读数（系统首页 + 我的预约两个入口），
 *     进入这两个页面时 clearUnread 清掉（并落库标记已读）；
 *   - mybooking.vue：watch last —— 人在"我的预约"页时收到推送立刻刷新列表；
 *   - StudentHome.vue：watch last —— 人在学生首页时收到推送立刻刷新四卡。
 * 弹窗（ElNotification）由 Layout 的 handler 直接弹，不进 store（弹窗是
 * 一次性副作用，不需要响应式状态）。
 *
 * ㉓ 两处数据源的分工（避免双通道打架）：
 *   - fetchUnread（登录/进后台时）→ 拉 DB 未读 count 重置徽标。学生离线期间的
 *     审核结果只在这条路上（WS 推送当时根本没在线连接）；
 *   - pushNotice（WS 在线推送）→ unread+1 增量。此时 DB 行也已经 INSERT 了
 *     （审核时先持久化再推送），学生之后进首页/我的预约 clearUnread 会把
 *     DB 行一并标已读，两边最终一致。
 * last 只由 WS 推送写入（页面 watch 它做"列表立刻刷新"），拉取路径不碰它——
 * 拉取是"补旧账"，不需要触发刷新。
 */

import { ref } from 'vue'
import { defineStore, storeToRefs } from 'pinia'
import { getUnreadNotifications, markAllNotificationsRead } from '@/api/notification'

export const useNoticeStore = defineStore('notice', () => {
  /** 未读审核通知数（徽标）；进入首页/我的预约时清零 */
  const unread = ref(0)
  /** 最近一条 WS 推送（mybooking/StudentHome watch 它触发刷新） */
  const last = ref(null)

  /** WS 收到 booking_review 消息时调用（在线实时通道） */
  function pushNotice(msg) {
    unread.value++
    last.value = msg
  }

  /**
   * ㉓ 登录/进后台时拉取 DB 未读：重置徽标计数，返回 items（最新至多 5 条，
   * 供 Layout 弹最新一条提醒）。失败由调用方兜底（徽标没有也不影响主体功能）。
   */
  async function fetchUnread() {
    const res = await getUnreadNotifications()
    const data = res?.data ?? {}
    unread.value = data.count ?? 0
    return data.items ?? []
  }

  /** 用户查看了通知相关页面：本地清零 + 落库标记已读（幂等，失败静默——
   *  下次登录还会拉出这些未读，不丢消息，只是多提醒一次） */
  function clearUnread() {
    if (unread.value > 0) {
      markAllNotificationsRead().catch(() => {})
    }
    unread.value = 0
  }

  return { unread, last, pushNotice, fetchUnread, clearUnread }
})

/** 页面用的薄封装：storeToRefs 解 state 保响应性（与 stores/user.js 同款理由） */
export function useNotice() {
  const store = useNoticeStore()
  const { unread, last } = storeToRefs(store)
  return {
    unread,
    last,
    pushNotice: store.pushNotice,
    fetchUnread: store.fetchUnread,
    clearUnread: store.clearUnread
  }
}

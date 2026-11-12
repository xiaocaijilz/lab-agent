/**
 * ⑲ 审核通知的全局状态（Pinia store）：WS 消息 → 界面联动的中转站。
 * ㉓ 离线补偿：徽标改为"DB 未读数"为底（登录拉取），WS 推送只是在线增量。
 *
 * WS 客户端（utils/ws.js）不碰 UI，它把消息交给 Layout 的 handler；
 * handler 按 type 分发，booking_review 消息调 pushNotice 进这里。界面三处
 * 订阅它：
 *   - Layout 的菜单徽标：unread 未读数（系统首页 + 我的预约 + 我的报修
 *     三个入口）。㉗·续 徽标持久：不再"进页面即清"（点进页面的动作会杀死
 *     菜单徽标），改为 mybooking/myrepair 页面顶部横幅 + "知道了"按钮
 *     显式调 clearUnread；
 *   - mybooking.vue：watch last —— 人在"我的预约"页时收到推送立刻刷新列表；
 *   - StudentHome.vue：watch last —— 人在学生首页时收到推送立刻刷新四卡。
 * 弹窗（ElNotification）由 Layout 的 handler 直接弹，不进 store（弹窗是
 * 一次性副作用，不需要响应式状态）。
 *
 * ㉓ 两处数据源的分工（避免双通道打架）：
 *   - fetchUnread（登录/进后台时）→ 拉 DB 未读 count 重置徽标。学生离线期间的
 *     审核结果只在这条路上（WS 推送当时根本没在线连接）；
 *   - pushNotice（WS 在线推送）→ unread+1 增量。此时 DB 行也已经 INSERT 了
 *     （审核时先持久化再推送），学生之后在 mybooking/myrepair 页点横幅
 *     "知道了"调 clearUnread 会把 DB 行一并标已读，两边最终一致。
 * last 只由 WS 推送写入（页面 watch 它做"列表立刻刷新"），拉取路径不碰它——
 * 拉取是"补旧账"，不需要触发刷新。
 */

import { computed, ref } from 'vue'
import { defineStore, storeToRefs } from 'pinia'
import { getUnreadNotifications, markAllNotificationsRead } from '@/api/notification'

/**
 * ㉖ 徽标分流（修复"预约审核通知同时点亮我的预约和我的报修"）：
 * 三个入口各亮各的数——
 *   系统首页 = 合计（消息总入口）；我的预约 = booking_review；
 *   我的报修 = repair_update。
 * pushNotice 按 msg.type 归账；clearUnread(type) 只清对应类型
 * （进我的预约不动报修徽标，反之亦然），首页清全部。
 */
export const useNoticeStore = defineStore('notice', () => {
  /** 分类型未读数（徽标数据源） */
  const unreadBooking = ref(0)
  const unreadRepair = ref(0)
  /** 合计（系统首页徽标 = 消息总入口） */
  const unread = computed(() => unreadBooking.value + unreadRepair.value)
  /** 最近一条 WS 推送（mybooking/StudentHome watch 它触发刷新） */
  const last = ref(null)

  /** WS 收到 booking_review / repair_update 消息时调用（在线实时通道） */
  function pushNotice(msg) {
    if (msg.type === 'repair_update') {
      unreadRepair.value++
    } else {
      unreadBooking.value++
    }
    last.value = msg
  }

  /**
   * ㉓ 登录/进后台时拉取 DB 未读：重置徽标计数，返回 items（最新至多 5 条，
   * 供 Layout 弹最新一条提醒）。失败由调用方兜底（徽标没有也不影响主体功能）。
   */
  async function fetchUnread() {
    const res = await getUnreadNotifications()
    const data = res?.data ?? {}
    unreadBooking.value = data.booking_count ?? 0
    unreadRepair.value = data.repair_count ?? 0
    return data.items ?? []
  }

  /**
   * 用户查看了通知相关页面：本地清零 + 落库标记已读（幂等，失败静默——
   * 下次登录还会拉出这些未读，不丢消息，只是多提醒一次）。
   * type 缺省 = 全部（系统首页总入口）；'booking_review'/'repair_update'
   * 只清对应类型（㉖ 徽标分流）。
   */
  function clearUnread(type) {
    const dirty = type
      ? (type === 'repair_update' ? unreadRepair.value : unreadBooking.value)
      : unread.value
    if (dirty > 0) {
      markAllNotificationsRead(type ? { params: { type } } : undefined).catch(() => {})
    }
    if (type === 'repair_update') {
      unreadRepair.value = 0
    } else if (type === 'booking_review') {
      unreadBooking.value = 0
    } else {
      unreadBooking.value = 0
      unreadRepair.value = 0
    }
  }

  return { unread, unreadBooking, unreadRepair, last, pushNotice, fetchUnread, clearUnread }
})

/** 页面用的薄封装：storeToRefs 解 state 保响应性（与 stores/user.js 同款理由） */
export function useNotice() {
  const store = useNoticeStore()
  const { unread, unreadBooking, unreadRepair, last } = storeToRefs(store)
  return {
    unread,
    unreadBooking,
    unreadRepair,
    last,
    pushNotice: store.pushNotice,
    fetchUnread: store.fetchUnread,
    clearUnread: store.clearUnread
  }
}

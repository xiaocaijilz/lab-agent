/**
 * ⑲ 审核通知的全局状态（Pinia store）：WS 消息 → 界面联动的中转站。
 *
 * WS 客户端（utils/ws.js）不碰 UI，它把消息交给 Layout 的 handler；
 * handler 按 type 分发，booking_review 消息调 pushNotice 进这里。界面三处
 * 订阅它：
 *   - Layout 的菜单徽标：unread 未读数（系统首页 + 我的预约两个入口），
 *     进入这两个页面时 clearUnread 清掉；
 *   - mybooking.vue：watch last —— 人在"我的预约"页时收到推送立刻刷新列表；
 *   - StudentHome.vue：watch last —— 人在学生首页时收到推送立刻刷新四卡。
 * 弹窗（ElNotification）由 Layout 的 handler 直接弹，不进 store（弹窗是
 * 一次性副作用，不需要响应式状态）。
 *
 * last 存最近一条通知原样对象（含 booking_id/status/message/时间等），
 * 每次推送都是新对象引用，watch(last) 每次都会触发。
 */

import { ref } from 'vue'
import { defineStore, storeToRefs } from 'pinia'

export const useNoticeStore = defineStore('notice', () => {
  /** 未读审核通知数（徽标）；进入首页/我的预约时清零 */
  const unread = ref(0)
  /** 最近一条通知（mybooking/StudentHome watch 它触发刷新） */
  const last = ref(null)

  /** WS 收到 booking_review 消息时调用 */
  function pushNotice(msg) {
    unread.value++
    last.value = msg
  }

  /** 用户查看了通知相关页面，徽标清零 */
  function clearUnread() {
    unread.value = 0
  }

  return { unread, last, pushNotice, clearUnread }
})

/** 页面用的薄封装：storeToRefs 解 state 保响应性（与 stores/user.js 同款理由） */
export function useNotice() {
  const store = useNoticeStore()
  const { unread, last } = storeToRefs(store)
  return { unread, last, pushNotice: store.pushNotice, clearUnread: store.clearUnread }
}

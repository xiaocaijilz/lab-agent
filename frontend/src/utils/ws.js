/**
 * ⑲ WebSocket 通知客户端（原生 WebSocket API，零依赖）。
 *
 * 项目里三种"拿服务端消息"的方式在这里集齐（对应计划文档 ⑲ 节的选型对比）：
 *   看板用轮询（简单低频、天然聚合）—— AdminDashboard.vue 的定时器；
 *   chat 用 SSE（单向流式、打字机效果）—— chat.vue 的 EventSource；
 *   通知用 WS（双向、<1s 到达）——本文件。
 *
 * 三个工程点（计划文档点名的）：
 *   1. 心跳保活：每 25s 发 {"type":"ping"}。浏览器协议层的 ping/pong 帧对 JS
 *      不可见，保活必须走应用层文本消息——没有流量的话中间代理（nginx 等）
 *      默认 60s 左右会掐掉空闲连接；服务端 70s 空闲超时回收死连接，25s 心跳
 *      保证健康连接永远够不到这个阈值。同时用"60s 没收到任何消息"判断连接
 *      已死（对端网络断了但 TCP 没及时暴露），主动 close 触发重连。
 *   2. 断线重连（指数退避）：1s → 2s → 4s … 封顶 30s。区分两类失败：
 *      - 建连成功的连接断了（网络闪断/代理掐线）→ 无限重试，恢复即续；
 *      - 握手被拒/建连即断（token 失效、账号被禁用）→ 连续 5 次失败放弃，
 *        死循环重试没有意义，token 失效自有 axios 401 踢回登录页兜底。
 *   3. 握手认证：token 走 query 参数——浏览器 WebSocket API 不能自定义请求头
 *      （new WebSocket(url) 只有 url 和子协议两个参数），token 只能放 URL。
 *      服务端 WsHandshakeInterceptor 验签 + 黑名单 + 查库，401 拒握手。
 *
 * 用法（Layout.vue 是唯一入口）：
 *   connectWs(handler)  —— 学生登录进入 Layout 时调用；handler 收到服务端 JSON
 *   disconnectWs()      —— 退出登录时调用（也是 onBeforeUnmount 的兜底）
 * 消息在 handler 里按 type 分发（connected/pong/booking_review），
 * 与页面的联动（弹窗/徽标/刷新）走 Pinia notice store，本文件不碰 UI。
 */

import { getToken } from '@/utils/auth'

// 心跳间隔 25s：代理空闲超时一般 60s，留一倍余量；小于服务端 70s 空闲回收
const HEARTBEAT_MS = 25000
// 60s 没收到任何消息 = 连接已死（对端断网但 TCP 没及时暴露）
const DEAD_AFTER_MS = 60000
// 重连退避：1s 起倍增至 30s 封顶；建连失败连续 5 次放弃
const RETRY_BASE_MS = 1000
const RETRY_MAX_MS = 30000
const MAX_FAILED_ATTEMPTS = 5

let ws = null
let onMessage = null
let heartbeatTimer = null
let retryTimer = null
let lastActivityAt = 0 // 最近一次收到服务端消息的时间（心跳判死用）
let everConnected = false // 本次会话里是否成功建连过（决定重试策略）
let failedAttempts = 0 // 连续失败计数（成功建连即清零）
let closedByUser = false // 主动断开标记：置位后不再重连

/** 学生登录进入后台后调用。handler(msg) 收到服务端 JSON 对象 */
export function connectWs(handler) {
  onMessage = handler
  closedByUser = false
  open()
}

/** 退出登录/离开后台时调用：清定时器、关连接、不再重连 */
export function disconnectWs() {
  closedByUser = true
  clearTimers()
  if (ws) {
    // onclose 里会判断 closedByUser 直接返回，不再排重连
    ws.close()
    ws = null
  }
}

function open() {
  const token = getToken()
  if (!token || closedByUser) {
    return
  }
  // 走 vite 代理（/ws 有 ws: true），浏览器视角始终同源，无跨域问题
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  ws = new WebSocket(`${proto}://${location.host}/ws/notify?token=${encodeURIComponent(token)}`)

  ws.onopen = () => {
    everConnected = true
    failedAttempts = 0
    lastActivityAt = Date.now()
    startHeartbeat()
    // 状态桥：QA/浏览器验收用它断言"连接已建立"（连接状态不进 UI，只写 DOM 属性）
    document.documentElement.setAttribute('data-ws', 'open')
  }

  ws.onmessage = (event) => {
    lastActivityAt = Date.now()
    try {
      const msg = JSON.parse(event.data)
      if (onMessage) {
        onMessage(msg)
      }
    } catch {
      // 非 JSON 帧（理论不会出现，服务端只发 JSON）：忽略
    }
  }

  // close 和 error 都走到 onclose：onerror 只记日志，统一由 onclose 排重连
  ws.onerror = () => {
    console.warn('[ws] 连接异常')
  }

  ws.onclose = () => {
    ws = null
    stopHeartbeat()
    document.documentElement.setAttribute('data-ws', 'closed')
    if (closedByUser || !getToken()) {
      return
    }
    scheduleRetry()
  }
}

function startHeartbeat() {
  stopHeartbeat()
  heartbeatTimer = setInterval(() => {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      return
    }
    // 判死：60s 内没有任何消息（连 pong 都没有）→ 连接实际已死，主动断开
    // 走重连。光靠 TCP 半开连接会一直"看起来活着"
    if (Date.now() - lastActivityAt > DEAD_AFTER_MS) {
      console.warn('[ws] 心跳超时判定连接已死，主动重连')
      ws.close()
      return
    }
    ws.send(JSON.stringify({ type: 'ping' }))
  }, HEARTBEAT_MS)
}

function stopHeartbeat() {
  if (heartbeatTimer) {
    clearInterval(heartbeatTimer)
    heartbeatTimer = null
  }
}

/** 指数退避重连：1s→2s→4s…30s 封顶（失败计数成功建连即清零，所以退避只在
 *  连续失败时增长）。两类失败策略不同：从未成功建连过（token 被 401 拒握手/
 *  账号被禁用）→ 连续 5 次放弃，死循环没有意义，token 失效自有 axios 的 401
 *  拦截踢回登录页，登录后重新进来；成功建连后的断线（网络闪断/后端重启）→
 *  无限重试（封顶 30s 一次），服务恢复即续连。 */
function scheduleRetry() {
  if (retryTimer) {
    clearTimeout(retryTimer)
  }
  if (!everConnected && failedAttempts >= MAX_FAILED_ATTEMPTS) {
    console.warn('[ws] 建连从未成功且连续失败超限，放弃重连，等待下次登录')
    return
  }
  failedAttempts++
  const delay = Math.min(RETRY_BASE_MS * 2 ** (failedAttempts - 1), RETRY_MAX_MS)
  console.warn(`[ws] ${delay}ms 后第 ${failedAttempts} 次重连尝试`)
  retryTimer = setTimeout(open, delay)
}

function clearTimers() {
  stopHeartbeat()
  if (retryTimer) {
    clearTimeout(retryTimer)
    retryTimer = null
  }
}

// ==================== ㉓ bfcache 僵尸连接治理 ====================
// 整页导航（goto/关标签页/F5）时，Chromium 可能把旧页面放进 bfcache 冻结，
// 旧页面的 WS 连接不会立刻被浏览器关闭——服务端 userId→Session 映射里会
// 留下一个"僵尸连接"：它还能收到推送（TCP 正常送达），只是页面冻着看不到，
// 要等服务端 70s 空闲回收才消失。实测：QA 场景里学生"离开后台"后审核，
// 推送仍报"送达 1 条连接"（就是这条僵尸）。
// 治理：pagehide 主动断开（正常注销路径的 disconnectWs 之后走到这里是幂等）；
// bfcache 恢复（pageshow persisted=true）时重连——登录态还在就续上，
// 不在（已退出/已过期）就保持断开。SPA 内部路由切换不触发 pagehide，无干扰。
window.addEventListener('pagehide', () => disconnectWs())
window.addEventListener('pageshow', (event) => {
  if (event.persisted && onMessage && !closedByUser && getToken()) {
    connectWs(onMessage)
  }
})

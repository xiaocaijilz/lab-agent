/**
 * AI 对话助手的"接口封装"：POST /api/chat（SSE 流式）
 *
 * 为什么不用项目统一的 request（axios）？axios 的响应拦截器会等
 * 响应完整返回才交出来，流式回答会被憋成"一次性弹出"；而且拦截器
 * 超时只有 10 秒，大模型想得久一点就直接断。所以这里用原生 fetch
 * 自己读 ReadableStream，逐块解析后端推来的 SSE 事件。
 *
 * 手动补上了 request.js 拦截器做的两件事（绕过 axios 就没人替你做）：
 *   1. 请求头带 Authorization: Bearer <token>
 *   2. 401 时清登录态、踢回登录页（token 过期时点发送会走到这里）
 *
 * 两条响应路径靠响应头 content-type 区分（与后端 api/chat.py 约定）：
 *   text/event-stream → 流式事件：{type: "meta"|"sources"|"delta"|"tool"|"confirm_booking"|"done"|"error", ...}
 *   其他（JSON）       → 开流之前就失败了（503 未配 key / 401 / 422），
 *                        按全站统一格式 {code, message, data} 取 message 提示
 *
 * ⑧ trace_id：流首帧 meta 事件带 trace_id（JSON 分支从响应头 X-Trace-Id 取），
 * 失败提示自动拼上"（本次对话 ID：xxx）"——用户截图错误气泡即可复现整条链。
 */

import { getToken, removeToken, removeUserInfo } from '@/utils/auth'
import router from '@/router'

/**
 * 发送对话并流式接收回答
 * @param {Array<{role: 'user'|'assistant', content: string}>} messages 历史对话（最多 20 条，不含 system）
 * @param {Object} handlers
 * @param {AbortSignal} handlers.signal  停止生成时 abort 用的信号
 * @param {(text: string) => void} handlers.onDelta   每收到一段回答增量
 * @param {(evt: {name: string, status: 'start'|'done', args?: Object}) => void} handlers.onTool
 *   ⑤ 工具调用进度：AI 查询实时预约数据时后端推 tool 事件，界面显示状态行
 * @param {(payload: Object) => void} handlers.onConfirmBooking
 *   ④ 预约草稿预检通过：后端推 confirm_booking 事件，payload 字段名对齐
 *   Java POST /api/booking 请求体（lab_id/equipment_id/book_date/start_time/
 *   end_time/remark + lab_name 等展示字段），页面弹确认框，用户确认后调
 *   createBooking 真正提交
 * @param {() => void} handlers.onDone   回答正常结束
 * @param {(message: string) => void} handlers.onError 失败提示（开流前 JSON 错误 / 流中途 error 事件都走这里）
 * @param {(titles: string[]) => void} handlers.onSources
 *   ㉗ RAG 来源：检索命中时后端在流首推 sources 事件（meta 之后），
 *   titles = 命中文档标题列表，页面在回答气泡下方渲染"参考：…"
 */
export async function streamChat(messages, { signal, onDelta, onTool, onConfirmBooking, onDone, onError, onSources }) {
  let res
  try {
    res = await fetch('/api/chat', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        // 绕过了 axios 拦截器，token 要自己加（取法同 request.js）
        Authorization: `Bearer ${getToken()}`,
      },
      body: JSON.stringify({ messages }),
      signal,
    })
  } catch (e) {
    // AbortError = 用户点了"停止"，是主动行为，静默返回（别弹"网络异常"）
    if (e.name === 'AbortError') return
    onError('网络异常，请确认后端服务已启动')
    return
  }

  // ---- 非流分支：开流之前失败，后端返回统一格式 JSON ----
  const contentType = res.headers.get('content-type') || ''
  if (!contentType.includes('text/event-stream')) {
    const body = await res.json().catch(() => null)
    // ⑧ Java 代理在响应头回传 trace（TraceIdFilter），失败提示带上对话 ID
    const traceId = res.headers.get('x-trace-id')
    const suffix = traceId ? `（本次对话 ID：${traceId}）` : ''
    onError((body?.message || `请求失败（${res.status}）`) + suffix)
    // 与 request.js 拦截器行为对齐：401 清登录态踢回登录页
    if (res.status === 401) {
      removeToken()
      removeUserInfo()
      router.push('/login')
    }
    return
  }

  // ---- 流式分支：ReadableStream + TextDecoder 逐块解析 SSE ----
  const reader = res.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = '' // 没凑成完整事件（\n\n 结尾）的残块先攒着
  let finished = false
  let traceId = '' // ⑧ 流首帧 meta 事件带下来，失败提示拼"本次对话 ID"

  const traceSuffix = () => (traceId ? `（本次对话 ID：${traceId}）` : '')

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    // stream: true 是关键：中文一个字 3 个字节，可能被网络层拦腰截断，
    // 不设的话半个汉字会解码成乱码 �，攒到下一块才补全
    buffer += decoder.decode(value, { stream: true })
    buffer = buffer.replace(/\r\n/g, '\n') // 防御性：容忍 \r\n 行尾

    // 事件之间用空行分隔，按 \n\n 切；切不动的残块留在 buffer 等下一块数据
    let idx
    while ((idx = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, idx)
      buffer = buffer.slice(idx + 2)
      for (const line of block.split('\n')) {
        if (!line.startsWith('data:')) continue
        let evt
        try {
          evt = JSON.parse(line.slice(5).trim())
        } catch {
          continue // 坏行跳过
        }
        if (evt.type === 'meta') traceId = evt.trace_id || ''
        else if (evt.type === 'sources') onSources?.(evt.titles || [])
        else if (evt.type === 'delta') onDelta(evt.content)
        else if (evt.type === 'tool') onTool?.(evt)
        else if (evt.type === 'confirm_booking') onConfirmBooking?.(evt.payload)
        else if (evt.type === 'done') {
          finished = true
          onDone()
        } else if (evt.type === 'error') {
          finished = true
          onError(evt.message + traceSuffix())
        }
      }
    }
  }

  // 流被异常掐断（既没 done 也没 error，且不是用户主动停止）：
  // 已收到的内容留给页面，这里补一个提示
  if (!finished && !signal?.aborted) onError('连接中断，请重试' + traceSuffix())
}

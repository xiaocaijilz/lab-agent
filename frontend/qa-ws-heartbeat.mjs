/**
 * ⑲ WebSocket 心跳保活实测（2026-11-09）：
 *
 * 两条连接同时开 95 秒（> 服务端 70s maxSessionIdleTimeout）：
 *   A. 每 25s 发 {"type":"ping"} 的心跳连接 → 应存活、pong ≥ 3 次；
 *   B. 完全静默的连接 → 服务端 70s 空闲回收（close 帧或连接直接死掉），
 *      95s 后 readyState ≠ OPEN。
 * 一起证明"心跳保活"与"服务端死连接回收"两侧都在工作——中间代理会掐
 * 空闲连接，没有心跳这条链路活不过 60s。
 *
 * 用法：node C:/Users/86187/.claude/skills/browser-automation/browser.mjs \
 *        http://localhost:5173/login --script ./qa-ws-heartbeat.mjs
 * 耗时约 100 秒（脚本内固定等待 95s，QA 脚本自身会退出）。
 */

export default async function run(page, ui) {
  const result = await page.evaluate(async () => {
    // 登录拿学生 token
    const loginRes = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ account: 'stu1018', password: 'Vtest123456' })
    })
    const token = (await loginRes.json()).data.token
    const url = `ws://${location.host}/ws/notify?token=${encodeURIComponent(token)}`

    // A：心跳连接
    const a = { sock: new WebSocket(url), pongs: 0, closed: false, reason: '' }
    a.sock.onmessage = (e) => {
      const msg = JSON.parse(e.data)
      if (msg.type === 'pong') a.pongs++
    }
    a.sock.onclose = (e) => { a.closed = true; a.reason = `code=${e.code}` }
    const pingTimer = setInterval(() => {
      if (a.sock.readyState === WebSocket.OPEN) a.sock.send(JSON.stringify({ type: 'ping' }))
    }, 25000)

    // B：静默连接（不发任何消息，等被服务端空闲回收）
    const b = { sock: new WebSocket(url), closed: false, reason: '' }
    b.sock.onclose = (e) => { b.closed = true; b.reason = `code=${e.code}` }

    // 等两条都建连（connected 确认帧到达 = A 收到第一条消息也算活动）
    await new Promise((resolve) => {
      a.sock.onmessage = (e) => {
        const msg = JSON.parse(e.data)
        if (msg.type === 'pong') a.pongs++
        if (msg.type === 'connected') resolve()
      }
    })

    // 固定等 95 秒（> 服务端 70s 空闲阈值 + 至少 3 个心跳周期）
    await new Promise(r => setTimeout(r, 95000))
    clearInterval(pingTimer)
    const aOpen = a.sock.readyState === WebSocket.OPEN
    const bOpen = b.sock.readyState === WebSocket.OPEN
    a.sock.close()
    b.sock.close()
    return {
      heartbeatAlive: aOpen,                 // A 撑过 95s
      heartbeatPongs: a.pongs,               // A 收到的 pong 数
      silentReaped: !bOpen,                  // B 被服务端回收
      silentReason: b.reason,
      heartbeatReason: a.reason
    }
  })

  const checks = {
    心跳连接存活95秒: result.heartbeatAlive,
    收到至少3次pong: result.heartbeatPongs >= 3,
    静默连接被服务端空闲回收: result.silentReaped
  }
  return {
    allPass: Object.values(checks).every(Boolean),
    checks,
    detail: result
  }
}

/**
 * ⑲ WebSocket 审核通知浏览器验收：业务闭环全链路（2026-11-09）
 *
 * 场景（对照计划文档 ⑲ 节）：
 *   学生登录 → Layout 自动连 WS（data-ws=open 断言）→ 学生提交预约 →
 *   管理员审核通过 → 学生端当场弹 ElNotification + 菜单徽标 +1 +
 *   "我的预约"列表不刷新自动变"已通过"（watch last 联动）→
 *   第二条预约被拒绝 → 弹"未通过"通知 + 徽标 +2 + 列表自动变"已拒绝" →
 *   点菜单回首页（SPA 路由切换）→ 徽标清零 → 坏 token 握手被 401 拒。
 *
 * 用法：node C:/Users/86187/.claude/skills/browser-automation/browser.mjs \
 *        http://localhost:5173/login --script ./qa-websocket.mjs
 *
 * 前置：后端 8000（含 ⑲ 代码）+ 前端 5173 已起；
 *       测试账号 stu1018（学生）/ admin_test_1020（管理员）。
 * 数据准备：脚本自己经接口造两条预约再审核（预约记录属正常业务数据，
 * 状态即终态，无删除接口——可接受）。
 */

export default async function run(page, ui) {
  await page.setViewportSize({ width: 1440, height: 900 })
  const login = async (user, pass) => {
    await page.goto('http://localhost:5173/login')
    await page.waitForTimeout(800)
    await page.locator('input[placeholder="请输入账号"]').fill(user)
    await page.locator('input[placeholder="请输入密码"]').fill(pass)
    await page.getByRole('button', { name: '登录' }).click()
    await page.waitForURL('**/manager/home', { timeout: 15000 })
  }

  // 借接口做事（admin 登录/提交预约/审核）：全在浏览器侧完成，fetch 走
  // vite 代理同源。page.evaluate(fn, arg) 的 arg 传 token 等上下文
  const checks = {}

  // ============ 学生登录 → 我的预约 → 等 WS 建连 ============
  await login('stu1018', 'Vtest123456')
  // 未读基线（相对断言）：stu1018 可能带着历史未读行（其他 QA/真实使用
  // 留下的），徽标期望值一律相对基线算，脚本才能反复跑
  const baseline = await page.evaluate(async () => {
    const res = await fetch('/api/notifications/unread', {
      headers: { Authorization: 'Bearer ' + localStorage.getItem('token') }
    }).then(r => r.json().catch(() => null))
    return res?.data?.count ?? 0
  })
  await page.goto('http://localhost:5173/manager/mybooking')
  // WS 建连断言：ws.js onopen 写 documentElement 的 data-ws 属性（状态桥）
  await page.waitForFunction(
    () => document.documentElement.getAttribute('data-ws') === 'open',
    { timeout: 10000 }
  )
  checks.学生登录即连WS = true
  // 基线>0 时 Layout 的 fetchUnread 会在登录时弹"最新一条未读"提醒——把它
  // 关掉再审核，后面 waitForFunction 等的才是审核当场的新弹窗，不会被登录弹窗顶替
  if (baseline > 0) {
    await page.waitForTimeout(1500)
    await page.evaluate(() =>
      [...document.querySelectorAll('.el-notification__closeBtn')].forEach(b => b.click())
    )
  }

  // ============ 学生提交预约 + 管理员审核通过（接口驱动） ============
  const approved = await page.evaluate(async () => {
    const api = (path, opts = {}) =>
      fetch(path, { ...opts, headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) } })
        .then(async r => ({ status: r.status, body: await r.json().catch(() => null) }))
    const auth = t => ({ Authorization: 'Bearer ' + t })
    const studentToken = localStorage.getItem('token')
    // 管理员登录拿 token（login 不需要 auth 头）
    const adminLogin = await api('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ account: 'admin_test_1020', password: 'Vtest123456' })
    })
    const adminToken = adminLogin.body?.data?.token
    if (!adminToken) return { error: 'admin 登录失败: ' + JSON.stringify(adminLogin) }
    // 找一台开放状态的实验室（学生视角列表走 /api/lab/student，/api/lab/list 是管理员接口）
    const labs = await api('/api/lab/student?page=1&page_size=5', { headers: auth(studentToken) })
    const lab = (labs.body?.data?.items || []).find(l => l.status === 1)
    if (!lab) return { error: '没有可用实验室' }
    // 随机未来日期 + 错开时段：冲突（400）就换时段重试，最多 8 次
    let booking = null
    for (let i = 0; i < 8 && !booking; i++) {
      const d = new Date(Date.now() + (7 + i) * 86400000)
      const date = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
      const h = 9 + (i % 6)
      const start = `${String(h).padStart(2, '0')}:00`, end = `${String(h + 1).padStart(2, '0')}:00`
      const res = await api('/api/booking', {
        method: 'POST', headers: auth(studentToken),
        body: JSON.stringify({ lab_id: lab.id, equipment_id: null, book_date: date, start_time: start, end_time: end, remark: 'WS验收-通过' })
      })
      if (res.status === 200) booking = res.body?.data
    }
    if (!booking) return { error: '造预约失败（冲突重试 8 次未成）' }
    const approve = await api(`/api/booking/${booking.id}/approve`, { method: 'POST', headers: auth(adminToken) })
    return { bookingId: booking.id, labId: lab.id, approveStatus: approve.status, adminToken }
  })
  checks.造预约并审核通过 = !!approved.bookingId && approved.approveStatus === 200

  // ============ 学生端实时表现：弹窗 + 徽标 + 列表自动刷新 ============
  await page.waitForFunction(
    () => [...document.querySelectorAll('.el-notification')].some(n => n.innerText.includes('预约审核通过')),
    { timeout: 15000 }
  )
  const notifText = await page.evaluate(() => {
    const n = [...document.querySelectorAll('.el-notification')].find(x => x.innerText.includes('预约审核通过'))
    return n ? n.innerText.replace(/\n/g, ' | ') : ''
  })
  checks.通过通知弹窗含文案 = notifText.includes('已通过审核')
  // 菜单徽标 = 基线+1（㉔ 起三个入口都挂 .menu-unread 胶囊：
  // 系统首页 + 我的预约 + 我的报修）
  const badge1 = await page.evaluate((expected) => {
    const b = [...document.querySelectorAll('.menu-unread')].map(x => x.innerText.trim())
    return b.length === 3 && b.every(t => t === String(expected))
  }, baseline + 1)
  checks.三菜单徽标为基线加1 = badge1
  // 我的预约列表自动刷新：该行状态当场变已通过（watch last → loadList）。
  // 用 waitForFunction 轮询——通知弹窗和列表刷新几乎同时发生，刷新是异步
  // 网络请求，一次 evaluate 会踩竞态
  checks.列表无刷新自动变已通过 = await page
    .waitForFunction(
      () => {
        const row = [...document.querySelectorAll('.el-table__row')].find(r => r.innerText.includes('WS验收-通过'))
        return !!row && row.innerText.includes('已通过')
      },
      null,
      { timeout: 8000 }
    )
    .then(() => true)
    .catch(() => false)

  // ============ 第二条预约被拒绝：未通过弹窗 + 徽标 +2 ============
  const rejected = await page.evaluate(async ({ adminToken, studentToken, labId }) => {
    const api = (path, opts = {}) =>
      fetch(path, { ...opts, headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) } })
        .then(async r => ({ status: r.status, body: await r.json().catch(() => null) }))
    const auth = t => ({ Authorization: 'Bearer ' + t })
    let booking = null
    for (let i = 0; i < 8 && !booking; i++) {
      const d = new Date(Date.now() + (14 + i) * 86400000)
      const date = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
      const h = 9 + (i % 6)
      const start = `${String(h).padStart(2, '0')}:00`, end = `${String(h + 1).padStart(2, '0')}:00`
      const res = await api('/api/booking', {
        method: 'POST', headers: auth(studentToken),
        body: JSON.stringify({ lab_id: labId, equipment_id: null, book_date: date, start_time: start, end_time: end, remark: 'WS验收-拒绝' })
      })
      if (res.status === 200) booking = res.body?.data
    }
    if (!booking) return { error: '第二条预约造不出' }
    const reject = await api(`/api/booking/${booking.id}/reject`, { method: 'POST', headers: auth(adminToken) })
    return { bookingId: booking.id, rejectStatus: reject.status }
  }, { adminToken: approved.adminToken, studentToken: await page.evaluate(() => localStorage.getItem('token')), labId: approved.labId })
  checks.第二条被拒接口200 = rejected.rejectStatus === 200
  await page.waitForFunction(
    () => [...document.querySelectorAll('.el-notification')].some(n => n.innerText.includes('预约审核未通过')),
    { timeout: 15000 }
  )
  const badge2 = await page.evaluate((expected) =>
    [...document.querySelectorAll('.menu-unread')].map(x => x.innerText.trim()).every(t => t === String(expected))
  , baseline + 2)
  checks.徽标累计为基线加2 = badge2
  checks.拒绝行自动变已拒绝 = await page
    .waitForFunction(
      () => {
        const row = [...document.querySelectorAll('.el-table__row')].find(r => r.innerText.includes('WS验收-拒绝'))
        return !!row && row.innerText.includes('已拒绝')
      },
      null,
      { timeout: 8000 }
    )
    .then(() => true)
    .catch(() => false)

  // ============ 点菜单回首页（SPA 路由切换）→ 徽标清零 ============
  // 必须走菜单点击而不是 page.goto：goto 是整页刷新，store 内存归零是
  // "假清零"，测不到 Layout 路由 watch 的清零逻辑
  await page.locator('.el-menu-item', { hasText: '系统首页' }).click()
  await page.waitForTimeout(800)
  const badgeCleared = await page.evaluate(() => {
    const contents = [...document.querySelectorAll('.menu-unread')].filter(x => x.offsetParent !== null)
    return contents.length === 0
  })
  checks.点菜单回首页徽标清零 = badgeCleared

  // ============ 坏 token 握手被 401 拒 ============
  const handshakeRejected = await page.evaluate(() =>
    new Promise((resolve) => {
      const sock = new WebSocket(`ws://${location.host}/ws/notify?token=bad-token-qa`)
      let gotMessage = false
      sock.onmessage = () => { gotMessage = true }
      sock.onopen = () => resolve({ ok: false, reason: '不该建连成功' })
      sock.onclose = () => resolve({ ok: !gotMessage, reason: '连接被服务端拒绝（预期 401）' })
      setTimeout(() => resolve({ ok: false, reason: '超时未关闭' }), 5000)
    })
  )
  checks.坏token握手被拒 = handshakeRejected.ok

  return {
    allPass: Object.values(checks).every(Boolean),
    checks,
    bookingApproved: approved.bookingId,
    bookingRejected: rejected.bookingId,
    notifText,
    handshake: handshakeRejected.reason
  }
}

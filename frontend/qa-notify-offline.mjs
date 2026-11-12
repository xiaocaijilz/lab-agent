/**
 * ㉓ 审核通知离线补偿浏览器验收（2026-11-10）：复刻用户手测撞上的缺口——
 * "学生退出登录期间审核通过 → 学生重登后必须收到提醒（徽标 + 弹窗）"。
 *
 * 场景（与 qa-websocket.mjs 的"在线秒达"互补，两脚本合起来是双通道全链路）：
 *   学生登录（WS 在线）→ 记未读基线 → 造预约 → 离开后台（WS 断开，模拟离线）
 *   → 管理员审核通过（此时推送无在线连接，只落 notification 表）
 *   → API 断言未读 +1、最新一条标题/booking_id 正确、管理员访问 403
 *   → 学生重新登录 → 徽标 = 基线+1 + 弹窗"预约审核通过"（拉取通道补上）
 *   → 点菜单进我的预约 → 徽标清零 + API 断言 DB 未读全部标已读。
 *
 * 用法：node C:/Users/86187/.claude/skills/browser-automation/browser.mjs \
 *        http://localhost:5173/login --script ./qa-notify-offline.mjs
 *
 * 前置：后端 8000（含 ㉓ 代码）+ 前端 5173 已起；
 *       测试账号 stu1018（学生）/ admin_test_1020（管理员）。
 * 数据准备：造一条预约并审核（状态即终态，属正常业务数据）。
 * 断言全部相对基线计数——stu1018 可能带着历史未读（旧 QA 运行留下的行），
 * 脚本自己先读基线再算期望值。
 */

export default async function run(page, ui) {
  await page.setViewportSize({ width: 1440, height: 900 })
  const checks = {}
  const step = async (name, fn) => {
    console.log(`[qa-step] ${name} url=${page.url()}`)
    const r = await fn()
    console.log(`[qa-step] ${name} done`)
    return r
  }

  const login = async (user, pass) => {
    await page.goto('http://localhost:5173/login')
    await page.waitForTimeout(800)
    await page.locator('input[placeholder="请输入账号"]').fill(user)
    await page.locator('input[placeholder="请输入密码"]').fill(pass)
    await page.getByRole('button', { name: '登录' }).click()
    await page.waitForURL('**/manager/home', { timeout: 15000 })
  }

  // ============ 1. 学生登录 → WS 在线 → 记未读基线 + 造预约 ============
  await step('1-login', () => login('stu1018', 'Vtest123456'))
  await step('1-ws-open', () => page.waitForFunction(
    () => document.documentElement.getAttribute('data-ws') === 'open',
    { timeout: 10000 }
  ))
  checks.学生登录即连WS = true
  const ctx = await step('1-context', () => page.evaluate(async () => {
    const api = (path, opts = {}) =>
      fetch(path, { ...opts, headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) } })
        .then(async r => ({ status: r.status, body: await r.json().catch(() => null) }))
    const auth = { Authorization: 'Bearer ' + localStorage.getItem('token') }
    // 未读基线（stu1018 可能带着历史未读行，期望值要相对它算）
    const unread = await api('/api/notifications/unread', { headers: auth })
    // 管理员登录拿 token + 立刻试通知接口（学生专属，应 403）
    const adminLogin = await api('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ account: 'admin_test_1020', password: 'Vtest123456' })
    })
    const adminToken = adminLogin.body?.data?.token
    const adminUnread = await api('/api/notifications/unread', { headers: { Authorization: 'Bearer ' + adminToken } })
    // 造一条待审核预约（未来日期 + 错开时段，冲突就换时段重试）
    const labs = await api('/api/lab/student?page=1&page_size=5', { headers: auth })
    const lab = (labs.body?.data?.items || []).find(l => l.status === 1)
    if (!lab) return { error: '没有可用实验室' }
    let booking = null
    for (let i = 0; i < 8 && !booking; i++) {
      const d = new Date(Date.now() + (21 + i) * 86400000)
      const date = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0')
      const h = 9 + (i % 6)
      const start = String(h).padStart(2, '0') + ':00', end = String(h + 1).padStart(2, '0') + ':00'
      const res = await api('/api/booking', {
        method: 'POST', headers: auth,
        body: JSON.stringify({ lab_id: lab.id, equipment_id: null, book_date: date, start_time: start, end_time: end, remark: '离线验收' })
      })
      if (res.status === 200) booking = res.body?.data
    }
    if (!booking) return { error: '造预约失败（冲突重试 8 次未成）' }
    return {
      baseline: unread.body?.data?.count ?? -1,
      bookingId: booking.id,
      adminUnreadStatus: adminUnread.status,
      adminToken
    }
  }))
  if (ctx.error) {
    return { allPass: false, checks, error: ctx.error }
  }
  checks.未读基线可读 = ctx.baseline >= 0

  // ============ 2. 学生离开后台（模拟离线：清登录态 + 跳登录页） ============
  // 关键细节：路由守卫规则 3 会把"带 token 访问 /login"弹回后台首页——不先清
  // localStorage 的话 goto /login 会留在 /manager/home，学生实际一直在线
  // （WS 会重连），离线场景就名存实亡了（日志"送达 N 条连接"会露馅）。
  // token 只是清浏览器侧存储，服务端不拉黑，仍然有效——后面步骤用它调接口。
  const studentToken = await page.evaluate(() => localStorage.getItem('token'))
  checks.离线前token仍有效 = !!studentToken
  await step('2-goto-login', async () => {
    await page.evaluate(() => {
      localStorage.removeItem('token')
      localStorage.removeItem('user')
    })
    await page.goto('http://localhost:5173/login')
    // 旧页面（连同 WS 连接）已被整页导航销毁；登录页没有 Layout，不建 WS
    await page.waitForTimeout(1000)
  })
  const wsAttrOnLoginPage = await page.evaluate(() => document.documentElement.getAttribute('data-ws'))
  checks.登录页无WS连接 = wsAttrOnLoginPage === null

  // ============ 3. 学生离线期间管理员审核通过（推送无在线连接，只落表） ============
  const approved = await step('3-approve', () => page.evaluate(async ({ adminToken, bookingId }) => {
    const res = await fetch(`/api/booking/${bookingId}/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + adminToken }
    }).then(async r => ({ status: r.status, body: await r.json().catch(() => null) }))
    return { status: res.status }
  }, { adminToken: ctx.adminToken, bookingId: ctx.bookingId }))
  checks.离线期间审核接口200 = approved.status === 200

  // ============ 4. API 断言：未读 +1、最新一条正确、管理员 403 ============
  const unreadAfter = await step('4-unread-check', () => page.evaluate(async ({ token, bookingId, baseline }) => {
    const res = await fetch('/api/notifications/unread', {
      headers: { Authorization: 'Bearer ' + token }
    }).then(async r => ({ status: r.status, body: await r.json().catch(() => null) }))
    const data = res.body?.data ?? {}
    const items = data.items ?? []
    return {
      count: data.count,
      latestTitle: items[0]?.title ?? null,
      latestBookingId: items[0]?.booking_id ?? null,
      latestType: items[0]?.type ?? null
    }
  }, { token: studentToken, bookingId: ctx.bookingId, baseline: ctx.baseline }))
  checks.离线审核已持久化未读加1 = unreadAfter.count === ctx.baseline + 1
  checks.最新未读标题为审核通过 = unreadAfter.latestTitle === '预约审核通过'
  checks.最新未读关联正确预约 = unreadAfter.latestBookingId === ctx.bookingId && unreadAfter.latestType === 'booking_review'
  checks.管理员访问通知接口403 = ctx.adminUnreadStatus === 403

  // ============ 5. 学生重新登录 → 徽标 = 基线+1 + 弹窗提醒（拉取通道补上） ============
  // 第 2 步已清过本地登录态，此刻就是"带着 DB 未读行重新登录"的真实场景：
  // 弹窗和徽标只能来自 fetchUnread 拉取（离线期间 WS 推送无在线连接可送）
  await step('5-relogin', () => login('stu1018', 'Vtest123456'))
  await page.waitForFunction(
    () => [...document.querySelectorAll('.el-notification')].some(n => n.innerText.includes('预约审核通过')),
    { timeout: 15000 }
  )
  checks.重登弹窗含审核通过文案 = true
  // ㉔ 起三个入口（系统首页/我的预约/我的报修）都挂 .menu-unread 胶囊
  const badge = await page.evaluate((expected) => {
    const contents = [...document.querySelectorAll('.menu-unread')]
      .filter(x => x.offsetParent !== null)
      .map(x => x.innerText.trim())
    return contents.length === 3 && contents.every(t => t === String(expected))
  }, ctx.baseline + 1)
  checks.重登徽标为基线加1 = badge

  // ============ 6. 点菜单进我的预约（SPA 路由，不整页刷新）→ 徽标清零 + DB 已读 ============
  await step('6-menu-mybooking', async () => {
    await page.locator('.el-menu-item', { hasText: '我的预约' }).click()
    await page.waitForTimeout(1200)
  })
  const badgeCleared = await page.evaluate(() => {
    const contents = [...document.querySelectorAll('.menu-unread')].filter(x => x.offsetParent !== null)
    return contents.length === 0
  })
  checks.进我的预约徽标清零 = badgeCleared
  const unreadFinal = await page.evaluate(async () => {
    const res = await fetch('/api/notifications/unread', {
      headers: { Authorization: 'Bearer ' + localStorage.getItem('token') }
    }).then(r => r.json().catch(() => null))
    return res?.data?.count ?? -1
  })
  checks.已读标记落库未读归零 = unreadFinal === 0

  return {
    allPass: Object.values(checks).every(Boolean),
    checks,
    baseline: ctx.baseline,
    bookingId: ctx.bookingId,
    afterApprove: unreadAfter.count,
    finalCount: unreadFinal
  }
}

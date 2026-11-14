/**
 * ⑲ WebSocket 审核通知浏览器验收：业务闭环全链路（2026-11-09）
 *
 * 场景（对照计划文档 ⑲ 节）：
 *   学生登录 → Layout 自动连 WS（data-ws=open 断言）→ 学生提交预约 →
 *   管理员审核通过 → 学生端当场弹 ElNotification + 徽标分流 +1（㉖：系统首页
 *   合计 + 我的预约 booking_review 各 +1，我的报修徽标不动）+
 *   "我的预约"列表不刷新自动变"已通过"（watch last 联动）→
 *   第二条预约被拒绝 → 弹"未通过"通知 + 预约徽标 +2 + 列表自动变"已拒绝" →
 *   ㉗·续 徽标持久：点菜单回首页徽标仍在（不再"进页即清"）→ 进我的预约出
 *   顶部横幅"你有 N 条新的预约审核结果"→ 点"知道了"才清预约类徽标
 *   （报修徽标不动）→ 坏 token 握手被 401 拒。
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
  // 留下的），徽标期望值一律相对基线算，脚本才能反复跑。
  // ㉖ 分流：按类型分别取基线（系统首页=合计，我的预约=booking_review，
  // 我的报修=repair_update）——审核通知只动前两个，报修徽标保持基线
  const baseline = await page.evaluate(async () => {
    const res = await fetch('/api/notifications/unread', {
      headers: { Authorization: 'Bearer ' + localStorage.getItem('token') }
    }).then(r => r.json().catch(() => null))
    return {
      total: res?.data?.count ?? 0,
      booking: res?.data?.booking_count ?? 0,
      repair: res?.data?.repair_count ?? 0
    }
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
  if (baseline.total > 0) {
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
  // ㉖ 徽标分流：审核通知只亮系统首页（合计）和我的预约（booking_review），
  // 我的报修徽标必须纹丝不动（regression：此前三菜单同用合计，全被点亮）
  const badge1 = await page.evaluate(({ total, booking, repair }) => {
    const item = [...document.querySelectorAll('.el-menu-item')].find(m => m.innerText.includes('我的报修'))
    const homeBadge = [...document.querySelectorAll('.el-menu-item')]
      .find(m => m.innerText.includes('系统首页'))?.querySelector('.menu-unread')
    const bookBadge = [...document.querySelectorAll('.el-menu-item')]
      .find(m => m.innerText.includes('我的预约'))?.querySelector('.menu-unread')
    const repairBadge = item?.querySelector('.menu-unread')
    const val = b => (b ? parseInt(b.innerText.trim(), 10) : 0)
    return {
      home: val(homeBadge), book: val(bookBadge), repair: val(repairBadge),
      ok: val(homeBadge) === total && val(bookBadge) === booking && val(repairBadge) === repair
    }
  }, { total: baseline.total + 1, booking: baseline.booking + 1, repair: baseline.repair })
  checks.徽标分流只亮预约加1 = badge1.ok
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
  const badge2 = await page.evaluate(({ total, booking, repair }) => {
    const badge = (label) => {
      const b = [...document.querySelectorAll('.el-menu-item')]
        .find(m => m.innerText.includes(label))?.querySelector('.menu-unread')
      return b ? parseInt(b.innerText.trim(), 10) : 0
    }
    return badge('系统首页') === total && badge('我的预约') === booking && badge('我的报修') === repair
  }, { total: baseline.total + 2, booking: baseline.booking + 2, repair: baseline.repair })
  checks.预约徽标累计加2报修不动 = badge2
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

  // ============ ㉗·续 徽标持久：回首页不清零 → 我的预约横幅"知道了"才清 ============
  // 必须走菜单点击而不是 page.goto：goto 是整页刷新，store 内存归零是
  // "假清零"，测不到真实的"徽标持久 + 横幅显式清除"逻辑。
  // 1) 点菜单回首页（SPA 路由切换）：徽标必须仍在——旧实现里这一跳会把
  //    徽标清掉（用户两轮反馈"徽标没修好"的根因），新语义徽标持久到显式确认
  await page.locator('.el-menu-item', { hasText: '系统首页' }).click()
  await page.waitForTimeout(800)
  const badgePersisted = await page.evaluate(() => {
    const contents = [...document.querySelectorAll('.menu-unread')].filter(x => x.offsetParent !== null)
    return contents.length > 0
  })
  checks.回首页徽标仍持久不自动清 = badgePersisted
  // 2) 点菜单进我的预约：顶部出未读横幅（文案带条数），徽标此时还在
  await page.locator('.el-menu-item', { hasText: '我的预约' }).click()
  await page.waitForTimeout(800)
  const bannerText = await page.evaluate(() => {
    const a = [...document.querySelectorAll('.unread-card')].find(x => x.innerText.includes('新的预约审核结果'))
    return a ? a.innerText.replace(/\n/g, ' ') : ''
  })
  checks.我的预约顶部横幅提示未读 = bannerText.includes('条新的预约审核结果')
  // 3) 点标题行右上角的"知道了"（按钮已从横幅移到标题行右上角）：只清预约类——
  //    我的预约徽标归零、系统首页只剩报修类、我的报修纹丝不动（㉖ 分流 + ㉗·续 显式确认的合体断言）
  await page
    .locator('button', { hasText: '知道了' })
    .click()
  await page.waitForTimeout(800)
  const afterAck = await page.evaluate(({ repair }) => {
    const badge = (label) => {
      const b = [...document.querySelectorAll('.el-menu-item')]
        .find(m => m.innerText.includes(label))?.querySelector('.menu-unread')
      return b ? parseInt(b.innerText.trim(), 10) : 0
    }
    return badge('我的预约') === 0 && badge('系统首页') === repair && badge('我的报修') === repair
  }, { repair: baseline.repair })
  checks.知道了清预约徽标报修不动 = afterAck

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

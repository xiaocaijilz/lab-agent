/**
 * ㉕ 设备报修模块浏览器验收：学生提交报修（含图片）→ 重复报修 400 带工单号
 * → 管理员受理勾停用 → 设备即不可预约（availability=equip_disabled + 学生端
 * 预约按钮禁用）→ 开始维修/追加进度/确认完成勾恢复 → 设备恢复可预约
 * → 学生端通知弹窗+菜单徽标（重登补拉未读，验收 notification 落库事实源）。
 *
 * 用法：node C:/Users/86187/.claude/skills/browser-automation/browser.mjs \
 *        http://localhost:5173/login --script ./qa-repair.mjs
 * 前置：Java 8000 + vite 5173；账号 stu1018 / admin_test_1020（Vtest123456）。
 * 可反复跑：每次运行产生一张"已完成"报修单（结束态不占用 uk_open_equip），
 * 目标设备自动选"第一台正常且库存>0"的（上一轮已完成单不影响）。
 *
 * 定位套路沿用 qa-dashboard.mjs（见 browser-qa-element-plus-patterns 记忆）：
 * el-select 用"点容器 + JS 合成点击可见 popper 选项"；每步操作前 Escape 清
 * 幽灵遮罩；状态 tag 用 .el-tag 精确文本等（toast 文本会和 tag 文案撞车，
 * 不能靠 body innerText includes）。
 *
 * 已知范围声明（和计划一致）：
 * - WS 在线秒达：qa-websocket.mjs 已验证 WS 通道本身，repair_update 复用
 *   同一 socket + handleWsMessage 分支；本脚本验收"重登补拉未读"路径
 *   （notification 表落库为事实源，fetchUnread 弹最新一条）。
 * - 后端预约拒绝的完整矩阵由 scripts/verify_availability.py 回归（
 *   equip_disabled 分支），本脚本用 availability 接口做实链路断言。
 */
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

export default async function run(page, ui) {
  const checks = {}

  // 1x1 纯色 PNG（FileService 扩展名白名单只收 jpg/jpeg/png/webp/gif）
  const pngPath = path.join(os.tmpdir(), 'qa-repair-1x1.png')
  fs.writeFileSync(
    pngPath,
    Buffer.from(
      'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=',
      'base64'
    )
  )

  const login = async (user, pass) => {
    const accountInput = page.locator('input[placeholder="请输入账号"]')
    if (await accountInput.count()) {
      await accountInput.fill(user)
      await page.locator('input[placeholder="请输入密码"]').fill(pass)
      await page.getByRole('button', { name: '登录' }).click()
      await page.waitForURL('**/manager/home', { timeout: 15000 })
    }
  }

  // 表格行精确定位：某列单元格文本 === text（避免 hasText 子串误中同名设备）
  const rowByExactCell = (text) =>
    page.locator('.el-table__row').filter({ has: page.locator('td').getByText(text, { exact: true }) })

  // 等头部状态 tag 精确变到某文案（不能用 body includes——toast 文案与 tag 撞车）
  const waitTag = (text) =>
    page.waitForFunction(
      (t) => [...document.querySelectorAll('.el-tag')].some(e => e.textContent.trim() === t),
      text,
      { timeout: 10000 }
    )

  // 弹窗里 el-select 选第一个可见选项（assignee 用；故障类型用专用函数按文本选）。
  // 选项列表是打开弹窗时才异步拉用户接口的——等可见选项出现再点（最多 5s）
  const pickFirstVisibleOption = async () => {
    await page.locator('.el-dialog:visible .el-select').first().click()
    await page.waitForFunction(
      () => [...document.querySelectorAll('.el-select-dropdown__item')].some((i) => i.offsetParent !== null),
      null,
      { timeout: 5000 }
    )
    await page.evaluate(() => {
      const items = [...document.querySelectorAll('.el-select-dropdown__item')].filter(
        (i) => i.offsetParent !== null
      )
      items[0].click()
    })
  }

  /** 按文本选可见 popper 里的 el-select 选项（popper 挂在 body 下，
   *  历史 popper 可能残留 display:none，必须过滤可见的） */
  const pickOptionByText = async (text) => {
    await page.evaluate((t) => {
      const items = [...document.querySelectorAll('.el-select-dropdown__item')].filter(
        (i) => i.offsetParent !== null && i.textContent.trim() === t
      )
      if (!items.length) throw new Error('找不到选项: ' + t)
      items[0].click()
    }, text)
  }

  /** 页面内 fetch availability（token 从 localStorage 读，只回派生结果） */
  const checkAvail = (slot) =>
    page.evaluate(async ({ labId, eqId, date, start, end }) => {
      const t = localStorage.getItem('token')
      const r = await fetch(
        `/api/booking/availability?lab_id=${labId}&equipment_id=${eqId}&date=${date}&start_time=${start}&end_time=${end}`,
        { headers: { Authorization: 'Bearer ' + t } }
      )
      return (await r.json()).data ?? null
    }, { labId: target.lab_id, eqId: target.equipment_id, date: tomorrow, start: slot[0], end: slot[1] })

  /** 页面内查目标设备当前 status（管理员/学生 token 都行，列表接口登录即可） */
  const equipStatus = () =>
    page.evaluate(async ({ labId, name }) => {
      const t = localStorage.getItem('token')
      const r = await fetch(`/api/equipment/list?page=1&page_size=100&lab_id=${labId}`, {
        headers: { Authorization: 'Bearer ' + t }
      })
      const it = ((await r.json()).data?.items || []).find((e) => e.name === name)
      return it ? it.status : null
    }, { labId: target.lab_id, name: target.name })

  // ==================== 学生第一段：提交报修（含图片）+ 重复被拒 + 我的报修 ====================
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1500)
  await login('stu1018', 'Vtest123456')

  // 目标设备：遍历实验室找第一台"正常且库存>0"的（fetch 选，不赌 DOM 顺序）
  const target = await page.evaluate(async () => {
    const t = localStorage.getItem('token')
    const H = { Authorization: 'Bearer ' + t }
    const labs = await (await fetch('/api/lab/student?page=1&page_size=50', { headers: H })).json()
    for (const lab of labs.data?.items || []) {
      const eq = await (
        await fetch(`/api/equipment/list?page=1&page_size=100&lab_id=${lab.id}`, { headers: H })
      ).json()
      const pick = (eq.data?.items || []).find((e) => e.status === 1 && e.quantity > 0)
      if (pick) return { lab_id: lab.id, equipment_id: pick.id, name: pick.name }
    }
    return null
  })
  if (!target) throw new Error('找不到正常且库存>0 的设备，报修链路无法开始')
  checks.选定目标设备 = true

  // 实验室开放时间 → 拼 availability 的时段清单（明日起逐小时，最多 10 个）
  const labInfo = await page.evaluate(async (labId) => {
    const t = localStorage.getItem('token')
    const r = await fetch(`/api/lab/student/${labId}`, {
      headers: { Authorization: 'Bearer ' + t }
    })
    return (await r.json()).data
  }, target.lab_id)
  const [oh, om] = labInfo.open_time.split(':').map(Number)
  const [ch, cm] = labInfo.close_time.split(':').map(Number)
  const fmtMin = (m) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`
  const slots = []
  for (let i = 0; i < 10; i++) {
    const s = oh * 60 + om + i * 60
    if (s + 60 > ch * 60 + cm) break
    slots.push([fmtMin(s), fmtMin(s + 60)])
  }
  if (!slots.length) throw new Error('实验室开放时间不足 1 小时，无法拼 availability 时段')
  const d = new Date(Date.now() + 86400000)
  const p2 = (n) => String(n).padStart(2, '0')
  const tomorrow = `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`

  // 进实验室设备页 → 目标行点报修
  await page.goto(`http://localhost:5173/manager/labeq?lab_id=${target.lab_id}`)
  await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
  const stuRow = rowByExactCell(target.name)
  checks.设备页显示目标设备 = (await stuRow.count()) === 1
  await page.keyboard.press('Escape')
  await stuRow.getByRole('button', { name: '报修' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })

  // 故障类型：点下拉容器后按文本合成点击
  await page.locator('.el-dialog:visible .el-select').first().click()
  await page.waitForTimeout(300)
  await pickOptionByText('功能异常')
  // 描述（5-1000 字）
  await page.locator('.el-dialog:visible textarea').first().fill(
    'QA 链路测试：设备在启动时报错，无法进入系统（自动化脚本生成，可随时归档）'
  )
  // 图片：选完即传（el-upload http-request → uploadFile），等缩略图出现
  await page.locator('.el-dialog:visible input[type=file]').first().setInputFiles(pngPath)
  await page.waitForSelector('.el-dialog:visible img', { timeout: 10000 })
  await page.locator('.el-dialog:visible').getByRole('button', { name: '提交报修' }).click()
  await page.waitForSelector('.el-message--success', { timeout: 10000 })
  checks.学生提交报修成功 = true
  await page.waitForSelector('.el-dialog:visible', { state: 'hidden', timeout: 10000 })
  checks.提交后弹窗自动关闭 = true

  // 重复报修：同设备再来一单 → 400 带现有工单号（一设备一未结束工单）
  await page.keyboard.press('Escape')
  await rowByExactCell(target.name).getByRole('button', { name: '报修' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  await page.locator('.el-dialog:visible .el-select').first().click()
  await page.waitForTimeout(300)
  await pickOptionByText('其他')
  await page.locator('.el-dialog:visible textarea').first().fill('QA 重复报修校验：同设备再次提交应被拒')
  await page.locator('.el-dialog:visible').getByRole('button', { name: '提交报修' }).click()
  await page.waitForSelector('.el-message--error', { timeout: 10000 })
  const dupText = await page.locator('.el-message--error').last().innerText()
  checks.重复报修被拒且带工单号 = /#\d+/.test(dupText)
  await page.locator('.el-dialog:visible').getByRole('button', { name: '取消' }).click()
  await page.keyboard.press('Escape')

  // 我的报修：列表第一行（最新）就是新单，待受理
  await page.goto('http://localhost:5173/manager/myrepair')
  await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
  const myRow = rowByExactCell(target.name).first()
  const myRowText = await myRow.innerText()
  checks.我的报修列表含新单 = /待受理/.test(myRowText)

  // 详情：时间线含提交报修 + 图片可见 + 状态待受理
  await myRow.getByRole('button', { name: '查看详情' }).click()
  await page.waitForURL('**/manager/myrepair/*', { timeout: 15000 })
  await page.waitForFunction(() => document.querySelectorAll('.el-timeline-item').length >= 1, { timeout: 10000 })
  const stuDetail = await page.evaluate(() => ({
    hasSubmit: [...document.querySelectorAll('.el-timeline-item')].some(i => i.innerText.includes('提交报修')),
    imgs: document.querySelectorAll('.el-image').length
  }))
  checks.学生详情时间线含提交报修 = stuDetail.hasSubmit
  checks.学生详情显示故障图片 = stuDetail.imgs >= 1
  await waitTag('待受理')
  checks.学生详情状态待受理 = true

  // 越权：学生调管理接口 403
  const stu403 = await page.evaluate(async () => {
    const t = localStorage.getItem('token')
    const H = { Authorization: 'Bearer ' + t }
    const r1 = await fetch('/api/repair/admin/list?page=1&page_size=5', { headers: H })
    const r2 = await fetch('/api/repair/admin/summary', { headers: H })
    return { list: r1.status, summary: r2.status }
  })
  checks.学生调管理接口403 = stu403.list === 403 && stu403.summary === 403

  // ==================== 管理员第一段：看板 KPI → 报修管理 → 受理（勾停用） ====================
  await page.evaluate(() => localStorage.clear())
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1500)
  await login('admin_test_1020', 'Vtest123456')
  await page.waitForFunction(() => document.querySelectorAll('.kpi-card').length >= 6, { timeout: 15000 })
  await page.waitForTimeout(400)

  const kpi = await page.evaluate(() =>
    [...document.querySelectorAll('.kpi-card')].map((c) => c.innerText.replace(/\n/g, ' | '))
  )
  const pendingKpi = +(kpi.find((t) => t.includes('待处理报修'))?.match(/\d+/)?.[0] || 0)
  checks.看板有待处理报修KPI且数值非零 = kpi.some((t) => t.includes('待处理报修')) && pendingKpi >= 1
  const adminMenu = await page.evaluate(() =>
    [...document.querySelectorAll('.el-menu-item')].map((i) => i.innerText.trim()).filter(Boolean)
  )
  checks.管理员菜单有设备报修管理 = adminMenu.includes('设备报修管理')

  // KPI 卡片点击 → 报修管理页带 ?status=0 自动筛选（待处理=待受理）
  await page.keyboard.press('Escape')
  await page.locator('.kpi-card').filter({ hasText: '待处理报修' }).click()
  await page.waitForURL('**/manager/repairadmin?status=0', { timeout: 15000 })
  await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
  const statusSelectText = await page.evaluate(() =>
    document.querySelector('.el-select')?.innerText?.trim() ?? ''
  )
  checks.KPI跳转报修管理并自动筛选待受理 = statusSelectText.includes('待受理')

  // 报修管理列表：目标设备行点"处理"进详情（记下报修单 id 供后段直达）
  const adminRow = rowByExactCell(target.name).first()
  checks.报修管理列表含新单 = (await adminRow.count()) === 1
  await adminRow.getByRole('button', { name: '处理' }).click()
  await page.waitForURL('**/manager/repairdetail/*', { timeout: 15000 })
  const repairId = page.url().match(/repairdetail\/(\d+)/)[1]
  await waitTag('待受理')
  checks.管理员详情状态待受理 = true

  // 受理：勾选"设备需停用"（默认勾选，fail-closed）→ 状态已受理 + 设备停用
  await page.getByRole('button', { name: '受理报修' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  await page.locator('.el-dialog:visible textarea').first().fill('已受理，联系厂商检修')
  await pickFirstVisibleOption() // 负责人：第一个可见选项即可（无角色校验）
  await page.locator('.el-dialog:visible').getByRole('button', { name: '确认受理' }).click()
  await page.waitForSelector('.el-message--success', { timeout: 10000 })
  await waitTag('已受理')
  checks.受理后状态已受理 = true
  const acceptBody = await page.locator('.el-descriptions').innerText()
  checks.受理说明与负责人已展示 = acceptBody.includes('已受理，联系厂商检修') && !acceptBody.includes('未分配')

  // 设备联动：停用（status=0）
  const stDisabled = await equipStatus()
  checks.受理后设备已停用 = stDisabled === 0
  // 停用期间 availability：逐时段找 equip_disabled（时段可能撞已有预约，逐个试）
  let disabledRule = null
  for (const slot of slots) {
    const a = await checkAvail(slot)
    if (a && a.rule === 'equip_disabled') { disabledRule = a; break }
  }
  checks.停用设备不可预约equip_disabled = !!disabledRule && (disabledRule.reason || '').includes('停用')

  // ==================== 学生第二段：设备停用可见（预约按钮禁用）+ 已受理通知 ====================
  await page.evaluate(() => localStorage.clear())
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1500)
  await login('stu1018', 'Vtest123456')
  // 重登补拉未读：最新一条 = 报修单已受理（fetchUnread 弹窗 6s，赶紧断言）
  await page.waitForSelector('.el-notification', { timeout: 8000 })
  const noti1 = await page.locator('.el-notification__title').first().innerText()
  checks.学生重登收到已受理通知弹窗 = noti1.includes('报修单已受理')
  // 菜单徽标：我的报修入口带未读数胶囊
  const badge1 = await page
    .locator('.el-menu-item')
    .filter({ hasText: '我的报修' })
    .locator('.menu-unread')
    .count()
  checks.我的报修菜单有未读徽标 = badge1 === 1

  // 实验室设备页：目标设备显示"停用"且预约按钮禁用（学生侧"预约被拒"的体验层）
  await page.goto(`http://localhost:5173/manager/labeq?lab_id=${target.lab_id}`)
  await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
  const stuRow2 = rowByExactCell(target.name)
  const stuRow2Text = await stuRow2.innerText()
  const bookBtnEnabled = await stuRow2.getByRole('button', { name: '预约' }).isEnabled()
  checks.学生端设备显示停用且预约按钮禁用 = /停用/.test(stuRow2Text) && !bookBtnEnabled

  // ==================== 管理员第二段：开始维修 → 追加进度 → 确认完成（勾恢复） ====================
  await page.evaluate(() => localStorage.clear())
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1500)
  await login('admin_test_1020', 'Vtest123456')
  await page.goto(`http://localhost:5173/manager/repairdetail/${repairId}`)
  await waitTag('已受理')

  // 开始维修（已受理 → 维修中）
  await page.getByRole('button', { name: '开始维修' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  await page.locator('.el-dialog:visible textarea').first().fill('已领取配件，开始拆机检修')
  await page.locator('.el-dialog:visible').getByRole('button', { name: '确认开始' }).click()
  await page.waitForSelector('.el-message--success', { timeout: 10000 })
  await waitTag('维修中')
  checks.开始维修后状态维修中 = true

  // 追加进度（时间线 +1，正文可断言）
  const tlBefore = await page.evaluate(() => document.querySelectorAll('.el-timeline-item').length)
  await page.getByRole('button', { name: '追加进度' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  await page.locator('.el-dialog:visible textarea').first().fill('已更换电源模块，正在老化测试')
  await page.locator('.el-dialog:visible').getByRole('button', { name: '确认追加' }).click()
  await page.waitForSelector('.el-message--success', { timeout: 10000 })
  await page.waitForFunction(
    (n) => document.querySelectorAll('.el-timeline-item').length === n,
    tlBefore + 1,
    { timeout: 10000 }
  )
  const tlAfterText = await page.evaluate(() =>
    [...document.querySelectorAll('.el-timeline-item')].map((i) => i.innerText).join('\n')
  )
  checks.追加进度进入时间线 = tlAfterText.includes('已更换电源模块，正在老化测试')

  // 确认完成（勾"恢复可预约"默认勾选）→ 状态已完成 + 设备恢复
  await page.getByRole('button', { name: '确认维修完成' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  await page.locator('.el-dialog:visible textarea').first().fill('QA 维修完成：已更换电源模块，设备恢复正常')
  await page.locator('.el-dialog:visible').getByRole('button', { name: '确认完成' }).click()
  await page.waitForSelector('.el-message--success', { timeout: 10000 })
  await waitTag('已完成')
  checks.完成后状态已完成 = true
  const doneBody = await page.locator('.el-descriptions').innerText()
  checks.维修结果已展示 = doneBody.includes('QA 维修完成：已更换电源模块')

  const stRestored = await equipStatus()
  checks.完成后设备恢复可预约 = stRestored === 1
  let availOk = null
  for (const slot of slots) {
    const a = await checkAvail(slot)
    if (a && a.available) { availOk = a; break }
  }
  checks.恢复后availability可用 = !!availOk

  // ==================== 学生第三段：已完成通知 + 列表/详情/设备页终态 ====================
  await page.evaluate(() => localStorage.clear())
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1500)
  await login('stu1018', 'Vtest123456')
  await page.waitForSelector('.el-notification', { timeout: 8000 })
  const noti2 = await page.locator('.el-notification__title').first().innerText()
  checks.学生重登收到已完成通知弹窗 = noti2.includes('报修单已完成')
  const badge2 = await page
    .locator('.el-menu-item')
    .filter({ hasText: '我的报修' })
    .locator('.menu-unread')
    .count()
  checks.我的报修菜单仍有未读徽标 = badge2 === 1

  // 我的报修：最新一单已完成
  await page.goto('http://localhost:5173/manager/myrepair')
  await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
  const myRowFinal = await rowByExactCell(target.name).first()
  const myRowFinalText = await myRowFinal.innerText()
  checks.我的报修列表状态已完成 = /已完成/.test(myRowFinalText)

  // 详情终态：时间线完整（提交/受理/开始/进度/完成五节点）+ 维修结果
  await myRowFinal.getByRole('button', { name: '查看详情' }).click()
  await page.waitForURL('**/manager/myrepair/*', { timeout: 15000 })
  await waitTag('已完成')
  const finalTl = await page.evaluate(() =>
    [...document.querySelectorAll('.el-timeline-item')].map((i) => i.innerText).join('\n')
  )
  checks.学生详情时间线五节点 = ['提交报修', '受理报修', '开始维修', '维修进度', '维修完成'].every((t) =>
    finalTl.includes(t)
  )
  checks.学生详情显示维修结果 = finalTl.includes('QA 维修完成：已更换电源模块')

  // 设备页终态：正常 + 预约按钮恢复可用（学生侧"预约成功"的入口恢复）
  await page.goto(`http://localhost:5173/manager/labeq?lab_id=${target.lab_id}`)
  await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
  const stuRow3 = rowByExactCell(target.name)
  const stuRow3Text = await stuRow3.innerText()
  const bookBtnEnabled2 = await stuRow3.getByRole('button', { name: '预约' }).isEnabled()
  checks.学生端设备恢复正常且预约按钮可用 = /正常/.test(stuRow3Text) && bookBtnEnabled2

  return {
    allPass: Object.values(checks).every(Boolean),
    checks,
    报修单号: repairId,
    目标设备: target.name
  }
}

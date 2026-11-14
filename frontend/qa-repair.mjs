/**
 * ㉕ 设备报修模块浏览器验收：学生提交报修（含图片）→ 重复报修 400 带工单号
 * → 管理员受理勾停用 → 设备即不可预约（availability=equip_disabled + 学生端
 * 预约按钮禁用）→ 开始维修/追加进度/确认完成勾恢复 → 设备恢复可预约
 * → 学生端通知弹窗+菜单徽标（重登补拉未读，验收 notification 落库事实源）。
 * ㉗·续 徽标持久：进我的报修页徽标仍在 → 顶部横幅"新的报修进展"→ 点"知道了"
 * 才清（预约侧的对称断言在 qa-notify-offline/qa-websocket）。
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
 *
 * ㉖ 边界加固段（追加在主线之后，三个洞的闭环）：
 * - 待受理不挡预约（报告≠下线）→ 不勾停用受理后工单状态本身触发 repair_open
 * ㉗ 部分停用段（场景四，目标设备库存≥2 时运行）：
 * - 受理弹窗"影响台数"默认 1、上限=库存；fault=1 < 库存时不触发 repair_open，
 *   availability 仍 ok 且 remaining_quantity=库存-1，学生按有效库存预约成功
 *   → 学生 POST 预约 400 带工单号 → 完成解除；
 * - 审批复查：待受理窗口提交预约 → 受理勾停用 → 审批 400 设备已停用 →
 *   完成恢复 → 审批重试成功 → 学生取消清理；
 * - 受理弹窗提示该设备未开始预约数。
 * ㉗·续 ② 部分停用两端一致性（同型号一台维修中，其余台数照常可约）：
 * - 未扣满库存时"设备需停用"开关置灰；扣满才整型号下线（accept 联动）
 * - 部分停用受理后设备 status 仍 1、列表接口 repair_fault_count=1、学生端
 *   显示"部分停用（1 台维修中）"徽标且预约按钮可用；
 * - 追加台数至满：repair_open 整挡、repair_fault_count=库存、status 仍 1；
 *   调回 1 后 repair_fault_count 回 1。
 * ㉗·续 ③ 追加报修单闭环（场景五，目标设备库存≥2 时运行）：
 * - 注册追加学生 qa_append_b → 撞 stu1018 的待受理主单 → 转追加（5）成功文案；
 * - 我的报修"待确认追加"+ 防 spam 重复提交被拒；管理员列表 pending_appends
 *   徽标 + 详情追加区（采纳/驳回）+ 受理弹窗待确认提醒；
 * - 采纳合并：确认框 1→2 → 追加单已并入 → 影响台数合并 → 列表徽标消失
 *   → 追加学生重登收到"追加报修已并入"通知 + 横幅未读；
 * - 二次撞单转追加 → 管理员驳回（prompt 输入原因）→ 追加单已驳回 → 主单完成收尾。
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

  /** 菜单未读徽标快照：{booking: '我的预约'徽标文本|null, repair: '我的报修'徽标文本|null}。
   *  徽标断言必须相对基线——stu1018 可能带历史未读行（其他 QA 脚本留下），
   *  绝对断言（===0）会误报（qa-websocket 同款教训） */
  const badgeState = () =>
    page.evaluate(() => {
      const items = [...document.querySelectorAll('.el-menu-item')]
      const g = (label) => {
        const el = items.find((i) => i.innerText.includes(label))
        const b = el ? el.querySelector('.menu-unread') : null
        return b ? b.innerText.trim() : null
      }
      return { booking: g('我的预约'), repair: g('我的报修') }
    })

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
  // 未读徽标基线：等 Layout fetchUnread 落定后采样（后续"只亮我的报修"相对此基线断言）
  await page.waitForTimeout(2000)
  const badgeBaseline = await badgeState()

  // 目标设备：遍历实验室找第一台"正常且库存>0"的（fetch 选，不赌 DOM 顺序）。
  // ㉗ 优先库存 ≥2 的（部分停用场景需要）；没有就退而求其次库存 1（跳过部分停用段）
  const target = await page.evaluate(async () => {
    const t = localStorage.getItem('token')
    const H = { Authorization: 'Bearer ' + t }
    const labs = await (await fetch('/api/lab/student?page=1&page_size=50', { headers: H })).json()
    for (const lab of labs.data?.items || []) {
      const eq = await (
        await fetch(`/api/equipment/list?page=1&page_size=100&lab_id=${lab.id}`, { headers: H })
      ).json()
      const items = eq.data?.items || []
      const pick = items.find((e) => e.status === 1 && e.quantity >= 2)
        || items.find((e) => e.status === 1 && e.quantity > 0)
      if (pick) return { lab_id: lab.id, equipment_id: pick.id, name: pick.name, quantity: pick.quantity }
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

  // 受理：勾选"设备需停用"（默认勾选，fail-closed）→ 状态已受理 + 设备停用。
  // ㉗·续 ②：影响台数扣满库存才会整型号下线——主场景验收整停联动，
  // 库存>1 时先把影响台数填满（库存 1 默认 1 即满）
  await page.getByRole('button', { name: '受理报修' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  if (target.quantity >= 2) {
    await page.locator('.el-dialog:visible .el-input-number input').first()
      .fill(String(target.quantity))
  }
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
  // 菜单徽标（相对基线断言）：已受理通知后"我的报修"徽标应比首次登录时增加
  const badgeAfter = await badgeState()
  checks.我的报修菜单有未读徽标 =
    badgeAfter.repair !== null && badgeAfter.repair !== badgeBaseline.repair
  // ㉖ 徽标分流回归：报修通知只亮我的报修，绝不点亮我的预约
  // （预约通知串亮我的报修 bug 的反向场景）
  checks.报修通知不点亮我的预约 = badgeAfter.booking === badgeBaseline.booking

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

  // ㉗·续 徽标持久：进我的报修页不再自动清徽标——顶部横幅提示报修未读，
  // 点"知道了"才清（学生全程没确认过，已受理/已完成两条通知都还在未读）
  const repairBannerText = await page.evaluate(() => {
    const a = [...document.querySelectorAll('.unread-card')].find((x) => x.innerText.includes('新的报修进展'))
    return a ? a.innerText.replace(/\n/g, ' ') : ''
  })
  checks.我的报修顶部横幅提示未读 = repairBannerText.includes('条新的报修进展')
  // 按钮在标题行右上角（不在横幅里），直接按按钮文案定位
  await page
    .locator('button', { hasText: '知道了' })
    .click()
  await page.waitForTimeout(800)
  const repairBadgeGone = await page.evaluate(() => {
    const el = [...document.querySelectorAll('.el-menu-item')].find((i) => i.innerText.includes('我的报修'))
    return el ? !el.querySelector('.menu-unread') : true
  })
  checks.知道了后我的报修徽标熄灭 = repairBadgeGone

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

  // ==================== ㉖ 边界加固：维修中不可约（repair_open 不变量）+ 审批复查 + 受理弹窗提示 ====================
  // 三个洞的闭环验证：① 不勾停用路径——受理动作本身（无论勾选与否）即触发
  // repair_open；② 提交-审核 TOCTOU 窗口——审批是最后闸口，复查设备实时状态；
  // ③ 受理弹窗提示该设备未开始的预约数（管理员受理前知道波及谁）。

  // ---- 场景一：待受理不挡 + 不勾停用受理 → 工单状态驱动 repair_open ----
  await page.keyboard.press('Escape')
  await rowByExactCell(target.name).getByRole('button', { name: '报修' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  await page.locator('.el-dialog:visible .el-select').first().click()
  await page.waitForTimeout(300)
  await pickOptionByText('功能异常')
  await page.locator('.el-dialog:visible textarea').first().fill(
    'QA 边界加固：待受理不挡预约、受理后 repair_open 拦截（自动化生成，可归档）'
  )
  await page.locator('.el-dialog:visible').getByRole('button', { name: '提交报修' }).click()
  await page.waitForSelector('.el-message--success', { timeout: 10000 })
  await page.waitForSelector('.el-dialog:visible', { state: 'hidden', timeout: 10000 })
  checks.边界第二单提交成功 = true

  // 待受理（status=0）不挡预约：报告≠下线，受理前 availability 仍 ok
  let availPreAccept = null
  for (const slot of slots) {
    const a = await checkAvail(slot)
    if (a && a.available) { availPreAccept = a; break }
  }
  checks.待受理不挡预约availability仍可用 = !!availPreAccept

  // 管理员受理第二单：不勾"设备需停用"
  await page.evaluate(() => localStorage.clear())
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1500)
  await login('admin_test_1020', 'Vtest123456')
  await page.goto('http://localhost:5173/manager/repairadmin?status=0')
  await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
  await rowByExactCell(target.name).first().getByRole('button', { name: '处理' }).click()
  await page.waitForURL('**/manager/repairdetail/*', { timeout: 15000 })
  const repairId2 = page.url().match(/repairdetail\/(\d+)/)[1]
  await waitTag('待受理')

  await page.getByRole('button', { name: '受理报修' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  // ㉗·续 ② 部分停用联动：影响台数默认 1（<库存）时"设备需停用"开关置灰——
  // 部分停用不整型号下线（学生/管理两端设备一致性的前端闸口）
  if (target.quantity >= 2) {
    const switchDisabled1 = await page.locator('.el-dialog:visible .el-switch').evaluate(
      (el) => el.classList.contains('is-disabled')
    )
    checks.未扣满库存时停用开关置灰 = switchDisabled1
  } else {
    checks.未扣满库存时停用开关置灰 = true // 库存 1：默认 1 即满，开关可点
  }
  // ㉗ 影响台数默认 1=部分停用（不触发 repair_open）；本场景验证的是
  // "扣满库存→整型号不可约"的不变量，库存>1 时把影响台数填满库存
  if (target.quantity >= 2) {
    await page.locator('.el-dialog:visible .el-input-number input').first()
      .fill(String(target.quantity))
    const faultVal = await page.locator('.el-dialog:visible .el-input-number input')
      .first().inputValue()
    checks.影响台数可填满库存 = Number(faultVal) === target.quantity
  } else {
    checks.影响台数可填满库存 = true // 库存 1：默认 1 即满
  }
  // 填满后开关才解除置灰，此时点它取消勾选：不动设备停用状态
  // （工单扣满库存本身就触发 repair_open，② 语义下停用与否只影响列表展示）
  await page.locator('.el-dialog:visible .el-switch').click()
  await page.locator('.el-dialog:visible textarea').first().fill('QA 边界加固：受理但不勾停用（工单状态本身就该挡预约）')
  await pickFirstVisibleOption()
  await page.locator('.el-dialog:visible').getByRole('button', { name: '确认受理' }).click()
  await page.waitForSelector('.el-message--success', { timeout: 10000 })
  await waitTag('已受理')
  checks.不勾停用受理成功 = true

  // 设备 status 仍是 1（没勾停用），但 availability 已被工单状态驱动为 repair_open
  const stAfterAcceptNoDisable = await equipStatus()
  checks.不勾停用受理后设备状态仍正常 = stAfterAcceptNoDisable === 1
  let repairOpenRule = null
  for (const slot of slots) {
    const a = await checkAvail(slot)
    if (a && a.rule === 'repair_open') { repairOpenRule = a; break }
  }
  checks.已受理工单即触发repair_open不变量 = !!repairOpenRule && (repairOpenRule.reason || '').includes('报修单')

  // 学生 POST 预约 → 400 带工单号（主洞封死：不依赖停用勾选的系统不变量）
  await page.evaluate(() => localStorage.clear())
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1500)
  await login('stu1018', 'Vtest123456')
  const bookRejected = await page.evaluate(async ({ labId, eqId, bookDate, slot }) => {
    const t = localStorage.getItem('token')
    const r = await fetch('/api/booking', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + t },
      body: JSON.stringify({ lab_id: labId, equipment_id: eqId, book_date: bookDate, start_time: slot[0], end_time: slot[1] })
    })
    return { status: r.status, message: (await r.json()).message || '' }
  }, { labId: target.lab_id, eqId: target.equipment_id, bookDate: tomorrow, slot: slots[0] })
  checks.学生提交预约被repair_open拦400 = bookRejected.status === 400 && /报修单 #\d+/.test(bookRejected.message)

  // 完成第二单（勾恢复默认勾选；本单未停用过设备，后端会走 hint 分支提示）
  await page.evaluate(() => localStorage.clear())
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1500)
  await login('admin_test_1020', 'Vtest123456')
  await page.goto(`http://localhost:5173/manager/repairdetail/${repairId2}`)
  await waitTag('已受理')
  await page.getByRole('button', { name: '开始维修' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  await page.locator('.el-dialog:visible textarea').first().fill('QA 边界加固：第二单开始维修')
  await page.locator('.el-dialog:visible').getByRole('button', { name: '确认开始' }).click()
  await page.waitForSelector('.el-message--success', { timeout: 10000 })
  await waitTag('维修中')
  await page.getByRole('button', { name: '确认维修完成' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  await page.locator('.el-dialog:visible textarea').first().fill('QA 边界加固：第二单完成')
  await page.locator('.el-dialog:visible').getByRole('button', { name: '确认完成' }).click()
  await page.waitForSelector('.el-message--success', { timeout: 10000 })
  await waitTag('已完成')
  checks.边界第二单完成 = true
  let availAfterComplete2 = null
  for (const slot of slots) {
    const a = await checkAvail(slot)
    if (a && a.available) { availAfterComplete2 = a; break }
  }
  checks.完成后repair_open解除恢复可约 = !!availAfterComplete2

  // ---- 场景二：审批复查（提交-审核 TOCTOU 窗口）+ 受理弹窗预约数提示 ----
  // 学生第三单 + 待受理窗口内提交预约（设备仍可用，预约成功）
  await page.evaluate(() => localStorage.clear())
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1500)
  await login('stu1018', 'Vtest123456')
  await page.goto(`http://localhost:5173/manager/labeq?lab_id=${target.lab_id}`)
  await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
  await rowByExactCell(target.name).getByRole('button', { name: '报修' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  await page.locator('.el-dialog:visible .el-select').first().click()
  await page.waitForTimeout(300)
  await pickOptionByText('功能异常')
  await page.locator('.el-dialog:visible textarea').first().fill(
    'QA 边界加固：审批复查——待受理窗口提交预约后受理停用，审批应被挡（自动化生成，可归档）'
  )
  await page.locator('.el-dialog:visible').getByRole('button', { name: '提交报修' }).click()
  await page.waitForSelector('.el-message--success', { timeout: 10000 })
  await page.waitForSelector('.el-dialog:visible', { state: 'hidden', timeout: 10000 })
  checks.边界第三单提交成功 = true

  // 找可用时段并提交预约（待受理工单不挡，冲突矩阵放行）
  const freeSlot = await page.evaluate(async ({ labId, eqId, date, slots }) => {
    const t = localStorage.getItem('token')
    const H = { Authorization: 'Bearer ' + t }
    for (const [s, e] of slots) {
      const r = await fetch(
        `/api/booking/availability?lab_id=${labId}&equipment_id=${eqId}&date=${date}&start_time=${s}&end_time=${e}`,
        { headers: H }
      )
      if ((await r.json()).data?.available) return [s, e]
    }
    return null
  }, { labId: target.lab_id, eqId: target.equipment_id, date: tomorrow, slots })
  if (!freeSlot) throw new Error('找不到可用时段提交预约，审批复查无法开始')
  const created = await page.evaluate(async ({ labId, eqId, bookDate, slot }) => {
    const t = localStorage.getItem('token')
    const r = await fetch('/api/booking', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + t },
      body: JSON.stringify({ lab_id: labId, equipment_id: eqId, book_date: bookDate, start_time: slot[0], end_time: slot[1] })
    })
    const j = await r.json()
    return { status: r.status, id: j.data?.id }
  }, { labId: target.lab_id, eqId: target.equipment_id, bookDate: tomorrow, slot: freeSlot })
  checks.待受理窗口提交预约成功 = created.status === 200 && !!created.id
  const bookingId = created.id

  // 管理员受理第三单（勾停用默认勾选）；受理弹窗应提示未开始预约数
  await page.evaluate(() => localStorage.clear())
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1500)
  await login('admin_test_1020', 'Vtest123456')
  await page.goto('http://localhost:5173/manager/repairadmin?status=0')
  await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
  await rowByExactCell(target.name).first().getByRole('button', { name: '处理' }).click()
  await page.waitForURL('**/manager/repairdetail/*', { timeout: 15000 })
  await waitTag('待受理')

  await page.getByRole('button', { name: '受理报修' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  const acceptDialogText = await page.locator('.el-dialog:visible').innerText()
  checks.受理弹窗提示未开始预约数 = /该设备当前有 \d+ 条未开始的预约/.test(acceptDialogText)
  // ㉗·续 ②：影响台数填满库存设备才会被停用——部分停用受理不整型号下线
  // （设备 status 不动），审批复查需要"停用"这一事实才能复现 TOCTOU 拦截
  if (target.quantity >= 2) {
    await page.locator('.el-dialog:visible .el-input-number input').first()
      .fill(String(target.quantity))
  }
  await page.locator('.el-dialog:visible textarea').first().fill('QA 边界加固：受理并停用（审批复查用）')
  await pickFirstVisibleOption()
  await page.locator('.el-dialog:visible').getByRole('button', { name: '确认受理' }).click()
  await page.waitForSelector('.el-message--success', { timeout: 10000 })
  await waitTag('已受理')
  const stAfterAcceptDisable = await equipStatus()
  checks.第三单受理后设备已停用 = stAfterAcceptDisable === 0

  // 审批该预约 → 400 设备已停用（TOCTOU 窗口的最后闸口）
  const approveRejected = await page.evaluate(async (id) => {
    const t = localStorage.getItem('token')
    const r = await fetch(`/api/booking/${id}/approve`, {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + t }
    })
    return { status: r.status, message: (await r.json()).message || '' }
  }, bookingId)
  checks.审批复查被挡设备已停用 = approveRejected.status === 400 &&
    approveRejected.message.includes('设备已停用，无法通过该预约')

  // 完成第三单（勾恢复默认勾选）→ 设备恢复（当前已在第三单详情页，先走开始维修）
  await page.getByRole('button', { name: '开始维修' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  await page.locator('.el-dialog:visible textarea').first().fill('QA 边界加固：第三单开始维修')
  await page.locator('.el-dialog:visible').getByRole('button', { name: '确认开始' }).click()
  await page.waitForSelector('.el-message--success', { timeout: 10000 })
  await waitTag('维修中')
  await page.getByRole('button', { name: '确认维修完成' }).click()
  await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
  await page.locator('.el-dialog:visible textarea').first().fill('QA 边界加固：第三单完成')
  await page.locator('.el-dialog:visible').getByRole('button', { name: '确认完成' }).click()
  await page.waitForSelector('.el-message--success', { timeout: 10000 })
  await waitTag('已完成')
  const stAfterComplete3 = await equipStatus()
  checks.第三单完成后设备恢复 = stAfterComplete3 === 1

  // 审批重试 → 成功（恢复后无活动工单、设备正常）
  const approveRetry = await page.evaluate(async (id) => {
    const t = localStorage.getItem('token')
    const r = await fetch(`/api/booking/${id}/approve`, {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + t }
    })
    return r.status
  }, bookingId)
  checks.恢复后审批重试成功 = approveRetry === 200

  // 学生取消该预约，清理现场（本次运行不留待审核单）
  await page.evaluate(() => localStorage.clear())
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1500)
  await login('stu1018', 'Vtest123456')
  const cancelOk = await page.evaluate(async (id) => {
    const t = localStorage.getItem('token')
    const r = await fetch(`/api/booking/${id}/cancel`, {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + t }
    })
    return r.status
  }, bookingId)
  checks.学生取消预约清理 = cancelOk === 200

  // ---- 场景四：㉗ 部分停用——同型号多台只坏 1 台，剩余台数仍可约 ----
  if (target.quantity < 2) {
    console.log('[skip] 目标设备库存 <2，跳过部分停用场景')
    checks['部分停用场景（库存<2自动跳过）'] = true
  } else {
    // 学生第四单：提交（待受理不挡预约，先不约）
    await page.evaluate(() => localStorage.clear())
    await page.goto('http://localhost:5173/login')
    await page.waitForTimeout(1500)
    await login('stu1018', 'Vtest123456')
    await page.goto(`http://localhost:5173/manager/labeq?lab_id=${target.lab_id}`)
    await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
    await rowByExactCell(target.name).getByRole('button', { name: '报修' }).click()
    await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
    await page.locator('.el-dialog:visible .el-select').first().click()
    await page.waitForTimeout(300)
    await pickOptionByText('功能异常')
    await page.locator('.el-dialog:visible textarea').first().fill(
      'QA 部分停用：同型号多台只坏 1 台，受理后剩余台数应可约（自动化生成，可归档）'
    )
    await page.locator('.el-dialog:visible').getByRole('button', { name: '提交报修' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    await page.waitForSelector('.el-dialog:visible', { state: 'hidden', timeout: 10000 })
    checks.部分停用第四单提交成功 = true

    // 管理员受理：不勾停用（设备状态不动）+ 影响台数默认 1 → 部分停用
    await page.evaluate(() => localStorage.clear())
    await page.goto('http://localhost:5173/login')
    await page.waitForTimeout(1500)
    await login('admin_test_1020', 'Vtest123456')
    await page.goto('http://localhost:5173/manager/repairadmin?status=0')
    await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
    await rowByExactCell(target.name).first().getByRole('button', { name: '处理' }).click()
    await page.waitForURL('**/manager/repairdetail/*', { timeout: 15000 })
    const repairId4 = page.url().match(/repairdetail\/(\d+)/)[1]
    await waitTag('待受理')
    await page.getByRole('button', { name: '受理报修' }).click()
    await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
    // 影响台数默认 1：断言输入框默认值 + 上限=库存
    const faultInput = await page.locator('.el-dialog:visible .el-input-number input').first().inputValue()
    checks.受理弹窗影响台数默认1 = Number(faultInput) === 1
    // ㉗·续 ②：影响台数 1 < 库存 → "设备需停用"开关置灰（后端同样忽略它），
    // 设备 status 不动，学生/管理两端列表派生"部分停用"徽标
    const switchDisabled4 = await page.locator('.el-dialog:visible .el-switch').evaluate(
      (el) => el.classList.contains('is-disabled')
    )
    checks.部分停用停用开关置灰 = switchDisabled4
    await page.locator('.el-dialog:visible textarea').first().fill('QA 部分停用：影响台数 1，剩余台数照常可约')
    await pickFirstVisibleOption()
    await page.locator('.el-dialog:visible').getByRole('button', { name: '确认受理' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    await waitTag('已受理')
    const stAfterPartialAccept = await equipStatus()
    checks.部分停用受理成功且设备未被停用 = stAfterPartialAccept === 1
    // ㉗·续 ② API 层：设备列表返回 repair_fault_count=1——学生/管理两端
    // "部分停用（X 台维修中）"徽标的事实源（前端从缓存读后富化，见
    // EquipmentService.enrichRepairFault）
    const rfPartial = await page.evaluate(async ({ labId, name }) => {
      const t = localStorage.getItem('token')
      const r = await fetch(`/api/equipment/list?page=1&page_size=100&lab_id=${labId}`, {
        headers: { Authorization: 'Bearer ' + t }
      })
      const it = ((await r.json()).data?.items || []).find((e) => e.name === name)
      return it ? it.repair_fault_count : null
    }, { labId: target.lab_id, name: target.name })
    checks.列表接口返回维修中台数1 = rfPartial === 1

    // fault=1 未扣满库存：不触发 repair_open，可用性 ok 且 remaining=库存-1
    let partialAvail = null
    let partialSlot = null
    for (const slot of slots) {
      const a = await checkAvail(slot)
      if (a && a.available) { partialAvail = a; partialSlot = slot; break }
    }
    checks.部分停用仍可约且余量扣减 = !!partialAvail &&
      partialAvail.remaining_quantity === target.quantity - 1

    // 学生 POST 预约 → 200（部分停用下按有效库存 quantity-fault_count 放行）
    await page.evaluate(() => localStorage.clear())
    await page.goto('http://localhost:5173/login')
    await page.waitForTimeout(1500)
    await login('stu1018', 'Vtest123456')
    // ㉗·续 ② 学生设备页：显示"部分停用（1 台维修中）"徽标且预约按钮可用
    // （此前同型号一台维修中整型号被停用、其余台数也不能约——本次修复的两端一致性）
    await page.goto(`http://localhost:5173/manager/labeq?lab_id=${target.lab_id}`)
    await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
    const partialRow = rowByExactCell(target.name)
    const partialRowText = await partialRow.innerText()
    const partialBtnEnabled = await partialRow.getByRole('button', { name: '预约' }).isEnabled()
    checks.学生端设备显示部分停用徽标 = /部分停用（1 台维修中）/.test(partialRowText)
    checks.部分停用预约按钮仍可用 = partialBtnEnabled
    const partialBook = await page.evaluate(async ({ labId, eqId, bookDate, slot }) => {
      const t = localStorage.getItem('token')
      const r = await fetch('/api/booking', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + t },
        body: JSON.stringify({ lab_id: labId, equipment_id: eqId, book_date: bookDate, start_time: slot[0], end_time: slot[1] })
      })
      const j = await r.json()
      return { status: r.status, id: j.data?.id }
    }, { labId: target.lab_id, eqId: target.equipment_id, bookDate: tomorrow, slot: partialSlot })
    checks.部分停用学生预约成功200 = partialBook.status === 200 && !!partialBook.id

    // ㉗ 先后发现新故障：管理员追加影响台数 1→库存 → 整型号不可约（repair_open），
    // 再调回 1 → 恢复部分停用（剩余台数可约）——堵 under-count 洞的闭环
    await page.evaluate(() => localStorage.clear())
    await page.goto('http://localhost:5173/login')
    await page.waitForTimeout(1500)
    await login('admin_test_1020', 'Vtest123456')
    await page.goto(`http://localhost:5173/manager/repairdetail/${repairId4}`)
    await waitTag('已受理')
    await page.getByRole('button', { name: '调整影响台数' }).click()
    await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
    await page.locator('.el-dialog:visible .el-input-number input').first()
      .fill(String(target.quantity))
    await page.locator('.el-dialog:visible').getByRole('button', { name: '确认调整' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    const adjustText = await page.locator('.el-descriptions').innerText()
    checks.追加台数后详情显示新台数 =
      new RegExp(`影响台数[\\s\\S]*?${target.quantity}\\s*台`).test(adjustText)
    await page.waitForFunction(
      () => [...document.querySelectorAll('.el-timeline-item')].some((i) => i.innerText.includes('调整影响台数')),
      null,
      { timeout: 10000 }
    )
    checks.调整台数记入时间线 = true
    let fullBlock = null
    for (const slot of slots) {
      const a = await checkAvail(slot)
      if (a && a.rule === 'repair_open') { fullBlock = a; break }
    }
    checks.追加台数至满整型号不可约 = !!fullBlock
    // ㉗·续 ②：追加至满后列表接口的维修中台数=库存（两端列表徽标跟着变），
    // 设备 status 仍是 1——整型号不可约由 repair_open 驱动，不靠停用
    const rfFull = await page.evaluate(async ({ labId, name }) => {
      const t = localStorage.getItem('token')
      const r = await fetch(`/api/equipment/list?page=1&page_size=100&lab_id=${labId}`, {
        headers: { Authorization: 'Bearer ' + t }
      })
      const it = ((await r.json()).data?.items || []).find((e) => e.name === name)
      return it ? it.repair_fault_count : null
    }, { labId: target.lab_id, name: target.name })
    checks.追加至满维修中台数等于库存 = rfFull === target.quantity
    const stAtFull = await equipStatus()
    checks.追加至满设备状态仍正常 = stAtFull === 1

    // 调回 1 → 恢复部分停用（剩余台数可约）。
    // 先等第一次调整的 success 消息消散，否则第二次点击后 waitForSelector
    // 会命中旧消息，此时请求可能尚未提交，后续可用性断言看到旧值误报
    await page.waitForFunction(() => document.querySelectorAll('.el-message').length === 0, null, { timeout: 10000 })
    await page.getByRole('button', { name: '调整影响台数' }).click()
    await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
    await page.locator('.el-dialog:visible .el-input-number input').first().fill('1')
    await page.locator('.el-dialog:visible').getByRole('button', { name: '确认调整' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    let backAvail = null
    let backBookedAvail = null
    for (const slot of slots) {
      const a = await checkAvail(slot)
      if (!a) continue
      if (slot[0] === partialSlot[0] && slot[1] === partialSlot[1]) {
        backBookedAvail = a // 学生预约占着的槽：remaining = 库存 - 1(故障) - 1(预约)
      } else if (a.available && !backAvail) {
        backAvail = a // 未约槽：remaining = 库存 - 1(故障)
      }
    }
    checks.调回台数恢复可约 =
      !!backAvail && backAvail.remaining_quantity === target.quantity - 1
    checks.调回后预约槽余量按台粒度对账 =
      !!backBookedAvail && backBookedAvail.remaining_quantity === target.quantity - 2
    // ㉗·续 ②：调回 1 后维修中台数回 1（两端列表徽标恢复"1 台维修中"）
    const rfBack = await page.evaluate(async ({ labId, name }) => {
      const t = localStorage.getItem('token')
      const r = await fetch(`/api/equipment/list?page=1&page_size=100&lab_id=${labId}`, {
        headers: { Authorization: 'Bearer ' + t }
      })
      const it = ((await r.json()).data?.items || []).find((e) => e.name === name)
      return it ? it.repair_fault_count : null
    }, { labId: target.lab_id, name: target.name })
    checks.调回后维修中台数回1 = rfBack === 1

    // 清理：完成第四单（勾恢复默认勾选；本单未停用设备，后端 hint 提示）
    await page.evaluate(() => localStorage.clear())
    await page.goto('http://localhost:5173/login')
    await page.waitForTimeout(1500)
    await login('admin_test_1020', 'Vtest123456')
    await page.goto(`http://localhost:5173/manager/repairdetail/${repairId4}`)
    await waitTag('已受理')
    await page.getByRole('button', { name: '开始维修' }).click()
    await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
    await page.locator('.el-dialog:visible textarea').first().fill('QA 部分停用：第四单开始维修')
    await page.locator('.el-dialog:visible').getByRole('button', { name: '确认开始' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    await waitTag('维修中')
    await page.getByRole('button', { name: '确认维修完成' }).click()
    await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
    await page.locator('.el-dialog:visible textarea').first().fill('QA 部分停用：第四单完成')
    await page.locator('.el-dialog:visible').getByRole('button', { name: '确认完成' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    await waitTag('已完成')
    checks.部分停用第四单完成 = true

    // 学生取消场景四的预约，清理现场
    await page.evaluate(() => localStorage.clear())
    await page.goto('http://localhost:5173/login')
    await page.waitForTimeout(1500)
    await login('stu1018', 'Vtest123456')
    const cancelPartial = await page.evaluate(async (id) => {
      const t = localStorage.getItem('token')
      const r = await fetch(`/api/booking/${id}/cancel`, {
        method: 'POST',
        headers: { Authorization: 'Bearer ' + t }
      })
      return r.status
    }, partialBook.id)
    checks.部分停用预约取消清理 = cancelPartial === 200
  }

  // ---- 场景五：㉗·续 追加报修单闭环（同型号 A 坏后 B 再坏，B 的报修不再被吞） ----
  if (target.quantity >= 2) {
    // 注册追加学生 qa_append_b（register 在拦截器排除清单，无需登录；重复跑
    // 已注册时 400 忽略——账号复用，历史追加单都已是结束态不占唯一索引）
    const regStatus = await page.evaluate(async () => {
      try {
        const r = await fetch('/api/auth/register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ account: 'qa_append_b', password: 'Vtest123456', name: '追加学生B' })
        })
        return r.status
      } catch {
        return -1
      }
    })
    checks.追加学生账号注册或复用 = [200, 400].includes(regStatus)

    // stu1018 提交第五单（主单，待受理）——B 的撞单对象
    await page.goto(`http://localhost:5173/manager/labeq?lab_id=${target.lab_id}`)
    await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
    await page.keyboard.press('Escape')
    await rowByExactCell(target.name).getByRole('button', { name: '报修' }).click()
    await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
    await page.locator('.el-dialog:visible .el-select').first().click()
    await page.waitForTimeout(300)
    await pickOptionByText('无法启动')
    await page.locator('.el-dialog:visible textarea').first().fill(
      'QA 追加场景：第五单（主单），待管理员受理（自动化脚本生成，可随时归档）'
    )
    await page.locator('.el-dialog:visible').getByRole('button', { name: '提交报修' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    checks.场景五主单提交成功 = true

    // qa_append_b 撞单：别人的未结束工单 → 转追加单（成功文案明示）
    await page.evaluate(() => localStorage.clear())
    await page.goto('http://localhost:5173/login')
    await page.waitForTimeout(1500)
    await login('qa_append_b', 'Vtest123456')
    await page.goto(`http://localhost:5173/manager/labeq?lab_id=${target.lab_id}`)
    await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
    await page.keyboard.press('Escape')
    await rowByExactCell(target.name).getByRole('button', { name: '报修' }).click()
    await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
    await page.locator('.el-dialog:visible .el-select').first().click()
    await page.waitForTimeout(300)
    await pickOptionByText('硬件损坏')
    await page.locator('.el-dialog:visible textarea').first().fill(
      'QA 追加场景：同学B发现同型号另一台也坏了（自动化脚本生成，可随时归档）'
    )
    await page.locator('.el-dialog:visible').getByRole('button', { name: '提交报修' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    const appendMsg = await page.locator('.el-message--success').last().innerText()
    checks.撞单转追加成功文案 = appendMsg.includes('转为追加单')

    // 我的报修：追加单状态"待确认追加"
    await page.goto('http://localhost:5173/manager/myrepair')
    await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
    const apRow = rowByExactCell(target.name).first()
    checks.追加单列表显示待确认追加 = (await apRow.innerText()).includes('待确认追加')

    // 防 spam：同一学生再撞同原单 → 400 已提交过追加报修
    await page.goto(`http://localhost:5173/manager/labeq?lab_id=${target.lab_id}`)
    await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
    await page.keyboard.press('Escape')
    await rowByExactCell(target.name).getByRole('button', { name: '报修' }).click()
    await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
    await page.locator('.el-dialog:visible .el-select').first().click()
    await page.waitForTimeout(300)
    await pickOptionByText('其他')
    await page.locator('.el-dialog:visible textarea').first().fill('QA 追加场景：重复提交应被防 spam 拦截')
    await page.locator('.el-dialog:visible').getByRole('button', { name: '提交报修' }).click()
    await page.waitForSelector('.el-message--error', { timeout: 10000 })
    checks.防spam追加重复提交被拒 = (await page.locator('.el-message--error').last().innerText())
      .includes('已提交过追加报修')
    await page.locator('.el-dialog:visible').getByRole('button', { name: '取消' }).click()
    await page.keyboard.press('Escape')

    // 管理员：列表"追加"徽标 → 详情追加区 → 受理弹窗待确认提示 → 受理 → 采纳合并
    await page.evaluate(() => localStorage.clear())
    await page.goto('http://localhost:5173/login')
    await page.waitForTimeout(1500)
    await login('admin_test_1020', 'Vtest123456')
    await page.goto('http://localhost:5173/manager/repairadmin')
    await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
    const row5 = rowByExactCell(target.name).first()
    checks.管理员列表追加徽标 = (await row5.innerText()).includes('追加')
    await row5.getByRole('button', { name: '处理' }).click()
    await page.waitForURL('**/manager/repairdetail/*', { timeout: 15000 })
    const repairId5 = page.url().match(/repairdetail\/(\d+)/)[1]
    await waitTag('待受理')
    // 追加区：标题"追加报修（1）"+ 追加学生 + 待确认 tag + 采纳/驳回按钮
    // （标题 div 源码里有缩进空白，regex 要 trim 叶子节点文本；按钮名用 exact——
    //  getByRole 的 name 默认子串匹配，会误中"确认采纳/确认驳回"）
    checks.详情显示追加报修区 = await page.evaluate(() =>
      [...document.querySelectorAll('div')].some(
        (d) => /^追加报修（\d+）$/.test(d.textContent.trim()) && d.querySelectorAll('*').length === 0
      )
    )
    await waitTag('待确认追加')
    checks.追加区显示追加学生 = (await page.getByText('追加学生B').count()) >= 1
    checks.追加区有采纳驳回按钮 =
      (await page.getByRole('button', { name: '采纳', exact: true }).count()) >= 1 &&
      (await page.getByRole('button', { name: '驳回', exact: true }).count()) >= 1

    // 受理主单（影响台数 1 部分停用）：受理弹窗应有"待确认追加"提醒
    await page.getByRole('button', { name: '受理报修' }).click()
    await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
    const acceptDlgText = await page.locator('.el-dialog:visible').innerText()
    checks.受理弹窗提示待确认追加 = acceptDlgText.includes('待确认追加报修')
    await page.locator('.el-dialog:visible textarea').first().fill('QA 追加场景：受理主单')
    await page.locator('.el-dialog:visible').getByRole('button', { name: '确认受理' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    await waitTag('已受理')
    checks.场景五主单受理成功 = true

    // 采纳追加：确认框说明合并台数（1 → 2）→ 追加单已并入 → 影响台数合并
    await page.getByRole('button', { name: '采纳', exact: true }).click()
    await page.waitForSelector('.el-message-box', { timeout: 10000 })
    const confirmText = await page.locator('.el-message-box').innerText()
    checks.采纳确认框说明合并台数 = confirmText.includes('合并进本单') && confirmText.includes('1 → 2')
    await page.locator('.el-message-box').getByRole('button', { name: '确认采纳' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    await waitTag('已并入')
    checks.采纳后追加单已并入 = true
    const desc5 = await page.locator('.el-descriptions').innerText()
    checks.采纳后影响台数合并为2 = /影响台数\s*2 台/.test(desc5)
    checks.采纳后追加待确认按钮消失 = (await page.getByRole('button', { name: '采纳', exact: true }).count()) === 0

    // 回列表：pending_appends 徽标随采纳消失（后端子查询事实源）
    await page.goto('http://localhost:5173/manager/repairadmin')
    await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
    const row5b = rowByExactCell(target.name).first()
    checks.合并后列表追加徽标消失 = !(await row5b.innerText()).includes('追加')

    // 追加学生：重登补拉未读——弹窗"追加报修已并入" + 我的报修横幅
    await page.evaluate(() => localStorage.clear())
    await page.goto('http://localhost:5173/login')
    await page.waitForTimeout(1500)
    await login('qa_append_b', 'Vtest123456')
    await page.waitForSelector('.el-notification', { timeout: 8000 })
    checks.追加学生收到已并入通知 = (await page.locator('.el-notification__title').first().innerText())
      .includes('追加报修已并入')
    await page.goto('http://localhost:5173/manager/myrepair')
    await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
    const apBanner = await page.evaluate(() => {
      const a = [...document.querySelectorAll('.unread-card')].find((x) => x.innerText.includes('新的报修进展'))
      return a ? a.innerText.replace(/\n/g, ' ') : ''
    })
    checks.追加学生横幅提示未读 = apBanner.includes('条新的报修进展')

    // 二次撞单（原单已受理）：再转追加 → 管理员驳回（prompt 输入原因）→ 追加单已驳回
    await page.goto(`http://localhost:5173/manager/labeq?lab_id=${target.lab_id}`)
    await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
    await page.keyboard.press('Escape')
    await rowByExactCell(target.name).getByRole('button', { name: '报修' }).click()
    await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
    await page.locator('.el-dialog:visible .el-select').first().click()
    await page.waitForTimeout(300)
    await pickOptionByText('配件缺失')
    await page.locator('.el-dialog:visible textarea').first().fill(
      'QA 追加场景：又发现一台缺配件（自动化脚本生成，可随时归档）'
    )
    await page.locator('.el-dialog:visible').getByRole('button', { name: '提交报修' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    checks.二次撞单转追加 = (await page.locator('.el-message--success').last().innerText())
      .includes('转为追加单')

    await page.evaluate(() => localStorage.clear())
    await page.goto('http://localhost:5173/login')
    await page.waitForTimeout(1500)
    await login('admin_test_1020', 'Vtest123456')
    await page.goto(`http://localhost:5173/manager/repairdetail/${repairId5}`)
    await waitTag('待确认追加')
    checks.二次追加单待确认 = (await page.getByRole('button', { name: '驳回', exact: true }).count()) >= 1
    await page.getByRole('button', { name: '驳回', exact: true }).first().click()
    await page.waitForSelector('.el-message-box__input input', { timeout: 10000 })
    await page.locator('.el-message-box__input input').fill('QA 追加场景：信息重复，驳回')
    await page.locator('.el-message-box').getByRole('button', { name: '确认驳回' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    await page.waitForFunction(
      () => [...document.querySelectorAll('.el-tag')].some(
        (e) => e.textContent.trim() === '已驳回' && e.offsetParent !== null
      ),
      null,
      { timeout: 10000 }
    )
    checks.驳回后追加单已驳回 = true

    // 无待确认追加后完成主单收尾（被驳回的不挡 complete）
    await page.getByRole('button', { name: '开始维修' }).click()
    await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
    await page.locator('.el-dialog:visible textarea').first().fill('QA 追加场景：开始维修主单')
    await page.locator('.el-dialog:visible').getByRole('button', { name: '确认开始' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    await waitTag('维修中')
    await page.getByRole('button', { name: '确认维修完成' }).click()
    await page.waitForSelector('.el-dialog:visible', { timeout: 10000 })
    await page.locator('.el-dialog:visible textarea').first().fill('QA 追加场景：维修完成收尾')
    await page.locator('.el-dialog:visible').getByRole('button', { name: '确认完成' }).click()
    await page.waitForSelector('.el-message--success', { timeout: 10000 })
    await waitTag('已完成')
    checks.场景五主单完成收尾 = true
  } else {
    checks['追加单场景（库存<2自动跳过）'] = true
  }

  return {
    allPass: Object.values(checks).every(Boolean),
    checks,
    报修单号: repairId,
    目标设备: target.name
  }
}

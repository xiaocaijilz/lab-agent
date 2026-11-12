/**
 * AI 预约链路浏览器复现（㉔ 后回归，2026-11-10）：验证"一问直达确认框"与
 * "信息不全只追问"两条行为在真实浏览器里的表现（对应 eval S1/S2/S6）。
 *
 * 场景 1（容量诉求回归）："帮我预约容量最大的实验室" → 一条消息内必弹确认框
 *         → 确认框必须选中的是软件工程实验室且显示容纳人数 50 人（线上实测
 *         模型把 24 人的机器人实验室当最大约了出去）→ 点确认提交 → 预约创建
 *         成功（脚本自己调取消接口清理测试预约）。
 * 场景 2：清空对话后只发"帮我预约" → 必不弹确认框 + 回答含追问。
 * 场景 3（容量36幻觉回归，2026-11-11）：线上爸爸账号问"预约容量36的实验室"
 *        模型答"通信工程实验室"（不存在的实验室，正确是物联网综合实验室）。
 *        3a：只问不约（不带时间）→ 回答必须指名物联网综合实验室、绝不出现
 *        通信工程、且追问日期时段；3b：带时间 → 确认框选中物联网综合实验室
 *        且显示容纳人数 36 人 → 提交后清理。
 * 场景 4（设备数量最多回归，2026-11-11）：线上答成 30 台的嵌入式三件套，
 *        真实最大是数字电路实验室 4 种设备各 48 台。修复=list_equipment 按
 *        数量降序 + 提示词规则。断言回答含数字电路实验室+48、不含"各 30 台"。
 *
 * 用法：node C:/Users/86187/.claude/skills/browser-automation/browser.mjs \
 *        http://localhost:5173/login --script ./qa-chat-repro.mjs
 */
export default async function run(page, ui) {
  const OUT = process.env.QA_SHOT_DIR || '.'
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.waitForTimeout(1000)
  const checks = {}

  const pad = (n) => String(n).padStart(2, '0')
  const d = new Date(Date.now() + 86400000)
  const tomorrow = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`

  await page.locator('input[placeholder="请输入账号"]').fill('stu1018')
  await page.locator('input[placeholder="请输入密码"]').fill('Vtest123456')
  await page.getByRole('button', { name: '登录' }).click()
  await page.waitForURL('**/manager/home', { timeout: 15000 })
  // 进 AI 助手（菜单点击，SPA 路由）
  await page.locator('.el-menu-item', { hasText: 'AI 助手' }).click()
  await page.waitForURL('**/manager/chat', { timeout: 10000 })
  await page.waitForTimeout(800)
  // 清掉 stu1018 的对话历史（QA 浏览器 profile 可能复用 localStorage）；
  // 只清 chat_history_*，绝不能 localStorage.clear()——token/user 也在里面，
  // 清掉后 reload 会被路由守卫踢回登录页
  await page.evaluate(() => {
    Object.keys(localStorage)
      .filter((k) => k.startsWith('chat_history_'))
      .forEach((k) => localStorage.removeItem(k))
  })
  await page.reload()
  await page.waitForTimeout(1000)

  // ============ 场景 1：容量最大 → 确认框显示软件工程实验室 50 人 → 提交 ============
  const sendMsg = async (text) => {
    await page.locator('.chat-input textarea').fill(text)
    await page.getByRole('button', { name: '发送' }).click()
  }
  await sendMsg(`帮我预约容量最大的实验室，明天16点到17点`)

  // 确认框必须在一条消息内出现（ElMessageBox 的 DOM：.el-message-box）
  let dialogSeen = true
  try {
    await page.waitForSelector('.el-message-box', { timeout: 45000 })
  } catch {
    dialogSeen = false
  }
  checks.容量诉求一条消息弹确认框 = dialogSeen
  if (dialogSeen) {
    const dlgText = await page.locator('.el-message-box').innerText()
    // 核心回归：必须选中软件工程实验室（容量 50，最大）而不是机器人实验室（24）
    checks.确认框选中软件工程实验室 = dlgText.includes('软件工程实验室')
    checks.确认框不选机器人实验室 = !dlgText.includes('机器人与智能控制实验室')
    checks.确认框显示容纳人数50 = dlgText.includes('容纳人数：50 人')
    checks.确认框含日期时段 = dlgText.includes(tomorrow) && dlgText.includes('16:00 - 17:00')
    await page.screenshot({ path: `${OUT}/chat-1-dialog.png`, fullPage: true })
    await page.getByRole('button', { name: '确认提交' }).click()
    // 系统记录灰字 + 模型收尾
    try {
      await page.waitForFunction(
        () => [...document.querySelectorAll('.sys-note')].some(n => n.innerText.includes('预约创建成功')),
        { timeout: 45000 }
      )
      checks.确认后系统记录出现 = true
    } catch {
      checks.确认后系统记录出现 = false
    }
    await page.waitForTimeout(2000)
    await page.screenshot({ path: `${OUT}/chat-2-after-confirm.png`, fullPage: true })
    // 清理：取消刚创建的测试预约（明天 16-17 的 stu1018 软件工程实验室预约）
    const cleanup = await page.evaluate(async (tomorrow) => {
      const auth = { Authorization: 'Bearer ' + localStorage.getItem('token') }
      const list = await fetch('/api/booking/my?page=1&page_size=5', { headers: auth }).then(r => r.json())
      const items = list?.data?.items || []
      const mine = items.find(b => b.book_date === tomorrow && b.start_time === '16:00' && String(b.lab_id) === '12')
      if (!mine) return { created: false }
      const cancel = await fetch(`/api/booking/${mine.id}/cancel`, { method: 'POST', headers: auth }).then(r => r.status)
      return { created: true, id: mine.id, cancelStatus: cancel }
    }, tomorrow)
    checks.预约确实创建成功 = cleanup.created === true
    checks.测试预约已清理 = cleanup.created === false || cleanup.cancelStatus === 200
  }

  // ============ 场景 2：信息不全 → 只追问、不弹框 ============
  await page.evaluate(() => {
    // 点"清空对话"按钮太重（要走确认框），直接清 store 不可行——
    // 只清 chat_history_* 再 reload（token 必须保留，否则被踢回登录页）
    Object.keys(localStorage)
      .filter((k) => k.startsWith('chat_history_'))
      .forEach((k) => localStorage.removeItem(k))
  })
  await page.reload()
  await page.waitForTimeout(1000)
  await sendMsg('帮我预约')
  let dialog2 = false
  try {
    await page.waitForSelector('.el-message-box', { timeout: 30000 })
    dialog2 = true
  } catch {}
  checks.信息不全不弹确认框 = !dialog2
  const lastBubble = await page.evaluate(() => {
    const rows = [...document.querySelectorAll('.msg-row.is-assistant .bubble')]
    return rows.length ? rows[rows.length - 1].innerText : ''
  })
  checks.信息不全回答含追问 = /哪个|什么|日期|时间|时段|实验室/.test(lastBubble)
  await page.waitForTimeout(800)
  await page.screenshot({ path: `${OUT}/chat-3-vague.png`, fullPage: true })

  // ============ 场景 3a：容量36问答 → 必须指名物联网综合实验室、不编名字 ============
  await page.evaluate(() => {
    Object.keys(localStorage)
      .filter((k) => k.startsWith('chat_history_'))
      .forEach((k) => localStorage.removeItem(k))
  })
  await page.reload()
  await page.waitForTimeout(1000)
  // 坑 1：发送时前端立刻推一个空占位气泡（chat.vue 里 content:'' 的 streaming
  // bubble），按"气泡数量增加"等待会立刻匹配到空气泡。
  // 坑 2：气泡 innerText 也判不了——流式期间光标 <span class="cursor">▍</span>
  // 让 innerText 永远非空，发送瞬间就能匹配上。此时若 reload，会把还在流式
  // 的请求掐断（服务端记"客户端断开连接"）。
  // 可靠信号：输入框 :disabled="streaming"，done/error 才恢复可用——
  // 等它重新可用 = 整轮（含工具轮）真正结束。
  await sendMsg('帮我预约容量36的实验室') // 线上原文：不带时间 → 模型当时答"通信工程实验室"
  try {
    // 两段等待：先确认输入框进入禁用（流式开始、click 已生效），再等恢复可用
    await page.waitForFunction(
      () => document.querySelector('.chat-input textarea')?.disabled === true,
      { timeout: 5000 }
    )
    await page.waitForFunction(
      () => {
        const el = document.querySelector('.chat-input textarea')
        return !!el && !el.disabled
      },
      { timeout: 60000 }
    )
  } catch {}
  const bubble36 = await page.evaluate(() => {
    const rows = [...document.querySelectorAll('.msg-row.is-assistant .bubble')]
    return rows.length ? rows[rows.length - 1].innerText : ''
  })
  checks.容量36指名物联网综合实验室 = bubble36.includes('物联网综合实验室')
  checks.容量36不出现通信工程实验室 = !bubble36.includes('通信工程')
  checks.容量36信息不全追问时段 = /日期|时间|时段|几点/.test(bubble36)
  checks.容量36信息不全不弹确认框 = !(await page.locator('.el-message-box').count())
  await page.screenshot({ path: `${OUT}/chat-4-cap36-ask.png`, fullPage: true })

  // ============ 场景 3b：容量36带时间 → 确认框选物联网综合实验室 36 人 → 提交 ============
  await page.evaluate(() => {
    Object.keys(localStorage)
      .filter((k) => k.startsWith('chat_history_'))
      .forEach((k) => localStorage.removeItem(k))
  })
  await page.reload()
  await page.waitForTimeout(1000)
  await sendMsg('帮我预约容量36的实验室，明天18点到19点')
  let dialog3 = false
  try {
    await page.waitForSelector('.el-message-box', { timeout: 45000 })
    dialog3 = true
  } catch {}
  checks.容量36预约弹确认框 = dialog3
  if (dialog3) {
    const dlgText3 = await page.locator('.el-message-box').innerText()
    checks.容量36确认框选物联网综合实验室 = dlgText3.includes('物联网综合实验室')
    checks.容量36确认框显示容纳36人 = dlgText3.includes('容纳人数：36 人')
    checks.容量36确认框不出现通信工程 = !dlgText3.includes('通信工程')
    checks.容量36确认框含日期时段 = dlgText3.includes(tomorrow) && dlgText3.includes('18:00 - 19:00')
    await page.screenshot({ path: `${OUT}/chat-5-cap36-dialog.png`, fullPage: true })
    await page.getByRole('button', { name: '确认提交' }).click()
    try {
      await page.waitForFunction(
        () => [...document.querySelectorAll('.sys-note')].some(n => n.innerText.includes('预约创建成功')),
        { timeout: 45000 }
      )
      checks.容量36确认后系统记录出现 = true
    } catch {
      checks.容量36确认后系统记录出现 = false
    }
    await page.waitForTimeout(2000)
    // 清理：取消刚创建的测试预约（明天 18-19 的 stu1018 物联网综合实验室预约，lab_id 13）
    const cleanup3 = await page.evaluate(async (tomorrow) => {
      const auth = { Authorization: 'Bearer ' + localStorage.getItem('token') }
      const list = await fetch('/api/booking/my?page=1&page_size=5', { headers: auth }).then(r => r.json())
      const items = list?.data?.items || []
      const mine = items.find(b => b.book_date === tomorrow && b.start_time === '18:00' && String(b.lab_id) === '13')
      if (!mine) return { created: false }
      const cancel = await fetch(`/api/booking/${mine.id}/cancel`, { method: 'POST', headers: auth }).then(r => r.status)
      return { created: true, id: mine.id, cancelStatus: cancel }
    }, tomorrow)
    checks.容量36预约确实创建成功 = cleanup3.created === true
    checks.容量36测试预约已清理 = cleanup3.created === false || cleanup3.cancelStatus === 200
  }

  // ============ 场景 4：设备数量最多 → 必须答数字电路实验室 48 台（2026-11-11 线上答错成 30 台三件套） ============
  const waitReply = async () => {
    await page.waitForFunction(
      () => document.querySelector('.chat-input textarea')?.disabled === true,
      { timeout: 5000 }
    ).catch(() => {})
    await page.waitForFunction(
      () => {
        const el = document.querySelector('.chat-input textarea')
        return !!el && !el.disabled
      },
      { timeout: 60000 }
    ).catch(() => {})
  }
  await page.evaluate(() => {
    Object.keys(localStorage)
      .filter((k) => k.startsWith('chat_history_'))
      .forEach((k) => localStorage.removeItem(k))
  })
  await page.reload()
  await page.waitForTimeout(1000)
  await sendMsg('哪个设备数量最多')
  await waitReply()
  const bubble4 = await page.evaluate(() => {
    const rows = [...document.querySelectorAll('.msg-row.is-assistant .bubble')]
    return rows.length ? rows[rows.length - 1].innerText : ''
  })
  checks.设备最多答数字电路实验室 = bubble4.includes('数字电路实验室')
  checks.设备最多答48台 = bubble4.includes('48')
  checks.设备最多不答30台三件套 = !bubble4.includes('各 30 台')
  checks.设备最多纯问答不弹确认框 = !(await page.locator('.el-message-box').count())
  await page.screenshot({ path: `${OUT}/chat-6-equip-max.png`, fullPage: true })

  console.log('[qa-checks]', JSON.stringify(checks))
  return { allPass: Object.values(checks).every(Boolean), checks, lastBubble }
}

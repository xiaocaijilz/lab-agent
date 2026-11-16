/**
 * AI 会话 trace 下钻浏览器验收（2026-11-15）：轻量可观测性落地的端到端链路——
 * stu1018 发一条纯咨询问题（不触发预约工具/确认框）→ 会话结束 ai_usage 落库
 * （带 trace_id）→ 切 admin_test_1020 回看板 → 点 AI 概览卡开抽屉 →
 * 统计条与卡片同口径 → 列表第一行 = stu1018 最新会话（trace_id 12 位 hex、
 * 成本列 $ 开头）→ 点行进详情：q/a 非空、时间线条目 ≥5、层标签含
 * Java 代理/DeepSeek LLM/账本、原始行含 usage 汇总 → 返回列表不重拉 →
 * 关闭抽屉状态机归位。
 *
 * 用法：node C:/Users/86187/.claude/skills/browser-automation/browser.mjs \
 *        http://localhost:5173/login --script ./qa-ai-monitor.mjs
 *
 * 踩坑预置：
 * 1. 落库发生在 SSE 流结束后的 finally（异步），断言列表前必须等"回答完成"+
 *    额外 3 秒缓冲——流刚停就去点抽屉会查不到最新行。
 * 2. el-collapse 收起时内容 display:none，innerText 读不到——先点头部展开再断言。
 * 3. 切账号必须 localStorage.clear()（路由守卫 3：已登录访问 /login 被弹回），
 *    与 qa-chat-repro 里"只清 chat_history_*"的场景相反。
 */
export default async function run(page, ui) {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.waitForTimeout(1000)
  const checks = {}

  const login = async (user, pass) => {
    const accountInput = page.locator('input[placeholder="请输入账号"]')
    if (await accountInput.count()) {
      await accountInput.fill(user)
      await page.locator('input[placeholder="请输入密码"]').fill(pass)
      await page.getByRole('button', { name: '登录' }).click()
      await page.waitForURL('**/manager/home', { timeout: 15000 })
    }
  }

  // ============ 1. stu1018 发一条纯咨询问题（不触发预约工具） ============
  await login('stu1018', 'Vtest123456')
  await page.locator('.el-menu-item', { hasText: 'AI 助手' }).click()
  await page.waitForURL('**/manager/chat', { timeout: 10000 })
  await page.waitForTimeout(800)
  // 只清对话历史，保留 token/user（qa-chat-repro 同款）
  await page.evaluate(() => {
    Object.keys(localStorage)
      .filter((k) => k.startsWith('chat_history_'))
      .forEach((k) => localStorage.removeItem(k))
  })
  await page.reload()
  await page.waitForTimeout(1000)

  // 纯知识咨询：RAG 直答，不触发工具循环/确认框
  await page.locator('.chat-input textarea').fill('实验室预约有什么规则需要注意吗？')
  await page.getByRole('button', { name: '发送' }).click()
  // 等回答完成：最后一个 assistant 气泡有内容且流式光标消失（≤60s）
  await page.waitForFunction(
    () => {
      const rows = [...document.querySelectorAll('.msg-row.is-assistant')]
      const last = rows[rows.length - 1]
      return last && last.querySelector('.bubble')?.innerText.trim()
        && !last.querySelector('.cursor')
    },
    { timeout: 60000 }
  )
  // 落库在流结束后的 finally（异步），留 3 秒缓冲再切账号
  await page.waitForTimeout(3000)
  checks.学生咨询回答完成 = true

  // ============ 2. 切管理员看板，点 AI 概览卡开抽屉 ============
  await page.evaluate(() => localStorage.clear())
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1200)
  await login('admin_test_1020', 'Vtest123456')
  await page.waitForFunction(() => document.querySelectorAll('.chart-card canvas').length >= 3, { timeout: 15000 })
  await page.waitForTimeout(600)

  const cardClickable = await page.evaluate(() => {
    const el = document.querySelector('.ai-monitor-card')
    return !!el && getComputedStyle(el).cursor === 'pointer'
  })
  checks.AI概览卡可点样式 = cardClickable

  // 卡片四指标值（抽屉统计条断言的同口径基准）
  const cardStats = await page.evaluate(() =>
    [...document.querySelectorAll('.ai-monitor-card .ai-stat')].map(s => s.innerText.replace(/\n/g, '='))
  )

  await page.locator('.ai-monitor-card').click()
  await page.waitForSelector('.el-drawer', { timeout: 10000 })
  await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
  await page.waitForTimeout(400)

  const drawerStats = await page.evaluate(() =>
    [...document.querySelectorAll('.el-drawer .aim-stat')].map(s => s.innerText.replace(/\n/g, '='))
  )
  // 抽屉统计条 = 卡片指标 + 估算成本（会话数/Token/成功率/平均响应时间四值严格一致）
  const shared = ['会话数', 'Token', '工具调用成功率', '平均响应时间']
  checks.抽屉已打开标题正确 = (await page.locator('.el-drawer .aim-title').innerText()).includes('AI 会话明细')
  checks.统计条与卡片四指标同口径 = shared.every(label =>
    drawerStats.some(d => d.includes(label) && cardStats.some(c => c === d))
  )
  // aim-stat innerText 是"值\n标签"顺序（`$0.1236=估算成本`），与卡片 .ai-stat 同构
  checks.统计条含估算成本 = drawerStats.some(d => d.startsWith('$') && d.endsWith('估算成本'))

  // 列表第一行 = stu1018 最新会话（id 倒序；管理员用不了聊天，刚才只有 stu1018 在说）
  const firstRow = await page.locator('.el-drawer .el-table__row').first().innerText()
  checks.列表第一行是stu1018最新会话 = firstRow.includes('@stu1018')
  checks.第一行trace_id为12位hex = /[0-9a-f]{12}/.test(firstRow)
  const costCell = await page.evaluate(() =>
    document.querySelector('.el-drawer .el-table__row .aim-cost')?.innerText?.trim() ?? ''
  )
  checks.成本列美元格式 = /^\$\d/.test(costCell)
  checks.状态列为正常 = firstRow.includes('正常')

  // ============ 3. 点行进详情：五层链路时间线 ============
  await page.locator('.el-drawer .el-table__row').first().click()
  await page.waitForFunction(() => document.querySelectorAll('.el-drawer .el-timeline-item').length > 0, { timeout: 15000 })
  await page.waitForTimeout(400)

  const detail = await page.evaluate(() => {
    const qaTexts = [...document.querySelectorAll('.el-drawer .aim-qa-text')].map(e => e.innerText.trim())
    const layers = [...document.querySelectorAll('.el-drawer .aim-layer-tag')].map(e => e.innerText.trim())
    return {
      title: document.querySelector('.el-drawer .aim-title')?.innerText ?? '',
      timelineCount: document.querySelectorAll('.el-drawer .el-timeline-item').length,
      qaTexts,
      layers,
      hasDegradeAlert: !!document.querySelector('.el-drawer .el-alert')
    }
  })
  checks.详情标题含会话号与trace = /会话 #\d+ · trace [0-9a-f]{12}/.test(detail.title)
  checks.链路时间线至少5行 = detail.timelineCount >= 5
  checks.问答文本非空 = detail.qaTexts.length >= 1 && detail.qaTexts.every(t => t.length > 0)
  checks.层标签含Java代理与LLM与账本 = ['Java 代理', 'DeepSeek LLM', '账本'].every(l => detail.layers.includes(l))
  checks.无降级提示 = !detail.hasDegradeAlert

  // 原始日志行折叠：先点头部展开（收起时 display:none 读不到），再断言含账本行
  await page.locator('.el-drawer .el-collapse-item__header').click()
  await page.waitForTimeout(400)
  const rawText = await page.evaluate(() =>
    document.querySelector('.el-drawer .aim-raw')?.textContent ?? ''
  )
  checks.原始行含usage汇总账本 = rawText.includes('usage 汇总')

  // ============ 4. 返回列表不重拉 + 关闭抽屉归位 ============
  await page.getByRole('button', { name: '返回列表' }).click()
  await page.waitForSelector('.el-drawer .el-table__row', { timeout: 5000 })
  checks.返回列表仍有数据 = (await page.locator('.el-drawer .el-table__row').count()) > 0

  await page.keyboard.press('Escape')
  await page.waitForTimeout(600)
  const drawerGone = await page.evaluate(() =>
    !document.querySelector('.el-drawer') || !document.querySelector('.el-drawer')?.offsetParent
  )
  checks.关闭抽屉后回到看板 = drawerGone && (await page.locator('.ai-monitor-card').count()) === 1

  return {
    allPass: Object.values(checks).every(Boolean),
    checks,
    cardStats,
    drawerStats,
    firstRow,
    detail
  }
}

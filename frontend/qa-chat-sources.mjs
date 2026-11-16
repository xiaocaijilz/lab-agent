/**
 * ㉗ AI 对话韧性补强·浏览器验收：RAG 来源展示（2026-11-14）
 *
 * 场景：学生登录 → AI 助手页 → 问规则类问题（人工文档无条件附带，必命中）
 * → 断言回答下方渲染"参考：…"来源行，且流式回答正常完整结束。
 *
 * 用法：node C:/Users/86187/.claude/skills/browser-automation/browser.mjs \
 *        http://localhost:5173/login --script ./qa-chat-sources.mjs
 *
 * 前置：后端 8000（Java）+ AI 服务 8001（含 ㉗ 代码）+ 前端 5173 已起。
 */

export default async function run(page, ui) {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.waitForTimeout(800)
  await page.locator('input[placeholder="请输入账号"]').fill('stu1018')
  await page.locator('input[placeholder="请输入密码"]').fill('Vtest123456')
  await page.getByRole('button', { name: '登录' }).click()
  await page.waitForURL('**/manager/home', { timeout: 15000 })

  // 进 AI 助手页（菜单项名"AI 助手"，路由 /manager/chat）
  await page.locator('.el-menu-item', { hasText: 'AI 助手' }).click()
  await page.waitForURL('**/manager/chat', { timeout: 10000 })

  const checks = {}
  const textarea = page.locator('.chat-input textarea')
  await textarea.fill('预约规则是什么？')
  await page.getByRole('button', { name: '发送' }).click()

  // 来源折叠行：人工文档无条件附带，RAG 正常时任何问题都有命中 → 必出
  // "参考来源 · N"折叠按钮（㉘ 起默认折叠，不占版面）
  checks.回答下方渲染折叠的来源按钮 = await page
    .waitForFunction(
      () => [...document.querySelectorAll('.sources-toggle')].some(
        (n) => /参考来源\s*·\s*\d+/.test(n.innerText)
      ),
      null,
      { timeout: 60000 }
    )
    .then(() => true)
    .catch(() => false)

  // 流式完整结束：光标消失 + 停止按钮变回发送 = 收到 done（重试改造没破坏流）
  const finished = await page
    .waitForFunction(
      () => document.querySelector('.cursor') === null
        && [...document.querySelectorAll('.chat-input button')].some(b => b.innerText.includes('发送')),
      null,
      { timeout: 60000 }
    )
    .then(() => true)
    .catch(() => false)
  checks.流式回答完整结束 = finished

  // 点击展开 → 完整标题列表出现且含预约规则文档
  await page.locator('.sources-toggle').first().click()
  const sourcesText = await page.evaluate(() =>
    [...document.querySelectorAll('.sources-list')].map(n => n.innerText).join(' | ')
  )
  checks.展开后来源含预约规则文档 = sourcesText.includes('预约规则')

  // 再点收起 → 列表消失（折叠交互闭环）
  await page.locator('.sources-toggle').first().click()
  const collapsedAgain = await page.evaluate(() =>
    [...document.querySelectorAll('.msg-sources')].every(
      (n) => !n.querySelector('.sources-list') && n.innerText.includes('参考来源')
    )
  )
  checks.再次点击收起来源列表 = collapsedAgain

  // 错误气泡不该出现（重试改造没引入失败）
  const hasError = await page.evaluate(() =>
    [...document.querySelectorAll('.bubble.is-error')].length > 0
  )
  checks.无错误气泡 = !hasError

  return {
    allPass: Object.values(checks).every(Boolean),
    checks,
    detail: { sourcesText }
  }
}

/**
 * ⑰ README 配图脚本：四张真实页面截图（登录 → 各页 → 截图 → 切账号）
 * 输出到 docs/images/（README 相对引用）。
 * 用法：node C:/Users/86187/.claude/skills/browser-automation/browser.mjs \
 *        http://localhost:5173/login --script ./qa-readme-shots.mjs
 */
import path from 'node:path'

const OUT = path.resolve(process.cwd(), '../docs/images')

export default async function run(page, ui) {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.waitForTimeout(1000)

  const login = async (user, pass) => {
    const accountInput = page.locator('input[placeholder="请输入账号"]')
    if (await accountInput.count()) {
      await accountInput.fill(user)
      await page.locator('input[placeholder="请输入密码"]').fill(pass)
      await page.getByRole('button', { name: '登录' }).click()
      await page.waitForURL('**/manager/home', { timeout: 15000 })
    }
  }

  // 1. 管理员看板（等图表 canvas 渲染完，多停 1.5s 让动画稳定）
  await login('admin_test_1020', 'Vtest123456')
  await page.waitForFunction(() => document.querySelectorAll('.chart-card canvas').length >= 3, { timeout: 15000 })
  await page.waitForTimeout(2000)
  await page.screenshot({ path: path.join(OUT, 'dashboard-admin.png') })

  // 2. 学生端 AI 助手：真实提问带 RAG 来源引用（截图价值点=来源行+流式回答）
  await page.evaluate(() => localStorage.clear())
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1000)
  await login('stu1018', 'Vtest123456')
  await page.locator('.el-menu-item', { hasText: 'AI 助手' }).click()
  await page.waitForURL('**/manager/chat', { timeout: 10000 })
  await page.waitForTimeout(800)
  await page.evaluate(() => {
    Object.keys(localStorage)
      .filter((k) => k.startsWith('chat_history_'))
      .forEach((k) => localStorage.removeItem(k))
  })
  await page.reload()
  await page.waitForTimeout(1000)
  await page.locator('.chat-input textarea').fill('实验室预约有什么规则需要注意吗？')
  await page.getByRole('button', { name: '发送' }).click()
  await page.waitForFunction(
    () => {
      const rows = [...document.querySelectorAll('.msg-row.is-assistant')]
      const last = rows[rows.length - 1]
      return last && last.querySelector('.bubble')?.innerText.trim()
        && !last.querySelector('.cursor')
    },
    { timeout: 60000 }
  )
  await page.waitForTimeout(1500)
  await page.screenshot({ path: path.join(OUT, 'chat-ai.png') })

  // 3. 我的预约页
  await page.locator('.el-menu-item', { hasText: '我的预约' }).click()
  await page.waitForURL('**/manager/mybooking', { timeout: 10000 })
  await page.waitForTimeout(1500)
  await page.screenshot({ path: path.join(OUT, 'bookings.png') })

  // 4. 我的报修页（学生端报修入口）
  await page.locator('.el-menu-item', { hasText: '我的报修' }).click()
  await page.waitForURL('**/manager/myrepair', { timeout: 10000 })
  await page.waitForTimeout(1500)
  await page.screenshot({ path: path.join(OUT, 'repair.png') })

  return { shots: ['dashboard-admin.png', 'chat-ai.png', 'bookings.png', 'repair.png'] }
}

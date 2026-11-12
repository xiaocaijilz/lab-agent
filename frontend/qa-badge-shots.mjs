/**
 * 徽标视觉验收（⑲ 徽标重设计后）：学生登录（带未读通知）→ 断言菜单未读
 * 胶囊完全位于 header 下方（不被下框裁切），并输出截图。
 *
 * 用法：node C:/Users/86187/.claude/skills/browser-automation/browser.mjs \
 *        http://localhost:5173/login --script ./qa-badge-shots.mjs
 */
export default async function run(page, ui) {
  const OUT = process.env.QA_SHOT_DIR || '.'
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.waitForTimeout(1200)

  await page.locator('input[placeholder="请输入账号"]').fill('stu1018')
  await page.locator('input[placeholder="请输入密码"]').fill('Vtest123456')
  await page.getByRole('button', { name: '登录' }).click()
  await page.waitForURL('**/manager/home', { timeout: 15000 })
  await page.waitForTimeout(2500)

  // 未读胶囊在 DOM 里出现
  await page.waitForFunction(
    () => [...document.querySelectorAll('.menu-unread')].some(x => x.offsetParent !== null),
    { timeout: 10000 }
  )

  // 1. 整页（首页 + 左侧菜单徽标）
  await page.screenshot({ path: `${OUT}/badge-1-full.png`, fullPage: true })

  // 2. 左侧菜单特写
  await page.locator('.el-aside .el-menu').screenshot({ path: `${OUT}/badge-2-menu.png` })

  // 3. 几何断言：胶囊必须整体位于 header 下框（bottom）之下，且在其菜单项内部
  const box = await page.evaluate(() => {
    const rect = (el) => el ? { top: Math.round(el.getBoundingClientRect().top), bottom: Math.round(el.getBoundingClientRect().bottom), left: Math.round(el.getBoundingClientRect().left), right: Math.round(el.getBoundingClientRect().right) } : null
    const pills = [...document.querySelectorAll('.menu-unread')].filter(x => x.offsetParent !== null)
    const header = document.querySelector('.el-header')
    return {
      pills: pills.map(p => ({ ...rect(p), text: p.innerText.trim() })),
      header: rect(header),
      items: pills.map(p => rect(p.closest('.el-menu-item')))
    }
  })
  console.log('[qa-box]', JSON.stringify(box))
  const headerBottom = box.header.bottom
  const checks = {}
  checks.胶囊数量为2 = box.pills.length === 2
  checks.胶囊都在header下框之下 = box.pills.every(p => p.top >= headerBottom)
  checks.胶囊都在各自菜单项内部 = box.pills.every((p, i) => {
    const it = box.items[i]
    return it && p.top >= it.top && p.bottom <= it.bottom && p.left >= it.left && p.right <= it.right
  })
  checks.胶囊文案为未读数 = box.pills.every(p => /^\d+$/.test(p.text)) && box.pills.every(p => p.text === box.pills[0].text)
  const allPass = Object.values(checks).every(Boolean)
  console.log('[qa-checks]', JSON.stringify(checks), 'allPass=' + allPass)

  return { allPass, checks, box }
}

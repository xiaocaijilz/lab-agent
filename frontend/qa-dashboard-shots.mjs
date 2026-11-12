/**
 * ⑳.5 看板视觉验收截图：首页默认态（含待审核空态）/ KPI hover 反馈 /
 * 近 30 天切换 / 审核页日期筛选落地。只截图不跑断言（断言在 qa-dashboard.mjs）。
 *
 * 用法：node C:/Users/86187/.claude/skills/browser-automation/browser.mjs \
 *        http://localhost:5173/login --script ./qa-dashboard-shots.mjs
 */
export default async function run(page, ui) {
  const OUT = process.env.QA_SHOT_DIR || '.'
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.waitForTimeout(1200)

  const login = async (user, pass) => {
    const accountInput = page.locator('input[placeholder="请输入账号"]')
    if (await accountInput.count()) {
      await accountInput.fill(user)
      await page.locator('input[placeholder="请输入密码"]').fill(pass)
      await page.getByRole('button', { name: '登录' }).click()
      await page.waitForURL('**/manager/home', { timeout: 15000 })
    }
  }

  await login('admin_test_1020', 'Vtest123456')
  await page.waitForFunction(() => document.querySelectorAll('.chart-card canvas').length >= 3, { timeout: 15000 })
  await page.waitForTimeout(800)

  // 1. 首页默认态（近 7 天 + 待审核空态 + AI 运行概览）
  await page.screenshot({ path: `${OUT}/dash-1-home.png`, fullPage: true })

  // 2. KPI 卡片 hover：鼠标悬停"实验室总数"卡片，等 300ms 过渡完成
  await page.locator('.kpi-card').nth(0).hover()
  await page.waitForTimeout(400)
  await page.screenshot({ path: `${OUT}/dash-2-kpi-hover.png`, fullPage: true })

  // 3. 近 30 天切换
  await page.getByText('近30天', { exact: true }).click()
  for (let i = 0; i < 20; i++) {
    await page.waitForTimeout(400)
    const len = await page.evaluate(() => {
      const holders = [...document.querySelectorAll('.chart-card canvas')]
      return holders.length
    })
    if (len >= 3) break
  }
  await page.waitForTimeout(900)
  await page.screenshot({ path: `${OUT}/dash-3-trend30.png`, fullPage: true })

  // 4. 今日新增预约卡片跳转 → 审核页日期筛选落地
  await page.getByText('近7天', { exact: true }).click()
  await page.waitForTimeout(800)
  await page.locator('.kpi-card').nth(3).click()
  await page.waitForURL('**/manager/bookingadmin?date=**', { timeout: 15000 })
  await page.waitForTimeout(900)
  await page.screenshot({ path: `${OUT}/dash-4-booking-date.png`, fullPage: true })

  // 5. 待审核卡片跳转 → 状态下拉自动选中
  await page.goto('http://localhost:5173/manager/home')
  await page.waitForFunction(() => document.querySelectorAll('.chart-card canvas').length >= 3, { timeout: 15000 })
  await page.waitForTimeout(600)
  await page.locator('.kpi-card').nth(4).click()
  await page.waitForURL('**/manager/bookingadmin?status=1', { timeout: 15000 })
  await page.waitForTimeout(900)
  await page.screenshot({ path: `${OUT}/dash-5-booking-status.png`, fullPage: true })

  return { shots: '5 张截图已写入 ' + OUT }
}

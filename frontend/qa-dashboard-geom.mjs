/**
 * ⑳.5 看板布局/视觉几何验收（截图读不了时的替代品：DOM 几何 + 计算样式断言）。
 * 覆盖：KPI 单行排列与 hover 反馈、图表宽度随视口自适应、无横向溢出、
 * 待审核空态紧凑、tooltip 三项配置（confine/appendToBody/pie top 防图例遮挡）。
 *
 * 用法：node C:/Users/86187/.claude/skills/browser-automation/browser.mjs \
 *        http://localhost:5173/login --script ./qa-dashboard-geom.mjs
 */
export default async function run(page, ui) {
  const mainWorld = async code => {
    const key = 'data-qa-' + Math.random().toString(36).slice(2)
    await page.evaluate(({ code, key }) => {
      const s = document.createElement('script')
      s.textContent = `(async function(){ try { const r = await (async()=>{${code}})(); document.documentElement.setAttribute('${key}', JSON.stringify(r ?? null)) } catch (e) { document.documentElement.setAttribute('${key}', JSON.stringify({ __err: String(e) })) } })()`
      document.head.appendChild(s)
      s.remove()
    }, { code, key })
    await page.waitForFunction(k => document.documentElement.hasAttribute(k), key, { timeout: 10000 })
    return await page.evaluate(key => {
      const v = document.documentElement.getAttribute(key)
      document.documentElement.removeAttribute(key)
      return v ? JSON.parse(v) : null
    }, key)
  }

  const noOverflow = async () => await page.evaluate(() => {
    const el = document.documentElement
    return { scrollW: el.scrollWidth, clientW: el.clientWidth }
  })

  await page.setViewportSize({ width: 1440, height: 900 })
  await page.waitForTimeout(1200)

  const accountInput = page.locator('input[placeholder="请输入账号"]')
  await accountInput.fill('admin_test_1020')
  await page.locator('input[placeholder="请输入密码"]').fill('Vtest123456')
  await page.getByRole('button', { name: '登录' }).click()
  await page.waitForURL('**/manager/home', { timeout: 15000 })
  await page.waitForFunction(() => document.querySelectorAll('.chart-card canvas').length >= 3, { timeout: 15000 })
  await page.waitForTimeout(800)

  const checks = {}

  // 1. 无横向溢出 + KPI 五卡同一行（y 坐标相等）+ 图表有实际宽度
  const geom = await mainWorld(`
    const cards = [...document.querySelectorAll('.kpi-card')].map(c => {
      const r = c.getBoundingClientRect()
      return { y: r.y, w: r.width, h: r.height }
    })
    const canvases = [...document.querySelectorAll('.chart-card canvas')].map(c => c.getBoundingClientRect().width)
    const empty = document.querySelector('.pending-empty')
    return {
      cards, canvases,
      emptyH: empty ? empty.getBoundingClientRect().height : null,
      scrollW: document.documentElement.scrollWidth,
      clientW: document.documentElement.clientWidth,
      aiStats: document.querySelectorAll('.ai-stat').length
    }
  `)
  checks.无横向溢出 = geom.scrollW <= geom.clientW + 1
  checks.KPI五卡同一行 = geom.cards.length === 5 && geom.cards.every(c => Math.abs(c.y - geom.cards[0].y) < 2)
  checks.KPI卡片宽度合理 = geom.cards.every(c => c.w > 180 && c.h > 80)
  checks.图表canvas有实际宽度 = geom.canvases.length === 3 && geom.canvases.every(w => w > 200)
  checks.待审核空态紧凑 = geom.emptyH !== null && geom.emptyH < 80
  checks.AI概览四项 = geom.aiStats === 4

  // 2. KPI hover：cursor 手型 + transform 上浮 + 阴影出现
  const before = await mainWorld(`
    const c = document.querySelector('.kpi-card')
    const s = getComputedStyle(c)
    return { cursor: s.cursor, transform: s.transform, shadow: s.boxShadow }
  `)
  checks.KPI默认无阴影 = before.shadow === 'none' && before.transform === 'none'
  await page.locator('.kpi-card').nth(0).hover()
  await page.waitForTimeout(400)
  const after = await mainWorld(`
    const c = document.querySelector('.kpi-card')
    const s = getComputedStyle(c)
    return { cursor: s.cursor, transform: s.transform, shadow: s.boxShadow }
  `)
  checks.KPIhover手型 = after.cursor === 'pointer'
  checks.KPIhover上浮 = after.transform !== 'none' && after.transform.includes('-3')
  checks.KPIhover阴影 = after.shadow !== 'none' && after.shadow.includes('rgba')
  await page.mouse.move(10, 10) // 移开，避免 hover 态残留影响后续断言

  // 3. tooltip 配置（防提示框与图例重叠的三件套）
  const tooltipOpts = await mainWorld(`
    const echartsUrl = performance.getEntriesByType('resource').map(r => r.name).find(n => n.includes('echarts_core.js'))
    const echarts = await import(echartsUrl)
    return [...document.querySelectorAll('.chart-card > div')]
      .map(el => echarts.getInstanceByDom(el)).filter(Boolean)
      .map(h => {
        const o = h.getOption()
        return { type: o.series[0].type, tooltip: o.tooltip?.[0] ?? o.tooltip ?? null }
      })
  `)
  checks.全部tooltip限制在容器内 = tooltipOpts.every(t => t.tooltip?.confine === true)
  checks.全部tooltip提升到body层 = tooltipOpts.every(t => t.tooltip?.appendToBody === true)
  checks.环形图tooltip固定在上方避图例 = tooltipOpts.find(t => t.type === 'pie')?.tooltip?.position === 'top'

  // 4. 视口自适应：1440 → 1280×720 图表跟着缩窄；→ 980×700 卡片换行且无溢出
  const w1440 = geom.canvases[0]
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.waitForTimeout(900)
  const w1280 = await mainWorld(`return [...document.querySelectorAll('.chart-card canvas')].map(c => c.getBoundingClientRect().width)`)
  checks.窄视口图表缩窄 = w1280[0] < w1440 && w1280.every(w => w > 150)
  const ov1280 = await noOverflow()
  checks['1280无溢出'] = ov1280.scrollW <= ov1280.clientW + 1

  await page.setViewportSize({ width: 980, height: 700 })
  await page.waitForTimeout(900)
  const w980 = await mainWorld(`
    const cards = [...document.querySelectorAll('.kpi-card')].map(c => {
      const r = c.getBoundingClientRect()
      return { y: r.y, w: r.width }
    })
    return {
      rows: new Set(cards.map(c => Math.round(c.y))).size,
      cards, scrollW: document.documentElement.scrollWidth,
      clientW: document.documentElement.clientWidth
    }
  `)
  checks.小视口卡片换行不挤压 = w980.rows >= 2 && w980.cards.every(c => c.w > 180)
  checks.小视口无溢出 = w980.scrollW <= w980.clientW + 1

  return {
    allPass: Object.values(checks).every(Boolean),
    checks,
    geom: { cards: geom.cards.map(c => ({ y: Math.round(c.y), w: Math.round(c.w) })), canvases: geom.canvases.map(Math.round), emptyH: geom.emptyH }
  }
}

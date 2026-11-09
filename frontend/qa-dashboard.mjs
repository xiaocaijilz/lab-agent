/**
 * ⑮ 首页看板浏览器验收：管理员看板（数据断言）+ 学生轻量首页
 * + AI 助手角色边界（2026-11-09：管理员菜单无入口 / 直输 URL 被守卫拦回 /
 * 接口 403 兜底，学生侧菜单与聊天不受影响）
 *
 * 用法：node C:/Users/86187/.claude/skills/browser-automation/browser.mjs \
 *        http://localhost:5173/login --script ./qa-dashboard.mjs
 *
 * 踩坑记录（排查了一下午才搞清，务必保留）：
 * 1. patchright 的 page.evaluate 跑在【隔离 world】：DOM 共享、window 全局不共享。
 *    应用代码挂到 window 上的探针在 eval 里读永远是 undefined，会误判成
 *    "脚本没执行/代码陈旧"。要读主 world 数据，注入 <script> 让它在主 world
 *    执行，结果写 DOM 属性再读回（本文件的 mainWorld 桥）。
 * 2. vite 8(rolldown) 会给所有应用模块 URL 加 ?t=<服务启动时间戳>，是正常行为。
 * 3. vue 3.5 已移除元素上的 __vueParentComponent 钩子，别再用它找组件实例。
 * 4. 图表数据断言：从 performance 资源条目里找到 echarts_core.js 的实际 URL 再
 *    import——模块映射缓存会返回与应用同一个模块实例，getInstanceByDom 就能
 *    拿到图实例，应用代码零 QA 钩子。
 */
export default async function run(page, ui) {
  // 主 world 桥：把 code 注入 <script> 在主 world 执行，结果经 DOM 属性传回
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

  const login = async (user, pass) => {
    const accountInput = page.locator('input[placeholder="请输入账号"]')
    if (await accountInput.count()) {
      await accountInput.fill(user)
      await page.locator('input[placeholder="请输入密码"]').fill(pass)
      await page.getByRole('button', { name: '登录' }).click()
      await page.waitForURL('**/manager/home', { timeout: 15000 })
    }
  }

  await page.setViewportSize({ width: 1440, height: 900 })
  await page.waitForTimeout(1500)

  // ============ 管理员 ============
  await login('admin_test_1020', 'Vtest123456')
  await page.waitForFunction(() => document.querySelectorAll('.chart-card canvas').length >= 3, { timeout: 15000 })
  await page.waitForTimeout(600)

  const admin = await mainWorld(`
    const echartsUrl = performance.getEntriesByType('resource').map(r => r.name).find(n => n.includes('echarts_core.js'))
    const echarts = await import(echartsUrl)
    const holders = [...document.querySelectorAll('.chart-card > div')]
      .map(el => echarts.getInstanceByDom(el))
      .filter(Boolean)
    const charts = holders.map(h => {
      const o = h.getOption()
      const s = o.series[0]
      return { type: s.type, xData: o.xAxis?.[0]?.data ?? null, yData: o.yAxis?.[0]?.data ?? null, seriesData: s.data ?? [] }
    })
    return {
      title: document.body.innerText.includes('首页看板'),
      updatedAt: document.querySelector('.updated-at')?.innerText.replace('更新时间 ', '') ?? '',
      charts,
      kpi: [...document.querySelectorAll('.kpi-card')].map(c => c.innerText.replace(/\\n/g, ' | ')),
      ai: [...document.querySelectorAll('.ai-stat')].map(c => c.innerText.replace(/\\n/g, '=')),
      pendingRows: document.querySelectorAll('.el-table__row').length
    }
  `)

  const line = admin.charts.find(c => c.type === 'line')
  const pie = admin.charts.find(c => c.type === 'pie')
  const bar = admin.charts.find(c => c.type === 'bar')
  // ⑮ 踩坑：KPI 待审核数和待审核表格是两个接口（overview.pending_bookings
  // vs booking/admin/list），曾因 PageData 字段名（items）读错成 list 导致
  // KPI 有数、表格永远"暂无数据"——这里把两者绑起来断言
  const pendingKpi = +(admin.kpi.find(t => t.includes('待审核'))?.match(/\d+/)?.[0] || 0)
  // 菜单角色边界（2026-11-09）：AI 助手从管理员端移除，管理员菜单不应出现
  const adminMenu = await page.evaluate(() =>
    [...document.querySelectorAll('.el-menu-item')].map(i => i.innerText.trim()).filter(Boolean)
  )
  const adminChecks = {
    标题为首页看板: admin.title,
    更新时间显示: /^\d{2}:\d{2}:\d{2}$/.test(admin.updatedAt),
    三张图都渲染: admin.charts.length === 3,
    折线图7天趋势: !!line && line.xData.length === 7 && line.seriesData.length === 7,
    环形图五种状态: !!pie && pie.seriesData.length >= 1 && pie.seriesData.every(d => typeof d.name === 'string' && typeof d.value === 'number'),
    TOP5柱状图: !!bar && bar.yData.length >= 1 && bar.yData.length <= 5 && bar.seriesData.length === bar.yData.length,
    五个KPI卡片: admin.kpi.length === 5 && admin.kpi.every(t => /[0-9]+/.test(t)),
    AI面板六项: admin.ai.length === 6 && admin.ai.some(t => t.includes('预估成本')),
    待审核表格行数对齐KPI: admin.pendingRows === Math.min(pendingKpi, 5),
    管理员菜单无AI助手: !adminMenu.includes('AI 助手')
  }

  // ============ 角色边界（2026-11-09：AI 助手从管理员端移除） ============
  // 守卫层：管理员直输 /manager/chat 应被 studentOnly 拦回首页
  await page.goto('http://localhost:5173/manager/chat')
  await page.waitForURL('**/manager/home', { timeout: 15000 })
  adminChecks.管理员直输聊天URL被拦回首页 = true
  // 后端兜底层：管理员 token 调 /api/chat 应 403（该 403 是故意探测，属预期）
  const chat403 = await page.evaluate(async () => {
    const t = localStorage.getItem('token')
    const r = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + t },
      body: JSON.stringify({ messages: [{ role: 'user', content: 'hi' }] })
    })
    const body = await r.json().catch(() => null)
    return { status: r.status, code: body?.code, message: body?.message || '' }
  })
  adminChecks.管理员聊天接口403 = chat403.status === 403 && chat403.code === 403 && chat403.message.includes('学生')

  // ============ 学生（清 token 回登录页，换学生账号） ============
  await page.evaluate(() => localStorage.clear())
  await page.goto('http://localhost:5173/login')
  await page.waitForTimeout(1500)
  await login('stu1018', 'Vtest123456')
  await page.waitForFunction(() => document.body.innerText.includes('待审核'), { timeout: 15000 })
  await page.waitForTimeout(600)

  const student = await page.evaluate(() => {
    const body = document.body.innerText
    const cards = [...document.querySelectorAll('[class*="card"]')].map(c => c.innerText.replace(/\n/g, ' | ').slice(0, 50))
    return {
      hasWelcome: /欢迎|你好/.test(body),
      hasStats: ['我的预约', '待审核', '已通过', '已关闭'].every(t => body.includes(t)),
      quickLinks: ['预约实验室', 'AI 助手', '我的预约'].every(t => cards.some(c => c.startsWith(t))),
      hasAdminCharts: document.querySelectorAll('.chart-card canvas').length > 0,
      statsCards: cards.slice(0, 4)
    }
  })
  const studentMenu = await page.evaluate(() =>
    [...document.querySelectorAll('.el-menu-item')].map(i => i.innerText.trim()).filter(Boolean)
  )
  const studentChecks = {
    欢迎语: student.hasWelcome,
    四个统计卡: student.hasStats,
    三个快捷入口: student.quickLinks,
    无管理员图表: !student.hasAdminCharts,
    学生菜单有AI助手: studentMenu.includes('AI 助手')
  }

  return {
    allPass: [...Object.values(adminChecks), ...Object.values(studentChecks)].every(Boolean),
    admin: adminChecks,
    student: studentChecks,
    studentCards: student.statsCards,
    kpi: admin.kpi,
    ai: admin.ai
  }
}

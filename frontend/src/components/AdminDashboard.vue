<template>
  <!-- ⑮ 管理员首页看板：白卡片整体风格与其它管理页一致。
       排版原则：区块间 24px、卡片内 20px+ 的呼吸感，AI 面板用轻量横条
       （辅助信息不抢 KPI/图表的主视觉权重）。
       ⑳.5 优化：五个 KPI 卡片可点击跳转（hover 上浮+阴影）；趋势图 7/30 天切换；
       Tooltip 全图 confine+appendToBody（提示框与图例不重叠）；待审核空态紧凑化；
       AI 面板改为独立的"AI 运行概览"（会话数/Token/工具调用成功率/平均响应时间）。
       AI 概览卡可点击 → AiMonitorDrawer 会话明细 + 五层 trace 下钻（2026-11-15） -->
  <div
    v-loading="loading"
    style="
      box-sizing: border-box;
      padding: 32px 40px 40px;
      background-color: #fff;
      border: 1px solid #e4e7ed;
      border-radius: 8px;
      box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
    "
  >
    <!-- 标题行：和其它页面同款（灰竖条 + 加粗标题 + 底部横线）。
         右侧"更新时间"让轮询机制对用户可见——看到时间在走，就知道数据是活的 -->
    <div
      style="
        display: flex;
        align-items: center;
        padding-bottom: 18px;
        border-bottom: 1px solid #e4e7ed;
        margin-bottom: 24px;
      "
    >
      <span
        style="
          width: 4px;
          height: 18px;
          background-color: #c0c4cc;
          border-radius: 2px;
          margin-right: 8px;
        "
      ></span>
      <span style="font-size: 20px; font-weight: bold; color: #303133">首页看板</span>
      <span class="updated-at">更新时间 {{ lastUpdated || '—' }}</span>
      <el-button :icon="Refresh" :loading="loading" @click="refreshAll">刷新</el-button>
    </div>

    <!-- KPI 卡片行：五个核心数字，用 flex 均分（el-col 24 格除不尽 5）。
         ⑳.5 全部可点击跳转对应管理页（今日/待审核带筛选参数），
         hover 上浮 + 阴影 + 手型（.kpi-card--link） -->
    <div class="kpi-row">
      <div
        v-for="card in kpiCards"
        :key="card.label"
        class="kpi-card kpi-card--link"
        role="button"
        :tabindex="0"
        @click="goKpi(card)"
        @keydown.enter="goKpi(card)"
      >
        <div class="kpi-icon" :style="{ backgroundColor: card.bg, color: card.color }">
          <el-icon :size="24"><component :is="card.icon" /></el-icon>
        </div>
        <div>
          <div class="kpi-value">{{ card.value }}</div>
          <div class="kpi-label">{{ card.label }}</div>
        </div>
      </div>
    </div>

    <!-- 趋势 + 状态分布（响应式：窄屏单列堆叠） -->
    <el-row :gutter="24" style="margin-bottom: 24px">
      <el-col :xs="24" :sm="24" :md="14">
        <div class="chart-card">
          <div class="chart-title-row">
            <div class="chart-title">预约趋势</div>
            <!-- ⑳.5 近 7 天/近 30 天切换：切换即重新拉真实数据（days 参数），
                 不打前端的二次聚合主意——数据以后端为准 -->
            <el-radio-group v-model="trendDays" size="small" @change="refreshAll">
              <el-radio-button :value="7">近7天</el-radio-button>
              <el-radio-button :value="30">近30天</el-radio-button>
            </el-radio-group>
          </div>
          <div ref="trendRef" class="chart-box" style="height: 260px"></div>
        </div>
      </el-col>
      <el-col :xs="24" :sm="24" :md="10">
        <div class="chart-card">
          <div class="chart-title">预约状态分布</div>
          <div ref="statusRef" class="chart-box" style="height: 260px"></div>
        </div>
      </el-col>
    </el-row>

    <!-- 实验室热度 + 待审核快捷列表 -->
    <el-row :gutter="24" style="margin-bottom: 24px">
      <el-col :xs="24" :sm="24" :md="10">
        <div class="chart-card">
          <div class="chart-title">实验室热度 TOP5（近 30 天）</div>
          <div v-if="hasLabTop" ref="labTopRef" class="chart-box" style="height: 300px"></div>
          <el-empty v-else description="近 30 天暂无预约数据" :image-size="60" />
        </div>
      </el-col>
      <el-col :xs="24" :sm="24" :md="14">
        <div class="chart-card">
          <div class="chart-title">
            待审核预约
            <el-button
              text
              type="primary"
              size="small"
              style="margin-left: 8px"
              @click="$router.push({ path: '/manager/bookingadmin', query: { status: '1' } })"
            >查看全部 ›</el-button>
          </div>
          <!-- 有数据：最近 5 条（后端已按创建时间倒序） -->
          <el-table
            v-if="pendingList.length"
            :data="pendingList"
            size="small"
            style="width: 100%"
            :show-header="true"
          >
            <el-table-column prop="user_name" label="预约人" min-width="90" show-overflow-tooltip />
            <el-table-column prop="lab_name" label="实验室" min-width="120" show-overflow-tooltip />
            <el-table-column prop="book_date" label="日期" width="100" align="center" />
            <el-table-column label="时段" width="110" align="center">
              <template #default="{ row }">{{ row.start_time }} - {{ row.end_time }}</template>
            </el-table-column>
            <el-table-column label="操作" width="120" align="center">
              <template #default="{ row }">
                <el-button type="success" size="small" @click="handleApprove(row)">通过</el-button>
                <el-button type="danger" size="small" @click="handleReject(row)">拒绝</el-button>
              </template>
            </el-table-column>
          </el-table>
          <!-- 空态：紧凑一行（不再用 el-table 自带的"暂无数据"——表格空态
               撑开的高度留下一大片空白；也没有数据可审时不值得占版面） -->
          <div v-else class="pending-empty">
            <el-icon :size="16"><CircleCheck /></el-icon>
            <span>暂无待审核预约</span>
            <span class="pending-empty-tip">学生新提交的预约会出现在这里</span>
          </div>
        </div>
      </el-col>
    </el-row>

    <!-- AI 运行概览：全栈+AI 的差异化模块，数据来自 Python AI 服务写入的 ai_usage 表
         （⑳.5 起落库工具调用成败计数与响应耗时，Java /api/stats/ai 聚合）。
          卡片可点击 → 打开 AiMonitorDrawer（会话明细 + 五层 trace 下钻，
          2026-11-15 落地，轻量可观测性，不引 Langfuse） -->
    <div
      class="chart-card chart-card--link ai-monitor-card"
      role="button"
      tabindex="0"
      @click="aiDrawerVisible = true"
      @keydown.enter="aiDrawerVisible = true"
    >
      <div class="chart-title-row">
        <div class="chart-title">AI 运行概览（近 7 天）</div>
        <span class="ai-monitor-hint">点击查看会话明细 ›</span>
      </div>
      <div class="ai-strip">
        <div v-for="item in aiCards" :key="item.label" class="ai-stat">
          <div class="ai-value">{{ item.value }}</div>
          <div class="ai-label">{{ item.label }}</div>
        </div>
      </div>
      <div class="ai-note">
        数据来源：AI 服务每次会话结束写入 ai_usage 表（仅统计真实登录用户会话）；
        响应时间 = 会话从请求到流结束的平均耗时（含工具调用与 RAG 检索）
      </div>
    </div>

    <!-- AI 会话明细抽屉（trace 下钻）：概览卡点击打开，统计条与卡片同源同口径 -->
    <AiMonitorDrawer v-model="aiDrawerVisible" :ai-stats="aiStats" />
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Bell,
  Calendar,
  CircleCheck,
  Cpu,
  Refresh,
  School,
  Tools,
  User
} from '@element-plus/icons-vue'
import * as echarts from 'echarts/core'
import { BarChart, LineChart, PieChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { getStatsOverview, getAiStats } from '@/api/stats'
import { getAdminBookings, approveBooking, rejectBooking } from '@/api/booking'
import AiMonitorDrawer from '@/components/AiMonitorDrawer.vue'

// ECharts 按需注册（tree-shaking）：只用三种图 + 三件套，不打进整库
echarts.use([LineChart, PieChart, BarChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const router = useRouter()

const loading = ref(false)
const overview = ref(null)
const aiStats = ref(null)
const pendingList = ref([])
const lastUpdated = ref('')
const trendDays = ref(7)
/** AI 会话明细抽屉开关（AiMonitorDrawer，AI 概览卡点击打开） */
const aiDrawerVisible = ref(false)

const trendRef = ref(null)
const statusRef = ref(null)
const labTopRef = ref(null)
const charts = []

/** 五态文案/颜色：与 bookingadmin.vue 的 STATUS_MAP 保持同一份口径 */
const STATUS_MAP = {
  0: { text: '已取消', color: '#909399' },
  1: { text: '待审核', color: '#E6A23C' },
  2: { text: '已通过', color: '#67C23A' },
  3: { text: '已拒绝', color: '#F56C6C' },
  4: { text: '已过期', color: '#C0C4CC' }
}

/** 本机时区的今天（YYYY-MM-DD）——"今日新增预约"卡片跳转的筛选参数。
 *  手动拼而不是 toISOString（那是 UTC，东八区早上 8 点前会差一天） */
function todayStr() {
  const d = new Date()
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

/** 五个 KPI 卡片：数字 + 跳转目标。route/query 与路由表一一对应，
 *  今日/待审核带筛选参数，管理页 onMounted 读 query 自动筛选 */
const kpiCards = computed(() => [
  { label: '实验室总数', value: overview.value?.labs ?? '-', icon: School, bg: '#ecf5ff', color: '#409EFF', route: '/manager/lab' },
  { label: '设备总数', value: overview.value?.equipment ?? '-', icon: Cpu, bg: '#f0f9eb', color: '#67C23A', route: '/manager/equ' },
  { label: '用户总数', value: overview.value?.users ?? '-', icon: User, bg: '#fdf6ec', color: '#E6A23C', route: '/manager/user' },
  { label: '今日新增预约', value: overview.value?.today_bookings ?? '-', icon: Calendar, bg: '#f4f4f5', color: '#606266', route: '/manager/bookingadmin', query: { date: todayStr() } },
  { label: '待审核', value: overview.value?.pending_bookings ?? '-', icon: Bell, bg: '#fef0f0', color: '#F56C6C', route: '/manager/bookingadmin', query: { status: '1' } },
  // ㉕ 待处理报修 = 待受理（status 0）的报修单；跳报修管理页并自动筛选
  { label: '待处理报修', value: overview.value?.pending_repairs ?? '-', icon: Tools, bg: '#fdf3ec', color: '#E67E22', route: '/manager/repairadmin', query: { status: '0' } }
])

/** KPI 卡片跳转：query 为空的直接进管理页；带 query 的（今日/待审核）带筛选参数 */
function goKpi(card) {
  router.push({ path: card.route, query: card.query || {} })
}

/** 平均响应时间格式化：<1s 显示毫秒，1~10s 两位小数秒，>=10s 一位小数秒 */
function fmtMs(ms) {
  if (ms <= 0) return '—'
  if (ms < 1000) return `${Math.round(ms)} ms`
  if (ms < 10_000) return `${(ms / 1000).toFixed(2)} s`
  return `${(ms / 1000).toFixed(1)} s`
}

/** AI 运行概览四指标（⑳.5）：全部来自真实聚合数据。
 *  成功率 = tool_success/(tool_success+tool_fail)；一次工具都没调（0/0）时
 *  展示 "—" 而不是 100%——0 除以 0 不能假装成满分 */
const aiCards = computed(() => {
  const s = aiStats.value
  if (!s) return []
  const success = s.tool_success ?? 0
  const fail = s.tool_fail ?? 0
  const totalTools = success + fail
  return [
    { label: '会话数', value: (s.sessions ?? 0).toLocaleString() },
    { label: 'Token', value: ((s.prompt_tokens ?? 0) + (s.completion_tokens ?? 0)).toLocaleString() },
    {
      label: '工具调用成功率',
      value: totalTools === 0 ? '—' : `${((success / totalTools) * 100).toFixed(1)}%`
    },
    { label: '平均响应时间', value: fmtMs(s.avg_response_ms ?? 0) }
  ]
})

const hasLabTop = computed(() => (overview.value?.lab_top || []).length > 0)

/** 初始化或更新一个图：图表实例缓存起来，resize/销毁统一处理 */
function renderChart(el, option) {
  if (!el) return
  let chart = echarts.getInstanceByDom(el)
  if (!chart) {
    chart = echarts.init(el)
    charts.push(chart)
  }
  chart.setOption(option)
}

/** ⑳.5 三张图的 tooltip 统一策略：confine 限制在容器内 + appendToBody
 *  提升到 body 层（不再被图例/相邻卡片裁切或压住）。环形图的图例在底部，
 *  hover 下半圆时提示框固定出现在光标上方（position: 'top'），
 *  彻底避开"提示框盖住图例"的老问题 */
function tooltipBase(extra = {}) {
  return { confine: true, appendToBody: true, ...extra }
}

async function renderAll() {
  // nextTick 关键：labTop 的 div 在 v-if="hasLabTop" 后面，overview 赋值后
  // 立刻同步调 renderAll 时它还没插进 DOM、labTopRef 还是 null（图表静默
  // 跳过=永远不渲染）。等一拍 DOM 更新再拿 ref
  await nextTick()
  if (!overview.value) return
  // 趋势：折线 + 淡蓝面积。7 天逐日显示全部标签；30 天让 ECharts 自动抽稀
  // （MM-DD 30 个全挤出来会糊成一团）
  renderChart(trendRef.value, {
    tooltip: tooltipBase({
      trigger: 'axis',
      formatter: (params) => {
        const p = params[0]
        return `${p.axisValue}<br/>预约量：${p.value} 单`
      }
    }),
    grid: { left: 40, right: 20, top: 30, bottom: 30 },
    xAxis: {
      type: 'category',
      data: overview.value.trend.map(p => p.date.slice(5)),
      boundaryGap: false,
      axisLabel: { interval: trendDays.value === 30 ? 'auto' : 0 }
    },
    yAxis: { type: 'value', minInterval: 1 },
    series: [{
      name: '预约量',
      type: 'line',
      smooth: true,
      symbolSize: 7,
      data: overview.value.trend.map(p => p.count),
      itemStyle: { color: '#409EFF' },
      areaStyle: { color: 'rgba(64, 158, 255, 0.12)' }
    }]
  })
  // 状态分布：环形图，颜色与列表页 tag 一致
  renderChart(statusRef.value, {
    tooltip: tooltipBase({ trigger: 'item', position: 'top', formatter: '{b}: {c} 单（{d}%）' }),
    legend: { bottom: 0 },
    series: [{
      name: '预约状态',
      type: 'pie',
      radius: ['42%', '68%'],
      center: ['50%', '44%'],
      label: { show: false },
      data: overview.value.status_dist.map(p => ({
        name: STATUS_MAP[p.status]?.text || `状态${p.status}`,
        value: p.count,
        itemStyle: { color: STATUS_MAP[p.status]?.color || '#909399' }
      }))
    }]
  })
  // 热度 TOP5：横向柱状，y 轴倒序让第一名在最上面
  if (hasLabTop.value) {
    renderChart(labTopRef.value, {
      tooltip: tooltipBase({ trigger: 'axis', axisPointer: { type: 'shadow' } }),
      grid: { left: 130, right: 40, top: 10, bottom: 30 },
      xAxis: { type: 'value', minInterval: 1 },
      yAxis: {
        type: 'category',
        inverse: true,
        data: overview.value.lab_top.map(p => p.lab_name)
      },
      series: [{
        type: 'bar',
        data: overview.value.lab_top.map(p => p.count),
        barMaxWidth: 20,
        itemStyle: { color: '#409EFF', borderRadius: [0, 4, 4, 0] }
      }]
    })
  }
}

let lastFetchedAt = 0

async function refreshAll() {
  loading.value = true
  try {
    // 三个请求并发：看板总览（趋势窗口随 7/30 切换）/ AI 面板 / 待审核前 5 条
    const [ov, ai, pending] = await Promise.all([
      getStatsOverview({ days: trendDays.value }),
      getAiStats(),
      getAdminBookings({ page: 1, page_size: 5, status: 1 })
    ])
    overview.value = ov.data
    aiStats.value = ai.data
    pendingList.value = pending.data.items || []
    renderAll()
    lastUpdated.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
    lastFetchedAt = Date.now()
  } finally {
    loading.value = false
  }
}

/** 切回本标签页时补一次刷新：用户在别的标签页/别的账号下了单，切回来不用
 *  干等 60 秒定时器。5 秒防抖兜住 focus 和 visibilitychange 连发（切标签
 *  两个事件都会触发，只刷一次） */
function handleVisibility() {
  if (document.visibilityState === 'visible' && Date.now() - lastFetchedAt > 5000) {
    refreshAll()
  }
}

async function handleApprove(row) {
  try {
    await ElMessageBox.confirm(
      `通过 ${row.user_name} 预约「${row.lab_name}」${row.book_date} ${row.start_time}-${row.end_time}？`,
      '审核通过',
      { confirmButtonText: '通过', cancelButtonText: '取消', type: 'warning' }
    )
  } catch {
    return // 用户取消
  }
  await approveBooking(row.id)
  ElMessage.success('已通过')
  refreshAll()
}

async function handleReject(row) {
  try {
    await ElMessageBox.confirm(
      `拒绝 ${row.user_name} 预约「${row.lab_name}」${row.book_date} ${row.start_time}-${row.end_time}？`,
      '审核拒绝',
      { confirmButtonText: '拒绝', cancelButtonText: '取消', type: 'warning' }
    )
  } catch {
    return
  }
  await rejectBooking(row.id)
  ElMessage.success('已拒绝')
  refreshAll()
}

/** 图表跟着窗口缩放 */
function handleResize() {
  charts.forEach(c => c.resize())
}

// 刷新三通道：进页面拉一次 → 每 60 秒静默轮询 → 切回标签页/点按钮手动补。
// 为什么轮询而不是 WebSocket 推送：看板数据量小、非实时敏感（审核流水的
// 实时性由审核页承担），轮询最简且无需维护连接（面试点：按需选型）
let timer = null
onMounted(() => {
  refreshAll()
  window.addEventListener('focus', handleVisibility)
  document.addEventListener('visibilitychange', handleVisibility)
  window.addEventListener('resize', handleResize)
  timer = setInterval(refreshAll, 60_000)
})

onBeforeUnmount(() => {
  window.removeEventListener('focus', handleVisibility)
  document.removeEventListener('visibilitychange', handleVisibility)
  window.removeEventListener('resize', handleResize)
  if (timer) clearInterval(timer)
  charts.forEach(c => c.dispose())
})
</script>

<style scoped>
.kpi-row {
  display: flex;
  gap: 20px;
  margin-bottom: 24px;
  flex-wrap: wrap;
}
.kpi-card {
  flex: 1;
  min-width: 180px;
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 20px 24px;
  background-color: #fafafa;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  box-sizing: border-box;
}
/* ⑳.5 可点击卡片：手型 + 0.2s 过渡上浮 3px + 阴影加深。
   用 transform 而不是改 margin/top——只触发合成层，不引起重排 */
.kpi-card--link {
  cursor: pointer;
  transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
}
.kpi-card--link:hover {
  transform: translateY(-3px);
  box-shadow: 0 6px 16px rgba(64, 158, 255, 0.14);
  border-color: #c6e2ff;
}
.kpi-card--link:focus-visible {
  outline: 2px solid #409eff;
  outline-offset: 2px;
}
.kpi-icon {
  width: 48px;
  height: 48px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.kpi-value {
  font-size: 26px;
  font-weight: bold;
  color: #303133;
  line-height: 1.2;
}
.kpi-label {
  font-size: 13px;
  color: #909399;
  margin-top: 4px;
}
.updated-at {
  margin-left: auto;
  margin-right: 12px;
  font-size: 12px;
  color: #909399;
}
.chart-card {
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  padding: 20px 24px;
  background-color: #fff;
  height: 100%;
  box-sizing: border-box;
}
/* AI 概览卡可点（trace 下钻入口）：hover 效果与 .kpi-card--link 同款
   （transform 只触发合成层，不引起重排） */
.chart-card--link {
  cursor: pointer;
  transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
}
.chart-card--link:hover {
  transform: translateY(-3px);
  box-shadow: 0 6px 16px rgba(64, 158, 255, 0.14);
  border-color: #c6e2ff;
}
.chart-card--link:focus-visible {
  outline: 2px solid #409eff;
  outline-offset: 2px;
}
.ai-monitor-hint {
  font-size: 12px;
  color: #a8abb2;
  flex-shrink: 0;
}
.chart-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}
.chart-title {
  font-size: 15px;
  font-weight: bold;
  color: #303133;
  margin-bottom: 16px;
}
.chart-title-row .chart-title {
  margin-bottom: 0;
}
/* 图表容器：min-width 0 防 flex 子项撑破卡片（窄屏下 el-col 收缩时
   canvas 跟着 resize，容器自身不能被内容顶开） */
.chart-box {
  width: 100%;
  min-width: 0;
}
/* 待审核空态：一行紧凑提示，替代 el-table 自带的"暂无数据"大块留白 */
.pending-empty {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 18px 12px;
  color: #909399;
  font-size: 13px;
  background-color: #fafafa;
  border: 1px dashed #e4e7ed;
  border-radius: 6px;
}
.pending-empty .el-icon {
  color: #67c23a;
}
.pending-empty-tip {
  margin-left: auto;
  font-size: 12px;
  color: #c0c4cc;
}
.ai-strip {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  row-gap: 12px;
}
.ai-stat {
  padding: 0 32px;
  border-left: 1px solid #ebeef5;
}
.ai-stat:first-child {
  padding-left: 0;
  border-left: none;
}
.ai-value {
  font-size: 20px;
  font-weight: bold;
  color: #409eff;
  line-height: 1.3;
}
.ai-label {
  font-size: 12px;
  color: #909399;
  margin-top: 2px;
}
.ai-note {
  margin-top: 14px;
  font-size: 12px;
  color: #909399;
}
</style>

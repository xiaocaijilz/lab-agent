<template>
  <!-- ⑮ 管理员首页看板：白卡片整体风格与其它管理页一致。
       排版原则：区块间 24px、卡片内 20px+ 的呼吸感，AI 面板用轻量横条
       （辅助信息不抢 KPI/图表的主视觉权重） -->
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

    <!-- KPI 卡片行：五个核心数字，用 flex 均分（el-col 24 格除不尽 5） -->
    <div style="display: flex; gap: 20px; margin-bottom: 24px">
      <div v-for="card in kpiCards" :key="card.label" class="kpi-card">
        <div class="kpi-icon" :style="{ backgroundColor: card.bg, color: card.color }">
          <el-icon :size="24"><component :is="card.icon" /></el-icon>
        </div>
        <div>
          <div class="kpi-value">{{ card.value }}</div>
          <div class="kpi-label">{{ card.label }}</div>
        </div>
      </div>
    </div>

    <!-- 趋势 + 状态分布 -->
    <el-row :gutter="24" style="margin-bottom: 24px">
      <el-col :span="14">
        <div class="chart-card">
          <div class="chart-title">近 7 天预约趋势</div>
          <div ref="trendRef" style="height: 260px"></div>
        </div>
      </el-col>
      <el-col :span="10">
        <div class="chart-card">
          <div class="chart-title">预约状态分布</div>
          <div ref="statusRef" style="height: 260px"></div>
        </div>
      </el-col>
    </el-row>

    <!-- 实验室热度 + 待审核快捷列表 -->
    <el-row :gutter="24" style="margin-bottom: 24px">
      <el-col :span="10">
        <div class="chart-card">
          <div class="chart-title">实验室热度 TOP5（近 30 天）</div>
          <div v-if="hasLabTop" ref="labTopRef" style="height: 300px"></div>
          <el-empty v-else description="近 30 天暂无预约数据" :image-size="60" />
        </div>
      </el-col>
      <el-col :span="14">
        <div class="chart-card">
          <div class="chart-title">
            待审核预约
            <el-button
              text
              type="primary"
              size="small"
              style="margin-left: 8px"
              @click="$router.push('/manager/bookingadmin')"
            >去审核页 ›</el-button>
          </div>
          <el-table :data="pendingList" size="small" style="width: 100%" :show-header="true">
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
          <!-- 空态交给 el-table 自带的"暂无数据"，不再叠一个 el-empty -->
        </div>
      </el-col>
    </el-row>

    <!-- AI 面板：全栈+AI 的差异化模块，数据来自 Python AI 服务写入的 ai_usage 表 -->
    <div class="chart-card">
      <div class="chart-title">AI 助手用量（近 7 天）</div>
      <div class="ai-strip">
        <div v-for="item in aiCards" :key="item.label" class="ai-stat">
          <div class="ai-value">{{ item.value }}</div>
          <div class="ai-label">{{ item.label }}</div>
        </div>
      </div>
      <div class="ai-note">
        数据来源：AI 服务每次会话结束写入 ai_usage 表；成本按 DeepSeek 非高峰价
        （$0.22/$0.66 每 1M token）估算，仅统计真实登录用户会话
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Bell,
  Calendar,
  Cpu,
  Refresh,
  School,
  User
} from '@element-plus/icons-vue'
import * as echarts from 'echarts/core'
import { BarChart, LineChart, PieChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { getStatsOverview, getAiStats } from '@/api/stats'
import { getAdminBookings, approveBooking, rejectBooking } from '@/api/booking'

// ECharts 按需注册（tree-shaking）：只用三种图 + 三件套，不打进整库
echarts.use([LineChart, PieChart, BarChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const loading = ref(false)
const overview = ref(null)
const aiStats = ref(null)
const pendingList = ref([])
const lastUpdated = ref('')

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

const kpiCards = computed(() => [
  { label: '实验室总数', value: overview.value?.labs ?? '-', icon: School, bg: '#ecf5ff', color: '#409EFF' },
  { label: '设备总数', value: overview.value?.equipment ?? '-', icon: Cpu, bg: '#f0f9eb', color: '#67C23A' },
  { label: '用户总数', value: overview.value?.users ?? '-', icon: User, bg: '#fdf6ec', color: '#E6A23C' },
  { label: '今日新增预约', value: overview.value?.today_bookings ?? '-', icon: Calendar, bg: '#f4f4f5', color: '#606266' },
  { label: '待审核', value: overview.value?.pending_bookings ?? '-', icon: Bell, bg: '#fef0f0', color: '#F56C6C' }
])

const aiCards = computed(() => {
  const s = aiStats.value
  if (!s) return []
  const cost = s.cost_yuan ?? 0
  return [
    { label: '会话数', value: s.sessions ?? 0 },
    { label: 'Prompt tokens', value: (s.prompt_tokens ?? 0).toLocaleString() },
    { label: 'Completion tokens', value: (s.completion_tokens ?? 0).toLocaleString() },
    { label: '预估成本', value: `¥${cost < 0.01 ? cost.toFixed(4) : cost.toFixed(2)}` },
    { label: '平均工具轮数', value: (s.avg_rounds ?? 0).toFixed(1) },
    { label: 'RAG 命中条数', value: s.rag_hits ?? 0 }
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

async function renderAll() {
  // nextTick 关键：labTop 的 div 在 v-if="hasLabTop" 后面，overview 赋值后
  // 立刻同步调 renderAll 时它还没插进 DOM、labTopRef 还是 null（图表静默
  // 跳过=永远不渲染）。等一拍 DOM 更新再拿 ref
  await nextTick()
  if (!overview.value) return
  // 趋势：折线 + 淡蓝面积，x 轴只显示 MM-DD
  renderChart(trendRef.value, {
    tooltip: { trigger: 'axis' },
    grid: { left: 40, right: 20, top: 30, bottom: 30 },
    xAxis: {
      type: 'category',
      data: overview.value.trend.map(p => p.date.slice(5)),
      boundaryGap: false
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
    tooltip: { trigger: 'item', formatter: '{b}: {c} 单（{d}%）' },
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
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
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
    // 三个请求并发：看板总览 / AI 面板 / 待审核前 5 条（Promise.all 一起飞）
    const [ov, ai, pending] = await Promise.all([
      getStatsOverview(),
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
.kpi-card {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 20px 24px;
  background-color: #fafafa;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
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
.chart-title {
  font-size: 15px;
  font-weight: bold;
  color: #303133;
  margin-bottom: 16px;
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

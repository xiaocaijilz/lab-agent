<template>
  <!-- AI 会话 trace 下钻抽屉（轻量可观测性）：管理员点首页"AI 运行概览"卡打开。
       list 视图 = 近 7 天会话明细分页（口径与概览卡聚合严格一致）；
       detail 视图 = 单会话五层链路时间线（Java 代理 → Python AI → DeepSeek LLM →
       Java 工具接口 → 账本），按 ai_usage.trace_id 去两侧日志 grep 还原。
       优雅降级：改造前存量会话（no_trace_id）/ 日志截断（log_not_found）
       只提示不报错——可观测性绝不能拖垮看板主流程 -->
  <el-drawer
    v-model="visible"
    size="860px"
    :with-header="false"
    destroy-on-close
    @closed="view = 'list'"
  >
    <!-- 自定义头部：详情视图左侧放返回按钮（关闭后状态机归位 list） -->
    <div class="aim-header">
      <el-button v-if="view === 'detail'" text type="primary" @click="backToList">
        <el-icon style="margin-right: 4px"><Back /></el-icon>返回列表
      </el-button>
      <span class="aim-title">
        {{ view === 'list' ? 'AI 会话明细（近 7 天）' : `会话 #${trace?.session?.id ?? ''} · trace ${trace?.session?.trace_id ?? '—'}` }}
      </span>
      <el-button
        v-if="view === 'list'"
        :icon="Refresh"
        :loading="listLoading"
        text
        @click="fetchList"
      >刷新</el-button>
    </div>

    <!-- ==================== 列表视图 ==================== -->
    <div v-if="view === 'list'" v-loading="listLoading" ref="bodyRef">
      <!-- 统计条：与概览卡同源同口径（会话数/Token/成功率/平均响应时间四值
           与卡片的格式化逻辑一致），另补成本合计 -->
      <div class="aim-strip">
        <div v-for="item in stripItems" :key="item.label" class="aim-stat">
          <div class="aim-value">{{ item.value }}</div>
          <div class="aim-label">{{ item.label }}</div>
        </div>
      </div>

      <el-table
        :data="sessions"
        size="small"
        style="width: 100%"
        @row-click="openTrace"
        :row-class-name="() => 'aim-row'"
      >
        <el-table-column prop="id" label="ID" width="70" align="center" />
        <el-table-column label="用户" min-width="130" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.user_name || '—' }}
            <span class="aim-account">{{ row.user_account ? `@${row.user_account}` : '' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="时间" width="150" align="center">
          <template #default="{ row }">{{ formatTime(row.create_time) }}</template>
        </el-table-column>
        <el-table-column label="Token" width="100" align="center">
          <template #default="{ row }">
            {{ ((row.prompt_tokens ?? 0) + (row.completion_tokens ?? 0)).toLocaleString() }}
          </template>
        </el-table-column>
        <el-table-column label="成本" width="110" align="center">
          <template #default="{ row }">
            <span class="aim-cost">{{ fmtCost(row.cost_usd) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="工具成败" width="90" align="center">
          <template #default="{ row }">
            <span class="aim-tool-ok">{{ row.tool_success ?? 0 }}</span> /
            <span class="aim-tool-fail">{{ row.tool_fail ?? 0 }}</span>
          </template>
        </el-table-column>
        <el-table-column label="耗时" width="90" align="center">
          <template #default="{ row }">{{ fmtMs(row.response_ms ?? 0) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.finished === 1" type="success" size="small">正常</el-tag>
            <el-tag v-else type="info" size="small">中断</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="trace_id" min-width="110" align="center">
          <template #default="{ row }">
            <span v-if="row.trace_id" class="aim-trace">{{ row.trace_id }}</span>
            <span v-else style="color: #c0c4cc">—</span>
          </template>
        </el-table-column>
      </el-table>

      <div class="aim-pager">
        <el-pagination
          v-model:current-page="page"
          layout="total, prev, pager, next"
          :total="total"
          :page-size="pageSize"
          @current-change="fetchList"
        />
      </div>
      <div class="aim-tip">点击行查看该会话的五层调用链路（Java 代理 → Python AI → DeepSeek LLM → Java 工具接口 → 账本）</div>
    </div>

    <!-- ==================== 详情视图 ==================== -->
    <div v-else v-loading="detailLoading" ref="bodyRef">
      <!-- 降级提示：链路丢失/无链路时明确告知原因，不静默 -->
      <el-alert
        v-if="trace?.degraded_reason"
        :title="DEGRADED_MAP[trace.degraded_reason]?.title"
        :description="DEGRADED_MAP[trace.degraded_reason]?.desc"
        type="warning"
        :closable="false"
        show-icon
        style="margin-bottom: 16px"
      />

      <!-- 会话指标卡：DB 汇总 + 账本分段耗时（账本行解析不到时隐藏分段） -->
      <div class="aim-detail-card">
        <div class="aim-detail-grid">
          <div class="aim-detail-item">
            <div class="aim-detail-value">{{ fmtTokens(trace?.session?.prompt_tokens) }}</div>
            <div class="aim-detail-label">Prompt tokens</div>
          </div>
          <div class="aim-detail-item">
            <div class="aim-detail-value">{{ fmtTokens(trace?.session?.completion_tokens) }}</div>
            <div class="aim-detail-label">Completion tokens</div>
          </div>
          <div class="aim-detail-item">
            <div class="aim-detail-value">{{ trace?.metrics?.calls ?? '—' }}</div>
            <div class="aim-detail-label">LLM 调用次数</div>
          </div>
          <div class="aim-detail-item">
            <div class="aim-detail-value">{{ trace?.metrics?.rounds ?? trace?.session?.tool_rounds ?? '—' }}</div>
            <div class="aim-detail-label">工具轮数</div>
          </div>
          <div class="aim-detail-item">
            <div class="aim-detail-value">{{ trace?.metrics?.hits ?? trace?.session?.rag_hits ?? '—' }}</div>
            <div class="aim-detail-label">RAG 命中</div>
          </div>
          <div class="aim-detail-item">
            <div class="aim-detail-value">{{ fmtCost(trace?.session?.cost_usd) }}</div>
            <div class="aim-detail-label">估算成本（$）</div>
          </div>
        </div>
        <!-- 分段耗时：来自 Python 账本行（usage 汇总），RAG/工具/LLM 三段加总 ≈ 总耗时 -->
        <div v-if="trace?.metrics" class="aim-phases">
          <span class="aim-phase">总耗时 {{ fmtMs(trace.metrics.ms) }}</span>
          <span class="aim-phase">RAG {{ fmtMs(trace.metrics.rag_ms) }}</span>
          <span class="aim-phase">工具 {{ fmtMs(trace.metrics.tool_ms) }}</span>
          <span class="aim-phase">LLM {{ fmtMs(trace.metrics.llm_ms) }}</span>
        </div>
        <div v-if="trace?.metrics?.question" class="aim-qa">
          <div class="aim-qa-label">用户提问</div>
          <div class="aim-qa-text">{{ trace.metrics.question }}</div>
        </div>
        <div v-if="trace?.metrics?.answer" class="aim-qa">
          <div class="aim-qa-label">模型回答（前 120 字）</div>
          <div class="aim-qa-text">{{ trace.metrics.answer }}</div>
        </div>
      </div>

      <!-- 五层链路时间线：时间升序，层标签着色（与 repairdetail 时间线同款写法） -->
      <div v-if="trace?.logs?.length" class="aim-timeline-title">调用链路（{{ trace.logs.length }} 行）</div>
      <el-timeline v-if="trace?.logs?.length">
        <el-timeline-item
          v-for="(log, i) in trace.logs"
          :key="i"
          :timestamp="log.time || '—'"
          :type="LAYER_MAP[log.layer]?.type || 'info'"
          placement="top"
        >
          <div class="aim-log-title">
            <span class="aim-layer-tag" :style="{ backgroundColor: LAYER_MAP[log.layer]?.bg, color: LAYER_MAP[log.layer]?.color }">
              {{ LAYER_MAP[log.layer]?.text || log.layer }}
            </span>
            <span class="aim-log-source">{{ log.source === 'java' ? '[Java]' : '[Python]' }}</span>
          </div>
          <div class="aim-log-text">{{ log.text }}</div>
        </el-timeline-item>
      </el-timeline>

      <!-- 原始日志行折叠：排障兜底（乱码/截断的原文也在这里） -->
      <el-collapse v-if="trace?.logs?.length" style="margin-top: 16px">
        <el-collapse-item title="原始日志行（排障用）" name="raw">
          <pre class="aim-raw">{{ rawLogs }}</pre>
        </el-collapse-item>
      </el-collapse>
    </div>
  </el-drawer>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { Back, Refresh } from '@element-plus/icons-vue'
import { getAiSessions, getAiTrace } from '@/api/stats'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  /** 首页 AI 概览卡的聚合数据（/api/stats/ai），统计条与卡片保持同口径 */
  aiStats: { type: Object, default: null }
})
const emit = defineEmits(['update:modelValue'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v)
})

/** 状态机：list = 会话分页列表；detail = 单会话 trace 详情（抽屉内切换，不建路由） */
const view = ref('list')
const bodyRef = ref(null)
const listLoading = ref(false)
const detailLoading = ref(false)
const sessions = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const trace = ref(null)

const LAYER_MAP = {
  java: { text: 'Java 代理', type: 'primary', bg: '#ecf5ff', color: '#409EFF' },
  python: { text: 'Python AI', type: 'info', bg: '#f4f4f5', color: '#909399' },
  llm: { text: 'DeepSeek LLM', type: 'warning', bg: '#fef0f0', color: '#E6A23C' },
  tool: { text: 'Java 工具接口', type: 'primary', bg: '#f0f9eb', color: '#67C23A' },
  ledger: { text: '账本', type: 'success', bg: '#fdf6ec', color: '#b88230' },
  other: { text: '其他', type: 'info', bg: '#f4f4f5', color: '#909399' }
}

const DEGRADED_MAP = {
  no_trace_id: {
    title: '该会话无 trace_id（改造前存量数据）',
    desc: '会话产生于链路改造之前，未记录 trace_id，无法关联日志。会话指标仍可查看。'
  },
  log_not_found: {
    title: '日志中未找到该 trace 的链路行',
    desc: '服务重启导致日志截断，或日志已轮转。会话指标仍可查看。'
  }
}

/** 每次打开重置到第 1 页拉最新（会话列表实时性优先，关闭后状态机归位） */
watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      view.value = 'list'
      page.value = 1
      fetchList()
    }
  }
)

/** 视图切换后滚动回顶部（抽屉 body 保留上次滚动位置，不归位会停在半截） */
watch(view, async () => {
  await nextTick()
  if (bodyRef.value) bodyRef.value.scrollTop = 0
})

async function fetchList() {
  listLoading.value = true
  try {
    const res = await getAiSessions({ page: page.value, page_size: pageSize })
    sessions.value = res.data.items || []
    total.value = res.data.total || 0
  } finally {
    listLoading.value = false
  }
}

async function openTrace(row) {
  view.value = 'detail'
  detailLoading.value = true
  trace.value = null
  try {
    const res = await getAiTrace(row.id)
    trace.value = res.data
  } finally {
    detailLoading.value = false
  }
}

/** 返回列表不重拉：页码与数据都还在（省一次请求，也保住用户的位置） */
function backToList() {
  view.value = 'list'
}

/** 统计条：前四值与概览卡严格同口径（格式化逻辑一致），补成本合计一项 */
const stripItems = computed(() => {
  const s = props.aiStats
  if (!s) return []
  const success = s.tool_success ?? 0
  const fail = s.tool_fail ?? 0
  const totalTools = success + fail
  return [
    { label: '会话数', value: (s.sessions ?? 0).toLocaleString() },
    { label: 'Token', value: ((s.prompt_tokens ?? 0) + (s.completion_tokens ?? 0)).toLocaleString() },
    { label: '估算成本', value: `$${(s.cost_yuan ?? 0).toFixed(4)}` },
    {
      label: '工具调用成功率',
      value: totalTools === 0 ? '—' : `${((success / totalTools) * 100).toFixed(1)}%`
    },
    { label: '平均响应时间', value: fmtMs(s.avg_response_ms ?? 0) }
  ]
})

const rawLogs = computed(() => (trace.value?.logs || []).map(l => l.raw).join('\n'))

/** 平均耗时格式化（看板同款，项目惯例本地复制不引库）：<1s 毫秒，<10s 两位小数秒 */
function fmtMs(ms) {
  if (ms == null || ms <= 0) return '—'
  if (ms < 1000) return `${Math.round(ms)} ms`
  if (ms < 10_000) return `${(ms / 1000).toFixed(2)} s`
  return `${(ms / 1000).toFixed(1)} s`
}

/** 成本格式化：单会话金额极小（毫美元级），<0.01 给 5 位小数防四舍五入成 $0.00 */
function fmtCost(usd) {
  if (usd == null) return '—'
  if (usd > 0 && usd < 0.01) return `$${usd.toFixed(5)}`
  return `$${usd.toFixed(4)}`
}

function fmtTokens(n) {
  return n == null ? '—' : Number(n).toLocaleString()
}

/** create_time（"2026-11-14T16:44:24"）→ "11-14 16:44"（列表列宽优先，不带秒） */
function formatTime(t) {
  if (!t) return '—'
  return t.replace('T', ' ').slice(5, 16)
}
</script>

<style scoped>
.aim-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 0 20px;
}
.aim-title {
  font-size: 17px;
  font-weight: bold;
  color: #303133;
}
.aim-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 0;
  padding: 14px 16px;
  background-color: #fafafa;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  margin-bottom: 16px;
}
.aim-stat {
  padding: 0 24px;
  border-left: 1px solid #ebeef5;
}
.aim-stat:first-child {
  padding-left: 0;
  border-left: none;
}
.aim-value {
  font-size: 18px;
  font-weight: bold;
  color: #409eff;
  line-height: 1.3;
}
.aim-label {
  font-size: 12px;
  color: #909399;
  margin-top: 2px;
}
.aim-account {
  font-size: 12px;
  color: #909399;
}
.aim-cost {
  font-family: Consolas, Monaco, monospace;
  font-size: 12px;
}
.aim-tool-ok {
  color: #67c23a;
  font-weight: bold;
}
.aim-tool-fail {
  color: #f56c6c;
  font-weight: bold;
}
.aim-trace {
  font-family: Consolas, Monaco, monospace;
  font-size: 12px;
  color: #606266;
}
/* 行可点：hover 高亮 + 手型，与审核列表交互惯例一致 */
.aim-row {
  cursor: pointer;
}
.aim-pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
.aim-tip {
  margin-top: 8px;
  font-size: 12px;
  color: #c0c4cc;
}
.aim-detail-card {
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  padding: 16px;
  margin-bottom: 24px;
}
.aim-detail-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 24px;
}
.aim-detail-item {
  min-width: 100px;
}
.aim-detail-value {
  font-size: 20px;
  font-weight: bold;
  color: #303133;
}
.aim-detail-label {
  font-size: 12px;
  color: #909399;
  margin-top: 2px;
}
.aim-phases {
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px dashed #e4e7ed;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.aim-phase {
  font-size: 12px;
  color: #606266;
  background-color: #f5f7fa;
  border-radius: 4px;
  padding: 4px 10px;
}
.aim-qa {
  margin-top: 12px;
}
.aim-qa-label {
  font-size: 12px;
  color: #909399;
  margin-bottom: 4px;
}
.aim-qa-text {
  font-size: 13px;
  color: #303133;
  white-space: pre-wrap;
  line-height: 1.6;
}
.aim-timeline-title {
  font-size: 14px;
  font-weight: bold;
  color: #303133;
  margin-bottom: 12px;
}
.aim-log-title {
  display: flex;
  align-items: center;
  gap: 8px;
}
.aim-layer-tag {
  font-size: 12px;
  font-weight: bold;
  border-radius: 4px;
  padding: 2px 8px;
}
.aim-log-source {
  font-size: 12px;
  color: #909399;
}
.aim-log-text {
  margin-top: 6px;
  font-size: 12px;
  color: #606266;
  white-space: pre-wrap;
  word-break: break-all;
  line-height: 1.5;
}
.aim-raw {
  margin: 0;
  font-family: Consolas, Monaco, monospace;
  font-size: 11px;
  color: #606266;
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 400px;
  overflow: auto;
}
</style>

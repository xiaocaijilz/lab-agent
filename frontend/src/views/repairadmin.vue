<template>
  <!-- 整页白卡片：和设备列表管理页同一套样式（白底 + 灰边框 + 淡阴影） -->
  <div
    style="
      box-sizing: border-box;
      padding: 24px 32px 32px;
      background-color: #fff;
      border: 1px solid #e4e7ed;
      border-radius: 8px;
      box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
    "
  >
    <!-- 标题行：和其它页面同款（灰竖条 + 加粗标题 + 底部横线） -->
    <div
      style="
        display: flex;
        align-items: center;
        padding-bottom: 16px;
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
      <span style="font-size: 20px; font-weight: bold; color: #303133">设备报修管理</span>
    </div>

    <!-- ㉕ 四态统计卡：待受理/已受理/维修中/已完成（admin/summary 一次往返）。
         卡片可点击=按该状态筛选（当前选中卡片高亮描边） -->
    <div style="display: flex; gap: 12px; margin-bottom: 16px">
      <div
        v-for="card in statCards"
        :key="card.key"
        style="
          flex: 1;
          box-sizing: border-box;
          padding: 14px 16px;
          border-radius: 8px;
          cursor: pointer;
          background-color: #fafafa;
          border: 1px solid #e4e7ed;
        "
        :style="statusFilter === card.key ? 'border-color: #409eff; background-color: #ecf5ff' : ''"
        @click="clickStatCard(card.key)"
      >
        <div style="font-size: 24px; font-weight: bold; color: #303133">{{ card.value }}</div>
        <div style="font-size: 12px; color: #909399; margin-top: 4px">{{ card.label }}</div>
      </div>
    </div>

    <!-- 筛选栏：状态/优先级/实验室/关键词/日期（全部后端参数化查询，
         @change 立即刷新；status=0 是 falsy 值，用字符串 '0' 区分"未选"）。
         本页是管理员专属（菜单 v-if + 路由 requiresAdmin + 后端
         @RequireAdmin 三层拦截） -->
    <div style="display: flex; align-items: center; margin-bottom: 16px; flex-wrap: wrap; gap: 12px">
      <el-select
        v-model="statusFilter"
        placeholder="全部状态"
        clearable
        style="width: 130px"
        @change="handleSearch"
      >
        <el-option label="待受理" value="0" />
        <el-option label="已受理" value="1" />
        <el-option label="维修中" value="2" />
        <el-option label="已完成" value="3" />
        <el-option label="已驳回" value="4" />
      </el-select>
      <el-select
        v-model="priorityFilter"
        placeholder="全部优先级"
        clearable
        style="width: 130px"
        @change="handleSearch"
      >
        <el-option label="普通" value="0" />
        <el-option label="紧急" value="1" />
      </el-select>
      <el-select
        v-model="labFilter"
        placeholder="全部实验室"
        clearable
        style="width: 160px"
        @change="handleSearch"
      >
        <el-option v-for="lab in labOptions" :key="lab.id" :label="lab.name" :value="lab.id" />
      </el-select>
      <el-input
        v-model="keyword"
        placeholder="报修人姓名/账号/设备名"
        clearable
        style="width: 220px"
        @keyup.enter="handleSearch"
        @clear="handleSearch"
      />
      <el-date-picker
        v-model="dateFilter"
        type="date"
        value-format="YYYY-MM-DD"
        placeholder="按提交日期筛选"
        clearable
        style="width: 170px"
        @change="handleSearch"
      />
      <el-button type="primary" :icon="Search" @click="handleSearch">搜索</el-button>
      <el-button :icon="RefreshLeft" @click="handleReset">重置</el-button>
    </div>

    <!-- 报修单表格（v-loading 在请求期间盖转圈遮罩）。
         报修人/设备/实验室/负责人姓名是后端 join 查出的，直接显示即可 -->
    <el-table v-loading="loading" :data="list" style="width: 100%">
      <el-table-column prop="reporter_name" label="报修人" min-width="100" show-overflow-tooltip />
      <el-table-column prop="equipment_name" label="报修设备" min-width="140" show-overflow-tooltip />
      <el-table-column prop="lab_name" label="实验室" min-width="120" show-overflow-tooltip />
      <el-table-column prop="fault_type" label="故障类型" min-width="120" show-overflow-tooltip />
      <!-- 优先级：0=普通，1=紧急（紧急用 danger 红突出） -->
      <el-table-column label="优先级" width="80" align="center">
        <template #default="{ row }">
          <el-tag :type="row.priority === 1 ? 'danger' : 'info'" size="small">
            {{ row.priority === 1 ? '紧急' : '普通' }}
          </el-tag>
        </template>
      </el-table-column>
      <!-- 状态：五态（文案和 tag 颜色见 script 里的 STATUS_MAP，
           与学生端 myrepair.vue 保持同一份映射） -->
      <el-table-column label="状态" width="110" align="center">
        <template #default="{ row }">
          <el-tag
            :type="STATUS_MAP[row.status]?.type || 'info'"
            :effect="STATUS_MAP[row.status]?.effect || 'light'"
          >
            {{ STATUS_MAP[row.status]?.text || '未知' }}
          </el-tag>
          <!-- ㉗·续 追加待确认徽标：本单名下其他同学的待确认追加数（后端
               pending_appends 子查询，只主单有值）——提醒管理员去详情采纳/驳回 -->
          <el-badge
            v-if="(row.pending_appends ?? 0) > 0"
            :value="row.pending_appends"
            type="warning"
            class="append-badge"
          >
            <el-button link size="small" style="margin-left: 4px; padding: 0">追加</el-button>
          </el-badge>
        </template>
      </el-table-column>
      <el-table-column label="负责人" min-width="100" show-overflow-tooltip>
        <template #default="{ row }">{{ row.assignee_name || '—' }}</template>
      </el-table-column>
      <!-- 提交时间：后端 ISO 串 "2026-11-11T14:00:00" → "2026-11-11 14:00:00" -->
      <el-table-column label="提交时间" width="170">
        <template #default="{ row }">
          {{ formatTime(row.create_time) }}
        </template>
      </el-table-column>
      <!-- 操作：详情页统一处理（受理/驳回/分配/开始/进度/完成都在详情页） -->
      <el-table-column label="操作" width="100" align="center" fixed="right">
        <template #default="{ row }">
          <el-button type="primary" link :icon="View" @click="goDetail(row)">处理</el-button>
        </template>
      </el-table-column>
    </el-table>

    <!-- 分页：和其它列表页同款（v-model 双向绑定 + 两个 change 事件） -->
    <div style="display: flex; justify-content: flex-end; margin-top: 16px">
      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        :page-sizes="[10, 20, 50]"
        :total="total"
        layout="total, sizes, prev, pager, next"
        background
        @size-change="handleSizeChange"
        @current-change="handleCurrentChange"
      />
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { RefreshLeft, Search, View } from '@element-plus/icons-vue'
import { getAdminRepairs, getRepairSummary } from '@/api/repair'
import { getLabOptions } from '@/api/lab'

const route = useRoute()
const router = useRouter()

// 报修状态映射（和学生端 myrepair.vue 保持同一份文案/颜色，改的时候
// 两处一起改；语义见 backend equipment_repair.status 注释）：
// 0=待受理，1=已受理，2=维修中，3=已完成，4=已驳回，5=待确认追加，6=已并入
const STATUS_MAP = {
  0: { text: '待受理', type: 'warning' },
  1: { text: '已受理', type: 'primary' },
  2: { text: '维修中', type: 'info', effect: 'dark' },
  3: { text: '已完成', type: 'success' },
  4: { text: '已驳回', type: 'danger' },
  5: { text: '待确认追加', type: 'warning', effect: 'light' },
  6: { text: '已并入', type: 'info' }
}

// 列表三件套：当前页数据 / 总条数 / 加载状态
const list = ref([])
const total = ref(0)
const loading = ref(false)

// 查询条件：页码 / 每页条数 / 状态（'' = 不筛）/ 优先级（'' = 不筛）/
// 实验室（'' = 不筛）/ 关键词 / 日期（'' = 不筛）
const page = ref(1)
const pageSize = ref(10)
const statusFilter = ref('')
const priorityFilter = ref('')
const labFilter = ref('')
const keyword = ref('')
const dateFilter = ref('')

// 实验室下拉选项（筛选栏用，和 equ.vue 的 loadLabOptions 同款）
const labOptions = ref([])

// 四态统计（admin/summary）：卡片点击=按状态筛选
const summary = ref({ pending: 0, accepted: 0, in_progress: 0, completed: 0 })
const statCards = computed(() => [
  { key: '0', label: '待受理', value: summary.value.pending },
  { key: '1', label: '已受理', value: summary.value.accepted },
  { key: '2', label: '维修中', value: summary.value.in_progress },
  { key: '3', label: '已完成', value: summary.value.completed }
])

/** 点统计卡：再点一次同一个卡=取消筛选（toggle 语义），否则按该状态筛 */
function clickStatCard(key) {
  if (statusFilter.value === key) {
    statusFilter.value = ''
  } else {
    statusFilter.value = key
  }
  handleSearch()
}

/** 后端时间格式 "2026-11-11T14:00:00" → 页面显示 "2026-11-11 14:00:00" */
function formatTime(value) {
  return String(value || '')
    .slice(0, 19)
    .replace('T', ' ')
}

/** 拉列表：把当前查询条件发给后端（axios 不会把 undefined 拼进 query，
 *  后端收不到参数就按"不筛选"处理）。
 *  注意不能写 xxFilter.value || undefined：状态 0（待受理）是 falsy，
 *  会被 || 吞掉变成"不筛选"，必须显式判断空串（bookingadmin 同款注释） */
async function loadList() {
  loading.value = true
  try {
    const res = await getAdminRepairs({
      page: page.value,
      page_size: pageSize.value,
      status: statusFilter.value === '' ? undefined : Number(statusFilter.value),
      priority: priorityFilter.value === '' ? undefined : Number(priorityFilter.value),
      lab_id: labFilter.value === '' ? undefined : labFilter.value,
      keyword: keyword.value || undefined,
      date: dateFilter.value || undefined
    })
    list.value = res.data.items
    total.value = res.data.total
  } catch {
    // 失败（403/网络错误等）：响应拦截器已经统一弹过提示，这里只接住错误
  } finally {
    loading.value = false
  }
}

/** 拉四态统计卡（失败静默：统计卡显示 0 不拦列表主流程） */
async function loadSummary() {
  try {
    const res = await getRepairSummary()
    summary.value = res.data
  } catch {
    // 拦截器已弹提示；统计是辅助信息，失败不阻断
  }
}

/** 拉实验室下拉选项（筛选栏用，失败静默） */
async function loadLabOptions() {
  try {
    const res = await getLabOptions()
    labOptions.value = res.data || []
  } catch {
    // 拦截器已弹提示
  }
}

/** 跳详情页（路由带 id，详情页自己拉数据） */
function goDetail(row) {
  router.push(`/manager/repairdetail/${row.id}`)
}

/** 搜索：回到第一页再查（否则停在旧页码，可能查出来的是一页空白） */
function handleSearch() {
  page.value = 1
  loadList()
}

/** 重置：清空全部筛选 + 回到第一页，等价于"查全部" */
function handleReset() {
  statusFilter.value = ''
  priorityFilter.value = ''
  labFilter.value = ''
  keyword.value = ''
  dateFilter.value = ''
  page.value = 1
  loadList()
}

/** 每页条数变化：回到第一页再查（置 1 的时机说明见其它页同款函数） */
function handleSizeChange() {
  page.value = 1
  loadList()
}

/** 页码变化：v-model 已把 page 更新成新页码，直接按它拉数据即可 */
function handleCurrentChange() {
  loadList()
}

// 进页面：先消化 URL query（看板"待处理报修"卡片带 ?status=0）再拉数据
onMounted(() => {
  // 状态参数：必须是 0~4 的数字串（status 0 是合法值，不能用 || 兜底），
  // 其它值当没传（后端 @Min/@Max 会 400，提前挡掉避免一个坏链接弹报错）
  const qs = String(route.query.status ?? '')
  if (/^[0-4]$/.test(qs)) {
    statusFilter.value = qs
  }
  loadList()
  loadSummary()
  loadLabOptions()
})
</script>

<style scoped>
/* ㉗·续 状态列里的追加待确认徽标：sup 与"追加"文字并排不叠行 */
.append-badge {
  vertical-align: middle;
}
</style>

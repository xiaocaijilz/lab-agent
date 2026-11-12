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
      <span style="font-size: 20px; font-weight: bold; color: #303133">审核预约</span>
    </div>

    <!-- 筛选栏：状态下拉（equ.vue 按实验室筛选下拉同款，@change 立即刷新、
         clearable 清空=查全部）+ ⑳.5 新增按创建日期筛选（看板"今日新增预约"
         卡片跳转带 ?date=YYYY-MM-DD，进来自动筛当天；格式错误后端 400）。
         本页是管理员专属（菜单 v-if + 路由 requiresAdmin + 后端
         require_admin 三层拦截），学生的预约入口在实验室列表页 -->
    <div style="display: flex; align-items: center; margin-bottom: 16px">
      <el-select
        v-model="statusFilter"
        placeholder="按审核状态筛选"
        clearable
        style="width: 200px; margin-right: 12px"
        @change="handleSearch"
      >
        <!-- 选项顺序按需求：待审核/已取消/已拒绝/已通过，补一个"已过期"
             （时段结束仍未审核的单子会过期，也归管理员查看） -->
        <el-option label="待审核" :value="1" />
        <el-option label="已取消" :value="0" />
        <el-option label="已拒绝" :value="3" />
        <el-option label="已通过" :value="2" />
        <el-option label="已过期" :value="4" />
      </el-select>
      <el-date-picker
        v-model="dateFilter"
        type="date"
        value-format="YYYY-MM-DD"
        placeholder="按创建日期筛选"
        clearable
        style="width: 170px; margin-right: 12px"
        @change="handleSearch"
      />
      <el-button type="primary" :icon="Search" @click="handleSearch">搜索</el-button>
      <el-button :icon="RefreshLeft" @click="handleReset">重置</el-button>
      <!-- 批量操作：只对待审核行生效（勾选列也只允许勾待审核，见 isSelectable），
           未勾选时禁用；按钮右侧对齐 -->
      <el-button
        type="success"
        :icon="CircleCheck"
        :disabled="selectedRows.length === 0"
        style="margin-left: auto"
        @click="handleBatchApprove"
      >
        批量通过{{ selectedRows.length ? `（${selectedRows.length}）` : '' }}
      </el-button>
      <el-button
        type="danger"
        :icon="CircleClose"
        :disabled="selectedRows.length === 0"
        @click="handleBatchReject"
      >
        批量拒绝{{ selectedRows.length ? `（${selectedRows.length}）` : '' }}
      </el-button>
    </div>

    <!-- 全部预约表格（v-loading 在请求期间盖转圈遮罩）。
         预约人/实验室名/设备名是后端 join User/Lab/Equipment 查出来的，
         直接显示即可 -->
    <el-table v-loading="loading" :data="list" style="width: 100%" @selection-change="handleSelectionChange">
      <!-- 多选列：只允许勾选待审核的行（isSelectable），供批量通过/拒绝 -->
      <el-table-column type="selection" width="46" :selectable="isSelectable" />
      <el-table-column prop="user_name" label="预约人" min-width="110" show-overflow-tooltip />
      <el-table-column prop="lab_name" label="实验室" min-width="160" show-overflow-tooltip />
      <!-- 类型：equipment_id 非空 = 约某台设备，空 = 约整间实验室。
           实验室/设备用不同底色的 tag 区分（蓝色系，见 script 里的 TYPE_MAP） -->
      <el-table-column label="类型" width="90" align="center">
        <template #default="{ row }">
          <el-tag
            :type="TYPE_MAP[typeKey(row)].type"
            :effect="TYPE_MAP[typeKey(row)].effect"
          >
            {{ TYPE_MAP[typeKey(row)].text }}
          </el-tag>
        </template>
      </el-table-column>
      <!-- 设备：只有设备预约才有（equipment_name 非空），实验室预约显示 — -->
      <el-table-column label="设备" min-width="140" show-overflow-tooltip>
        <template #default="{ row }">{{ row.equipment_name || '—' }}</template>
      </el-table-column>
      <el-table-column prop="book_date" label="日期" width="120" align="center" />
      <el-table-column label="时段" width="140" align="center">
        <template #default="{ row }">{{ row.start_time }} - {{ row.end_time }}</template>
      </el-table-column>
      <el-table-column prop="remark" label="备注" min-width="160" show-overflow-tooltip />
      <!-- 状态：五态审核状态（文案和 tag 颜色见 script 里的 STATUS_MAP，
           与学生端 mybooking.vue 保持同一份映射） -->
      <el-table-column label="状态" width="90" align="center">
        <template #default="{ row }">
          <el-tag
            :type="STATUS_MAP[row.status]?.type || 'info'"
            :effect="STATUS_MAP[row.status]?.effect || 'light'"
          >
            {{ STATUS_MAP[row.status]?.text || '未知' }}
          </el-tag>
        </template>
      </el-table-column>
      <!-- 创建时间：后端 ISO 串 "2026-10-19T12:34:56" → "2026-10-19 12:34:56" -->
      <el-table-column label="创建时间" width="170">
        <template #default="{ row }">
          {{ formatTime(row.create_time) }}
        </template>
      </el-table-column>
      <!-- 操作：只有待审核的能审核（通过/拒绝）；其余状态是终态，不显示按钮 -->
      <el-table-column label="操作" width="130" align="center" fixed="right">
        <template #default="{ row }">
          <el-button v-if="row.status === 1" type="success" link @click="handleApprove(row)">
            通过
          </el-button>
          <el-button v-if="row.status === 1" type="danger" link @click="handleReject(row)">
            拒绝
          </el-button>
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
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { CircleCheck, CircleClose, RefreshLeft, Search } from '@element-plus/icons-vue'
import { ElLoading, ElMessage, ElMessageBox } from 'element-plus'
import { approveBooking, getAdminBookings, rejectBooking } from '@/api/booking'

const route = useRoute()

// 预约状态五态映射（和学生端 mybooking.vue 里的 STATUS_MAP 保持同一份
// 文案/颜色——项目没有共享工具层，两处内联，改的时候两处一起改；
// 语义见 backend models/booking.py 的 status 注释）：
// 0=已取消，1=待审核，2=已通过，3=已拒绝，4=已过期
// effect 让五种状态一眼可区分：纯 type 里"已取消/已过期"都是 info 灰会撞色，
// 已取消用 plain（白底灰框灰字），已过期用 dark（深灰实底白字），
// 其余三个（warning/success/danger）用默认 light 底色即可
const STATUS_MAP = {
  0: { text: '已取消', type: 'info', effect: 'plain' },
  1: { text: '待审核', type: 'warning' },
  2: { text: '已通过', type: 'success' },
  3: { text: '已拒绝', type: 'danger' },
  4: { text: '已过期', type: 'info', effect: 'dark' }
}

// 预约类型映射（实验室/设备）——和学生端 mybooking.vue 保持同一份，
// 改的时候两处一起改。用蓝色系和状态列的五色区分开，两种类型靠背景
// 深浅区分：实验室 = primary 浅蓝底，设备 = primary 深蓝实底白字
const TYPE_MAP = {
  lab: { text: '实验室', type: 'primary', effect: 'light' },
  equ: { text: '设备', type: 'primary', effect: 'dark' }
}

/** 行类型 key：equipment_id 非空 = 设备预约，空 = 实验室预约 */
function typeKey(row) {
  return row.equipment_id ? 'equ' : 'lab'
}

// 列表三件套：当前页数据 / 总条数 / 加载状态
const list = ref([])
const total = ref(0)
const loading = ref(false)

// 查询条件：页码 / 每页条数 / 审核状态筛选（空串 = 不筛选，查全部）/
// 创建日期筛选（空串 = 不筛；看板"今日新增预约"卡片带 ?date= 跳进来）
const page = ref(1)
const pageSize = ref(10)
const statusFilter = ref('')
const dateFilter = ref('')

// 批量操作勾中的行（只有待审核可选，见 isSelectable）；
// el-table 数据刷新后勾选会自动清空并触发 selection-change 同步这里
const selectedRows = ref([])

/** 只有待审核的预约允许勾选：其它状态是终态，不参与批量审核 */
function isSelectable(row) {
  return row.status === 1
}

/** 勾选变化：el-table 把当前勾中的行数组传进来，存起来给批量按钮用 */
function handleSelectionChange(rows) {
  selectedRows.value = rows
}

/** 后端时间格式 "2026-10-19T12:34:56" → 页面显示 "2026-10-19 12:34:56" */
function formatTime(value) {
  return String(value || '')
    .slice(0, 19)
    .replace('T', ' ')
}

/** 拉列表：把当前查询条件发给后端（axios 不会把 undefined 拼进 query，
 *  后端收不到参数就按"不筛选"处理）。
 *  注意不能写 statusFilter.value || undefined：状态 0（已取消）是 falsy，
 *  会被 || 吞掉变成"不筛选"，必须显式判断空串（dateFilter 是日期字符串，
 *  没有 0 值问题，但保持同一写法对称） */
async function loadList() {
  loading.value = true
  try {
    const res = await getAdminBookings({
      page: page.value,
      page_size: pageSize.value,
      status: statusFilter.value === '' ? undefined : statusFilter.value,
      date: dateFilter.value === '' ? undefined : dateFilter.value
    })
    list.value = res.data.items
    total.value = res.data.total
  } catch {
    // 失败（403/网络错误等）：响应拦截器已经统一弹过提示，这里只接住错误
  } finally {
    loading.value = false
  }
}

/** 审核通过：确认框 → 全屏遮罩挡连点 → 调接口 → 刷新列表。
 *  待审核筛选下审核后该行会消失：当前页最后一条且不在第一页时回退一页
 *  （equ.vue handleDelete 同款） */
async function handleApprove(row) {
  // 1. 确认框：带出预约人/实验室/日期时段，让管理员看清楚通过的是哪条；
  //    点"再想想"时 ElMessageBox 会 reject，catch 住直接返回
  try {
    await ElMessageBox.confirm(
      `确定通过「${row.user_name}」预约的「${row.lab_name}」${row.book_date} ${row.start_time}-${row.end_time} 吗？`,
      '通过确认',
      { type: 'warning', confirmButtonText: '通过', cancelButtonText: '再想想' }
    )
  } catch {
    return // 用户点了再想想
  }

  const loading = ElLoading.service({
    lock: true,
    text: '正在审核...',
    background: 'rgba(255, 255, 255, 0.7)'
  })
  try {
    // 2. 调通过接口
    await approveBooking(row.id)
    ElMessage.success('已通过')

    // 3. 在"待审核"筛选下，该行审核后从当前列表消失——删的是当前页
    //    最后一条、且不在第一页时回退一页，避免停在空白页
    if (list.value.length === 1 && page.value > 1) {
      page.value -= 1
    }
    loadList()
  } catch {
    // 失败（已被过期/已取消等）：响应拦截器已经弹过具体提示
  } finally {
    loading.close()
  }
}

/** 审核拒绝：结构和 handleApprove 对称（确认框 → 遮罩 → 拒绝接口 → 刷新） */
async function handleReject(row) {
  try {
    await ElMessageBox.confirm(
      `确定拒绝「${row.user_name}」预约的「${row.lab_name}」${row.book_date} ${row.start_time}-${row.end_time} 吗？拒绝后该时段会释放`,
      '拒绝确认',
      { type: 'warning', confirmButtonText: '拒绝', cancelButtonText: '再想想' }
    )
  } catch {
    return // 用户点了再想想
  }

  const loading = ElLoading.service({
    lock: true,
    text: '正在审核...',
    background: 'rgba(255, 255, 255, 0.7)'
  })
  try {
    await rejectBooking(row.id)
    ElMessage.success('已拒绝')

    // 同 handleApprove：待审核筛选下当前页最后一条被处理完时回退一页
    if (list.value.length === 1 && page.value > 1) {
      page.value -= 1
    }
    loadList()
  } catch {
    // 失败（已被过期/已取消等）：响应拦截器已经弹过具体提示
  } finally {
    loading.close()
  }
}

/** 批量通过：确认框 → 全屏遮罩 → 逐条调通过接口（Promise.allSettled 并发，
 *  单条失败的具体原因由响应拦截器弹提示，最后汇总成功/失败条数）→ 刷新列表 */
async function handleBatchApprove() {
  const n = selectedRows.value.length
  try {
    await ElMessageBox.confirm(
      `确定通过所选 ${n} 条待审核预约吗？`,
      '批量通过确认',
      { type: 'warning', confirmButtonText: '通过', cancelButtonText: '再想想' }
    )
  } catch {
    return // 用户点了再想想
  }

  const loading = ElLoading.service({
    lock: true,
    text: '正在批量审核...',
    background: 'rgba(255, 255, 255, 0.7)'
  })
  try {
    const results = await Promise.allSettled(selectedRows.value.map((r) => approveBooking(r.id)))
    const ok = results.filter((r) => r.status === 'fulfilled').length
    ElMessage.success(`批量通过：成功 ${ok} 条${ok < n ? `，失败 ${n - ok} 条` : ''}`)

    // 当前页全部被处理完且不在第一页时回退一页（同 handleApprove）
    if (page.value > 1 && n >= list.value.length) {
      page.value -= 1
    }
    loadList()
  } finally {
    loading.close()
  }
}

/** 批量拒绝：结构和 handleBatchApprove 对称（确认框 → 遮罩 → 拒绝接口 → 刷新） */
async function handleBatchReject() {
  const n = selectedRows.value.length
  try {
    await ElMessageBox.confirm(
      `确定拒绝所选 ${n} 条待审核预约吗？拒绝后对应时段会释放`,
      '批量拒绝确认',
      { type: 'warning', confirmButtonText: '拒绝', cancelButtonText: '再想想' }
    )
  } catch {
    return // 用户点了再想想
  }

  const loading = ElLoading.service({
    lock: true,
    text: '正在批量审核...',
    background: 'rgba(255, 255, 255, 0.7)'
  })
  try {
    const results = await Promise.allSettled(selectedRows.value.map((r) => rejectBooking(r.id)))
    const ok = results.filter((r) => r.status === 'fulfilled').length
    ElMessage.success(`批量拒绝：成功 ${ok} 条${ok < n ? `，失败 ${n - ok} 条` : ''}`)

    if (page.value > 1 && n >= list.value.length) {
      page.value -= 1
    }
    loadList()
  } finally {
    loading.close()
  }
}

/** 搜索：回到第一页再查（否则停在旧页码，可能查出来的是一页空白） */
function handleSearch() {
  page.value = 1
  loadList()
}

/** 重置：清空状态/日期筛选 + 回到第一页，等价于"查全部" */
function handleReset() {
  statusFilter.value = ''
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

// 进页面：先消化 URL query 再拉第一页列表。
// 看板两张卡片跳转带筛选参数：?status=1（待审核）/ ?date=YYYY-MM-DD（今天）。
// query 只在 onMounted 读一次（Home→本页是不同路由组件，必然重新挂载；
// 已在本页时改侧边栏不会带 query，无需 watch 路由变化）
onMounted(() => {
  // 状态参数：必须是 0~4 的数字串，其它值当没传（后端 @Min/@Max 会 400，
  // 提前挡掉避免一个坏链接弹报错）
  const qs = String(route.query.status ?? '')
  if (/^[0-4]$/.test(qs)) {
    statusFilter.value = Number(qs)
  }
  // 日期参数：必须是 YYYY-MM-DD 形状，格式错误当没传（后端会 400，
  // 同样提前挡掉；严谨日期校验交给后端 LocalDate.parse 兜底）
  const qd = String(route.query.date ?? '')
  if (/^\d{4}-\d{2}-\d{2}$/.test(qd)) {
    dateFilter.value = qd
  }
  loadList()
})
</script>

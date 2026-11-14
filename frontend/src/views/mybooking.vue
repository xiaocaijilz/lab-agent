<template>
  <!-- 整页白卡片：和设备列表页同一套样式（白底 + 灰边框 + 淡阴影） -->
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
      <span style="font-size: 20px; font-weight: bold; color: #303133">我的预约</span>
    </div>

    <!-- ㉗·续 未读提醒卡片：徽标持久化后进入本页不再自动清徽标（此前点进本页的
         动作会杀死菜单上的徽标，用户两轮反馈"徽标没修好"）。改为页面顶部
         提醒卡片显式确认——文案在上、按钮右下角（上下排列，语雀/Notion
         通知卡同款，文案与按钮在同一卡片内不再分家），点"知道了"才清除
         （本地清零 + 落库标记已读），卡片随 unreadBooking 归零自动消失 -->
    <div
      v-if="unreadBooking > 0"
      class="unread-card"
      style="
        display: flex;
        flex-direction: column;
        gap: 10px;
        box-sizing: border-box;
        padding: 14px 16px;
        background-color: #ecf5ff;
        border: 1px solid #d9ecff;
        border-radius: 8px;
        margin-bottom: 16px;
      "
    >
      <!-- 上行：图标 + 未读文案 -->
      <div style="display: flex; align-items: center; gap: 8px; color: #606266; font-size: 14px">
        <el-icon color="#409eff" :size="16"><Bell /></el-icon>
        <span>你有 {{ unreadBooking }} 条新的预约审核结果</span>
      </div>
      <!-- 下行：按钮右下角 -->
      <div style="display: flex; justify-content: flex-end">
        <el-button type="primary" size="small" @click="ackBooking">知道了</el-button>
      </div>
    </div>

    <!-- 预约表格：v-loading 在请求期间盖转圈遮罩。
         只显示当前登录用户自己的预约（后端按 token 里的人过滤），
         实验室名/位置是后端 join 查出来的，直接显示即可 -->
    <el-table v-loading="loading" :data="list" style="width: 100%">
      <el-table-column prop="lab_name" label="实验室名称" min-width="160" show-overflow-tooltip />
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
      <el-table-column prop="lab_location" label="位置" min-width="130" show-overflow-tooltip />
      <el-table-column prop="book_date" label="预约日期" width="120" align="center" />
      <el-table-column label="时间段" width="140" align="center">
        <template #default="{ row }">{{ row.start_time }} - {{ row.end_time }}</template>
      </el-table-column>
      <el-table-column prop="remark" label="备注" min-width="160" show-overflow-tooltip />
      <!-- 状态：五态审核状态（文案和 tag 颜色见 script 里的 STATUS_MAP，
           与 models/booking.py 的 status 注释约定一致） -->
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
      <!-- 取消按钮：待审核/已通过且预约日期还没过才可取消（取消后时段释放）；
           已取消/已拒绝/已过期是终态，日期已过的单子也不给入口（历史记录，
           取消毫无意义；后端同样会拒，这里只是不展示） -->
      <el-table-column label="操作" width="100" align="center">
        <template #default="{ row }">
          <el-button
            v-if="[1, 2].includes(row.status) && row.book_date >= today"
            type="danger"
            link
            @click="handleCancel(row)"
          >
            取消预约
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
import { onMounted, ref, watch } from 'vue'
import { Bell } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { cancelBooking, getMyBookings } from '@/api/booking'
import { useNotice } from '@/stores/notice'

// 今天的日期（本地时区，YYYY-MM-DD）：与后端 book_date 字符串直接比较，
// 日期已过的预约不给取消入口（后端取消接口同样会拒，这里只是不展示）
function todayStr() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
const today = todayStr()

// 预约状态五态映射（和管理端 bookingadmin.vue 里的 STATUS_MAP 保持
// 同一份文案/颜色——项目没有共享工具层，两处内联，改的时候两处一起改；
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

// 预约类型映射（实验室/设备）——和管理端 bookingadmin.vue 保持同一份，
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

// 分页：页码 / 每页条数
const page = ref(1)
const pageSize = ref(10)

/** 后端时间格式 "2026-10-19T12:34:56" → 页面显示 "2026-10-19 12:34:56" */
function formatTime(value) {
  return String(value || '')
    .slice(0, 19)
    .replace('T', ' ')
}

/** 拉列表：只查当前登录用户自己的预约（后端按 token 里的人过滤） */
async function loadList() {
  loading.value = true
  try {
    const res = await getMyBookings({ page: page.value, page_size: pageSize.value })
    list.value = res.data.items
    total.value = res.data.total
  } catch {
    // 失败（401/网络错误等）：响应拦截器已经统一弹过提示，这里只接住错误
  } finally {
    loading.value = false
  }
}

/** 点击某行的"取消预约"：先弹确认框（取消后该时段会释放给别人约） */
async function handleCancel(row) {
  // 1. 确认框：带出实验室/设备和时段，让用户看清楚取消的是哪条；
  //    设备预约把设备名也带上；点"再想想"时 ElMessageBox 会 reject，catch 住直接返回
  const targetText = row.equipment_name
    ? `「${row.lab_name}」的设备「${row.equipment_name}」`
    : `「${row.lab_name}」`
  try {
    await ElMessageBox.confirm(
      `确定要取消${targetText}${row.book_date} ${row.start_time}-${row.end_time} 的预约吗？取消后该时段可被他人预约`,
      '取消确认',
      { type: 'warning', confirmButtonText: '取消预约', cancelButtonText: '再想想' }
    )
  } catch {
    return // 用户点了取消
  }

  try {
    // 2. 调取消接口
    await cancelBooking(row.id)
    ElMessage.success('已取消预约')
    loadList()
  } catch {
    // 失败（预约已被取消等）：响应拦截器已经弹过具体提示
  }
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

// 进页面：拉第一页列表
onMounted(() => {
  loadList()
})

// ⑲ 人正停在本页时收到审核推送 → 列表立刻刷新（状态列当场变色），不用手动刷新。
// 每条通知都是新对象引用，watch(last) 每次推送都会触发；不在本页时组件已卸载，
// 下次进来自有 onMounted 拉最新数据
const { last, unreadBooking, clearUnread } = useNotice()
watch(last, () => {
  loadList()
})

/** ㉗·续 点"知道了"：显式清除本页对应类型的未读（本地清零 + 落库标记已读），
 *  菜单上的"我的预约"徽标随之熄灭（clearUnread('booking_review') 只清预约类，
 *   不动"我的报修"徽标——㉖ 徽标分流） */
function ackBooking() {
  clearUnread('booking_review')
}
</script>

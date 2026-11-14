<template>
  <!-- 整页白卡片：和其它列表页同一套样式（白底 + 灰边框 + 淡阴影） -->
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
      <span style="font-size: 20px; font-weight: bold; color: #303133">我的报修</span>
      <!-- ㉕ 状态筛选：五态 + 全部（不传 status = 查全部）。
           status=0 是 falsy 值，用字符串 '0' 区分"未选"和"选了待受理" -->
      <el-select
        v-model="statusFilter"
        placeholder="全部状态"
        clearable
        style="width: 140px; margin-left: 24px"
        @change="handleStatusChange"
      >
        <el-option label="待受理" value="0" />
        <el-option label="已受理" value="1" />
        <el-option label="维修中" value="2" />
        <el-option label="已完成" value="3" />
        <el-option label="已驳回" value="4" />
      </el-select>
    </div>

    <!-- ㉗·续 未读提醒卡片：与 mybooking.vue 同款——进入本页不再自动清徽标，
         卡片显式提示报修进展（文案在上、按钮右下角，上下排列），点"知道了"
         才清除（clearUnread('repair_update') 只清报修类，不动"我的预约"徽标），
         卡片随 unreadRepair 归零自动消失 -->
    <div
      v-if="unreadRepair > 0"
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
        <span>你有 {{ unreadRepair }} 条新的报修进展</span>
      </div>
      <!-- 下行：按钮右下角 -->
      <div style="display: flex; justify-content: flex-end">
        <el-button type="primary" size="small" @click="ackRepair">知道了</el-button>
      </div>
    </div>

    <!-- 报修表格：v-loading 在请求期间盖转圈遮罩。
         只显示当前登录用户自己的报修单（后端按 token 过滤），
         设备名/实验室名是后端 join 查出的，直接显示即可 -->
    <el-table v-loading="loading" :data="list" style="width: 100%">
      <el-table-column prop="equipment_name" label="报修设备" min-width="140" show-overflow-tooltip />
      <el-table-column prop="lab_name" label="所属实验室" min-width="130" show-overflow-tooltip />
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
           与 equipment_repair.status 注释约定一致） -->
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
      <!-- 创建时间：后端 ISO 串 "2026-11-11T14:00:00" → "2026-11-11 14:00:00" -->
      <el-table-column label="提交时间" width="170">
        <template #default="{ row }">
          {{ formatTime(row.create_time) }}
        </template>
      </el-table-column>
      <!-- 操作：查看详情（维修时间线/驳回原因/图片全在详情页） -->
      <el-table-column label="操作" width="100" align="center">
        <template #default="{ row }">
          <el-button type="primary" link :icon="View" @click="goDetail(row)">查看详情</el-button>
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
import { Bell, View } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import { getMyRepairs } from '@/api/repair'
import { useNotice } from '@/stores/notice'

const router = useRouter()

// 报修状态映射（和管理端 repairadmin.vue 保持同一份文案/颜色，改的时候
// 两处一起改；语义见 backend equipment_repair.status 注释）：
// 0=待受理，1=已受理，2=维修中，3=已完成，4=已驳回，5=待确认追加，6=已并入
// 一眼可区分：待受理=warning 橙（等人接），已受理=primary 蓝（有人接了），
// 维修中=info dark 深灰（处理中），已完成=success 绿，已驳回=danger 红；
// ㉗·续 追加单两态用 warning 浅橙（等管理员确认）/ info 灰（已并入结束）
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

// 分页：页码 / 每页条数
const page = ref(1)
const pageSize = ref(10)

// 状态筛选：'' = 全部（不传 status 参数）
const statusFilter = ref('')

/** 后端时间格式 "2026-11-11T14:00:00" → 页面显示 "2026-11-11 14:00:00" */
function formatTime(value) {
  return String(value || '')
    .slice(0, 19)
    .replace('T', ' ')
}

/** 拉列表：只查当前登录用户自己的报修单（后端按 token 里的人过滤） */
async function loadList() {
  loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize.value }
    // statusFilter 是字符串 '0'~'4' 或 ''——只有非空才带 status（axios 不拼空串）
    if (statusFilter.value !== '') {
      params.status = Number(statusFilter.value)
    }
    const res = await getMyRepairs(params)
    list.value = res.data.items
    total.value = res.data.total
  } catch {
    // 失败（401/网络错误等）：响应拦截器已经统一弹过提示，这里只接住错误
  } finally {
    loading.value = false
  }
}

/** 状态筛选变化：回到第一页再查 */
function handleStatusChange() {
  page.value = 1
  loadList()
}

/** 跳详情页（路由带 id，详情页自己拉数据，列表不传对象） */
function goDetail(row) {
  router.push(`/manager/myrepair/${row.id}`)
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

// ⑲/㉕ 人正停在本页时收到报修进展推送 → 列表立刻刷新（状态列当场变色）。
// 每条通知都是新对象引用，watch(last) 每次推送都会触发；不在本页时组件已卸载，
// 下次进来自有 onMounted 拉最新数据
const { last, unreadRepair, clearUnread } = useNotice()
watch(last, () => {
  loadList()
})

/** ㉗·续 点"知道了"：显式清除本页对应类型的未读（本地清零 + 落库标记已读），
 *  菜单上的"我的报修"徽标随之熄灭（clearUnread('repair_update') 只清报修类，
 *   不动"我的预约"徽标——㉖ 徽标分流） */
function ackRepair() {
  clearUnread('repair_update')
}
</script>

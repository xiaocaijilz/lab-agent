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
    <!-- 标题行：返回按钮 + 实验室名 + 一行灰字信息（位置/容量/开放时间）。
         实验室信息单独调 /api/lab/student/{id} 查——实验室可能一台设备
         都没有，设备列表接口拿不到它，不能靠设备行里的 lab_* 字段 -->
    <div
      style="
        display: flex;
        align-items: center;
        padding-bottom: 16px;
        border-bottom: 1px solid #e4e7ed;
        margin-bottom: 24px;
      "
    >
      <el-button link :icon="ArrowLeft" style="margin-right: 4px" @click="goBack">
        返回
      </el-button>
      <span
        style="
          width: 4px;
          height: 18px;
          background-color: #c0c4cc;
          border-radius: 2px;
          margin-right: 8px;
        "
      ></span>
      <span style="font-size: 20px; font-weight: bold; color: #303133">
        {{ labInfo?.name || '实验室设备' }}
      </span>
      <span v-if="labInfo" style="margin-left: 16px; font-size: 13px; color: #909399">
        {{ labInfo.location }} · 容量 {{ labInfo.capacity }} 人 · 开放时间
        {{ labInfo.open_time }} - {{ labInfo.close_time }}
      </span>
    </div>

    <!-- 该实验室的设备表格：调 /api/equipment/list 带 lab_id 精确筛选。
         学生没有增删改按钮（后端写接口还有 require_admin 兜底），
         操作列只有"预约"——约这台设备的时段 -->
    <el-table
      v-loading="loading"
      :data="list"
      style="width: 100%"
      empty-text="该实验室暂无设备"
    >
      <!-- 图片：img 为空时显示灰色 Picture 占位图标；
           preview-src-list 让缩略图点击放大预览，preview-teleported 把预览层
           挂到 body 上——不挂的话预览会被表格容器裁剪/盖住 -->
      <el-table-column label="图片" width="90" align="center">
        <template #default="{ row }">
          <el-image
            v-if="row.img"
            :src="row.img"
            :preview-src-list="[row.img]"
            fit="cover"
            preview-teleported
            style="width: 48px; height: 48px; border-radius: 4px"
          />
          <el-icon v-else style="font-size: 24px; color: #c0c4cc"><Picture /></el-icon>
        </template>
      </el-table-column>
      <el-table-column prop="name" label="名称" min-width="140" />
      <el-table-column prop="spec" label="规格" min-width="130" />
      <!-- 数量：0=无库存（和 models/equipment.py 的字段注释约定一致） -->
      <el-table-column label="数量" width="90" align="center">
        <template #default="{ row }">{{ row.quantity }} 台</template>
      </el-table-column>
      <!-- 状态：1=正常、0=停用（和 models/equipment.py 的字段注释约定一致） -->
      <el-table-column label="状态" width="90" align="center">
        <template #default="{ row }">
          <el-tag :type="row.status === 1 ? 'success' : 'info'">
            {{ row.status === 1 ? '正常' : '停用' }}
          </el-tag>
        </template>
      </el-table-column>
      <!-- 说明：超长时单行省略 + 鼠标悬停气泡看全文 -->
      <el-table-column prop="description" label="说明" min-width="220" show-overflow-tooltip />
      <!-- 操作：预约这台设备（ReserveDialog 的 type=equ 模式）。
           停用设备、无库存（quantity=0）禁用按钮，后端还会再校验一次兜底 -->
      <el-table-column label="操作" width="90" align="center">
        <template #default="{ row }">
          <el-button
            type="primary"
            link
            :icon="Calendar"
            :disabled="row.status !== 1 || row.quantity <= 0"
            @click="openBookingDialog(row)"
          >
            预约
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

    <!-- 预约设备弹窗：复用公共组件 ReserveDialog（实验室卡片预约也是同一个）。
         本页只负责把表格行里的设备信息和 lab_* 字段组装成 target 塞给它 -->
    <ReserveDialog v-model:visible="bookingDialogVisible" :target="bookingTarget" />
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ArrowLeft, Calendar, Picture } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import ReserveDialog from '@/components/ReserveDialog.vue'
import { getEquipmentList } from '@/api/equipment'
import { getStudentLabById } from '@/api/lab'

const route = useRoute()
const router = useRouter()

// 实验室 id 从 URL query 里拿：lablist.vue 的"查看设备"按钮跳过来时带上
// （/manager/labeq?lab_id=9）。URL 上带 id 有个好处：刷新页面还在本实验室
const labId = Number(route.query.lab_id)

// 实验室信息（头部标题/位置/开放时间用）：单独接口查，理由见模板注释
const labInfo = ref(null)

// 列表三件套：当前页数据 / 总条数 / 加载状态
const list = ref([])
const total = ref(0)
const loading = ref(false)

// 分页：页码 / 每页条数（只查本实验室的设备，数量不多，常规档位即可）
const page = ref(1)
const pageSize = ref(10)

// ==================== 预约设备弹窗（复用公共组件 ReserveDialog） ====================

// 本页只负责"打开哪台设备的预约弹窗"：表格行里有设备的 lab_id 和
// lab_* 字段（列表接口 join 查好的），直接组装成 target 塞给公共组件
// （target 字段约定见 ReserveDialog.vue 顶部注释），不用再调接口
const bookingDialogVisible = ref(false)
const bookingTarget = ref({})

/** 打开预约设备弹窗：type=equ，实验室维度信息全部取行里的 lab_* 字段 */
function openBookingDialog(row) {
  bookingTarget.value = {
    type: 'equ',
    id: row.id,
    name: row.name,
    labId: row.lab_id,
    labName: row.lab_name,
    openTime: row.lab_open_time,
    closeTime: row.lab_close_time
  }
  bookingDialogVisible.value = true
}

/** 返回实验室列表页 */
function goBack() {
  router.push('/manager/lablist')
}

/** 拉实验室信息：头部标题用 */
async function loadLab() {
  try {
    const res = await getStudentLabById(labId)
    labInfo.value = res.data
  } catch {
    // 失败（实验室不存在等）：响应拦截器已经统一弹过提示
  }
}

/** 拉设备列表：固定带 lab_id 筛选（只看本实验室的设备） */
async function loadList() {
  loading.value = true
  try {
    const res = await getEquipmentList({
      page: page.value,
      page_size: pageSize.value,
      lab_id: labId
    })
    list.value = res.data.items
    total.value = res.data.total
  } catch {
    // 失败（401/网络错误等）：响应拦截器已经统一弹过提示，这里只接住错误
  } finally {
    loading.value = false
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

// 进页面：先检查 URL 参数（没有 lab_id 直接弹回实验室列表），再拉数据
onMounted(() => {
  if (!labId) {
    ElMessage.error('缺少实验室参数')
    router.replace('/manager/lablist')
    return
  }
  loadLab()
  loadList()
})
</script>

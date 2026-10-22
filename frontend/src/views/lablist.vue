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
      <span style="font-size: 20px; font-weight: bold; color: #303133">实验室列表</span>
    </div>

    <!-- 搜索栏：关键词模糊匹配名称/位置/简介（后端服务同管理员列表） -->
    <div style="display: flex; align-items: center; margin-bottom: 16px">
      <el-input
        v-model="keyword"
        placeholder="输入实验室名称/位置/简介搜索"
        clearable
        style="width: 320px; margin-right: 12px"
        @keyup.enter="handleSearch"
      />
      <el-button type="primary" :icon="Search" @click="handleSearch">搜索</el-button>
      <el-button :icon="RefreshLeft" @click="handleReset">重置</el-button>
    </div>

    <!-- 实验室卡片网格（每行固定 4 张，图片占卡片约一半）。
         卡片 = 一间实验室：图片（默认灰色占位，以后补真实图片）→ 名称/简介
         → 位置/容量/开放时间 → 查看设备 / 预约 两个按钮。
         停用的实验室贴"停用"角标且预约按钮禁用 -->
    <div v-loading="loading" class="lab-card-grid">
      <el-card v-for="row in list" :key="row.id" class="lab-card" shadow="hover">
        <!-- 图片：img 为空显示灰色占位（默认图，等以后补真实图片）；
             有图时点击可放大预览（和设备表格缩略图同一套 preview 用法） -->
        <div class="lab-card-img">
          <el-image
            v-if="row.img"
            :src="row.img"
            :preview-src-list="[row.img]"
            fit="cover"
            preview-teleported
            class="lab-card-img-el"
          />
          <div v-else class="lab-card-img-placeholder">
            <el-icon style="font-size: 52px; color: #c0c4cc"><School /></el-icon>
          </div>
          <!-- 停用角标：只有停用实验室才贴 -->
          <el-tag v-if="row.status === 0" type="info" size="small" class="lab-card-status">
            停用
          </el-tag>
        </div>
        <!-- 信息区：名称 + 简介 + 位置/容量/开放时间 -->
        <div class="lab-card-body">
          <div class="lab-card-name" :title="row.name">{{ row.name }}</div>
          <div class="lab-card-desc" :title="row.description || ''">
            {{ row.description || '暂无简介' }}
          </div>
          <div class="lab-card-line">
            <el-icon><Location /></el-icon>
            <span :title="row.location">{{ row.location }}</span>
          </div>
          <div class="lab-card-line">
            <el-icon><User /></el-icon>
            <span>容量 {{ row.capacity }} 人</span>
          </div>
          <div class="lab-card-line">
            <el-icon><Clock /></el-icon>
            <span>{{ row.open_time }} - {{ row.close_time }}</span>
          </div>
          <!-- 底部操作：查看设备（跳实验室设备页）+ 预约（预约弹窗）。
               停用实验室预约按钮禁用，后端还会再校验一次 -->
          <div class="lab-card-actions">
            <el-button type="primary" plain size="small" :icon="View" @click="goEquip(row)">
              查看设备
            </el-button>
            <el-button
              type="success"
              size="small"
              :icon="Calendar"
              :disabled="row.status !== 1"
              @click="openBookingDialog(row)"
            >
              预约
            </el-button>
          </div>
        </div>
      </el-card>
      <!-- 空态：没有符合条件的数据时给个提示，别留一片空白 -->
      <el-empty
        v-if="!loading && list.length === 0"
        description="暂无实验室"
        style="grid-column: 1 / -1"
      />
    </div>

    <!-- 分页：档位取 4 的倍数（每行 4 张卡片），最后一排不会"缺一格" -->
    <div style="display: flex; justify-content: flex-end; margin-top: 16px">
      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        :page-sizes="[8, 12, 24, 48]"
        :total="total"
        layout="total, sizes, prev, pager, next"
        background
        @size-change="handleSizeChange"
        @current-change="handleCurrentChange"
      />
    </div>

    <!-- 预约弹窗：复用公共组件 ReserveDialog（设备页 labequ.vue 也用同一个）。
         本页只负责把卡片这行的实验室信息组装成 target 塞给它 -->
    <ReserveDialog v-model:visible="bookingDialogVisible" :target="bookingTarget" />
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { Calendar, Clock, Location, RefreshLeft, School, Search, User, View } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import ReserveDialog from '@/components/ReserveDialog.vue'
import { getStudentLabList } from '@/api/lab'

const router = useRouter()

// 列表三件套：当前页数据 / 总条数 / 加载状态
const list = ref([])
const total = ref(0)
const loading = ref(false)

// 查询条件：页码 / 每页条数 / 关键词。
// 每页条数默认 12（4 的倍数，每行 4 张卡片刚好三整行；分页档位也全是 4 的倍数）
const page = ref(1)
const pageSize = ref(12)
const keyword = ref('')

// ==================== 预约弹窗（复用公共组件 ReserveDialog） ====================

// 本页只负责"打开哪个目标的预约弹窗"：把卡片这行的实验室信息组装成
// target 塞给公共组件（target 字段约定见 ReserveDialog.vue 顶部注释），
// 表单/校验/提交逻辑都在组件内部
const bookingDialogVisible = ref(false)
const bookingTarget = ref({})

/** 打开预约弹窗：type=lab = 预约整间实验室（id/labId 都是实验室自己的 id） */
function openBookingDialog(row) {
  bookingTarget.value = {
    type: 'lab',
    id: row.id,
    name: row.name,
    labId: row.id,
    labName: row.name,
    openTime: row.open_time,
    closeTime: row.close_time
  }
  bookingDialogVisible.value = true
}

// ==================== 列表查询 ====================

/** 查看设备：跳转该实验室的设备页（labequ.vue），lab_id 走 URL query */
function goEquip(row) {
  router.push({ path: '/manager/labeq', query: { lab_id: row.id } })
}

/** 拉列表：把当前查询条件发给后端（keyword 空串也照发，后端 strip 后按"无条件"处理） */
async function loadList() {
  loading.value = true
  try {
    const res = await getStudentLabList({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value
    })
    list.value = res.data.items
    total.value = res.data.total
  } catch {
    // 失败（401/网络错误等）：响应拦截器已经统一弹过提示，这里只接住错误
  } finally {
    loading.value = false
  }
}

/** 搜索：回到第一页再查（否则停在旧页码，可能查出来的是一页空白） */
function handleSearch() {
  page.value = 1
  loadList()
}

/** 重置：清空关键词 + 回到第一页，等价于"查全部" */
function handleReset() {
  keyword.value = ''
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

// 进页面：拉第一页列表
onMounted(() => {
  loadList()
})
</script>

<style scoped>
/* ===== 实验室卡片网格（每行固定 4 张） ===== */
.lab-card-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 16px;
}

/* 去掉 el-card 默认内边距：图片要顶满卡片上边 */
.lab-card :deep(.el-card__body) {
  padding: 0;
}

/* 图片区：固定高度 + 裁切，占卡片约一半高度（"图片占大幅"） */
.lab-card-img {
  position: relative;
  height: 180px;
  overflow: hidden;
}

.lab-card-img-el {
  width: 100%;
  height: 100%;
  display: block;
}

/* 无图占位：灰色底 + 居中大图标（默认图，等以后补真实图片） */
.lab-card-img-placeholder {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  background-color: #f5f7fa;
}

/* 停用角标：贴在图片右上角 */
.lab-card-status {
  position: absolute;
  top: 8px;
  right: 8px;
}

/* 信息区 */
.lab-card-body {
  padding: 12px 14px 14px;
}

/* 实验室名：一行省略，悬停 title 看全文 */
.lab-card-name {
  font-size: 15px;
  font-weight: 600;
  color: #303133;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 简介：灰色小字一行省略 */
.lab-card-desc {
  margin-top: 2px;
  font-size: 12px;
  color: #909399;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 位置 / 容量 / 开放时间：统一的小信息行 */
.lab-card-line {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 6px;
  font-size: 12px;
  color: #909399;
  line-height: 24px;
}

.lab-card-line .el-icon {
  color: #c0c4cc;
  flex-shrink: 0;
}

.lab-card-line span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 底部操作按钮：两个按钮均分一行 */
.lab-card-actions {
  display: flex;
  gap: 8px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid #f0f2f5;
}

.lab-card-actions .el-button {
  flex: 1;
}
</style>

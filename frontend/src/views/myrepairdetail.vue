<template>
  <!-- 整页白卡片：和其它列表页同一套样式 -->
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
    <!-- 标题行：返回按钮 + 报修单号（和 labequ 的返回头同款） -->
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
        报修详情 <span style="color: #909399; font-size: 15px">#{{ repairId }}</span>
      </span>
      <el-tag
        v-if="repair"
        :type="STATUS_MAP[repair.status]?.type || 'info'"
        :effect="STATUS_MAP[repair.status]?.effect || 'light'"
        style="margin-left: 16px"
      >
        {{ STATUS_MAP[repair.status]?.text || '未知' }}
      </el-tag>
    </div>

    <!-- 加载态：请求期间整块转圈 -->
    <div v-loading="loading" style="min-height: 200px">
      <template v-if="repair">
        <!-- 报修信息卡：两列描述项 -->
        <el-descriptions :column="2" border>
          <el-descriptions-item label="报修设备">{{ repair.equipment_name }}</el-descriptions-item>
          <el-descriptions-item label="所属实验室">{{ repair.lab_name }}</el-descriptions-item>
          <el-descriptions-item label="故障类型">{{ repair.fault_type }}</el-descriptions-item>
          <el-descriptions-item label="优先级">
            <el-tag :type="repair.priority === 1 ? 'danger' : 'info'" size="small">
              {{ repair.priority === 1 ? '紧急' : '普通' }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="故障描述" :span="2">
            <span style="white-space: pre-wrap">{{ repair.description }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="提交时间">{{ formatTime(repair.create_time) }}</el-descriptions-item>
          <el-descriptions-item label="受理时间">
            {{ repair.accepted_at ? formatTime(repair.accepted_at) : '—' }}
          </el-descriptions-item>
          <!-- 驳回单：原因必须让学生看到 -->
          <el-descriptions-item v-if="repair.status === 4" label="驳回原因" :span="2">
            <span style="color: #f56c6c">{{ repair.reject_reason }}</span>
          </el-descriptions-item>
          <!-- 完成单：维修结果 + 完成时间 -->
          <template v-if="repair.status === 3">
            <el-descriptions-item label="维修结果" :span="2">
              <span style="white-space: pre-wrap">{{ repair.repair_result }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="完成时间">
              {{ repair.completed_at ? formatTime(repair.completed_at) : '—' }}
            </el-descriptions-item>
          </template>
        </el-descriptions>

        <!-- 故障图片：横向缩略图，点击放大预览 -->
        <div v-if="images.length" style="margin-top: 24px">
          <div style="font-size: 14px; font-weight: bold; color: #303133; margin-bottom: 12px">
            故障图片
          </div>
          <div style="display: flex; flex-wrap: wrap; gap: 8px">
            <el-image
              v-for="(img, i) in images"
              :key="img"
              :src="img"
              :preview-src-list="images"
              :initial-index="i"
              fit="cover"
              preview-teleported
              style="width: 96px; height: 96px; border-radius: 4px"
            />
          </div>
        </div>

        <!-- ㉕ 维修时间线：el-timeline（首次引入，全量注册可直接用）。
             repair_log 是 append-only 事实源——提交/受理/驳回/分配/开始/进度/
             完成每一步都在这里，操作人姓名由后端 join 查出 -->
        <div style="margin-top: 24px">
          <div style="font-size: 14px; font-weight: bold; color: #303133; margin-bottom: 12px">
            处理进度
          </div>
          <el-timeline>
            <el-timeline-item
              v-for="log in logs"
              :key="log.id"
              :timestamp="formatTime(log.create_time)"
              :type="ACTION_MAP[log.action_type]?.type || 'info'"
              placement="top"
            >
              <div style="font-size: 14px; font-weight: bold; color: #303133">
                {{ ACTION_MAP[log.action_type]?.text || log.action_type }}
                <span style="font-size: 12px; font-weight: normal; color: #909399; margin-left: 8px">
                  {{ log.operator_name }}
                </span>
              </div>
              <div v-if="log.content" style="margin-top: 6px; font-size: 13px; color: #606266; white-space: pre-wrap">
                {{ log.content }}
              </div>
            </el-timeline-item>
          </el-timeline>
        </div>
      </template>
      <!-- 加载完还没数据 = 不存在/无权限，拦截器已弹过提示，这里给个空态 -->
      <el-empty v-else-if="!loading" description="报修单不存在" />
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref, watch } from 'vue'
import { ArrowLeft } from '@element-plus/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import { getMyRepairDetail } from '@/api/repair'
import { useNotice } from '@/stores/notice'

const route = useRoute()
const router = useRouter()
const repairId = route.params.id

// 状态映射（和 myrepair.vue 同一份，改的时候两处一起改；含 5/6 追加单两态）
const STATUS_MAP = {
  0: { text: '待受理', type: 'warning' },
  1: { text: '已受理', type: 'primary' },
  2: { text: '维修中', type: 'info', effect: 'dark' },
  3: { text: '已完成', type: 'success' },
  4: { text: '已驳回', type: 'danger' },
  5: { text: '待确认追加', type: 'warning', effect: 'light' },
  6: { text: '已并入', type: 'info' }
}

// 时间线动作映射：action_type → 中文 + 节点颜色
// （和 repair_log.action_type 注释一致；ASSIGN 的 content 后端已拼"维修负责人：X"）
const ACTION_MAP = {
  SUBMIT: { text: '提交报修', type: 'info' },
  ACCEPT: { text: '受理报修', type: 'primary' },
  REJECT: { text: '驳回报修', type: 'danger' },
  ASSIGN: { text: '分配维修负责人', type: 'primary' },
  START: { text: '开始维修', type: 'warning' },
  PROGRESS: { text: '维修进度', type: 'info' },
  COMPLETE: { text: '维修完成', type: 'success' },
  ADJUST_FAULT: { text: '调整影响台数', type: 'info' },
  MERGE_APPEND: { text: '采纳追加报修', type: 'primary' }
}

const repair = ref(null)
const logs = ref([])
const images = ref([])
const loading = ref(false)

/** 后端时间格式 "2026-11-11T14:00:00" → 页面显示 "2026-11-11 14:00:00" */
function formatTime(value) {
  return String(value || '')
    .slice(0, 19)
    .replace('T', ' ')
}

/** 拉详情：主单 + 时间线 + 图片（后端按 token 校验归属，他人单 404） */
async function loadDetail() {
  loading.value = true
  try {
    const res = await getMyRepairDetail(repairId)
    repair.value = res.data.repair
    logs.value = res.data.logs || []
    images.value = res.data.images || []
  } catch {
    // 失败（404 他人单/不存在等）：响应拦截器已经统一弹过提示
    repair.value = null
  } finally {
    loading.value = false
  }
}

/** 返回我的报修列表 */
function goBack() {
  router.push('/manager/myrepair')
}

onMounted(() => {
  loadDetail()
})

// ⑲/㉕ 人正停在本详情页时收到报修进展推送 → 详情立刻刷新（时间线当场多一节）。
// 与 myrepair.vue 同款 watch(last) 机制
const { last } = useNotice()
watch(last, () => {
  if (last.value?.repair_id == repairId) {
    loadDetail()
  }
})
</script>

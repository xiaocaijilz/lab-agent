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
    <!-- 标题行：返回按钮 + 报修单号 + 状态 tag + 右侧操作按钮区 -->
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
        <!-- ㉕ 状态动作区：按当前状态给动作（后端还有状态机校验兜底，前端只是入口）。
             0 待受理 → 受理/驳回；1 已受理 → 分配/开始维修/追加进度；
             2 维修中 → 追加进度/确认完成；3/4 结束态 → 无动作（重开 = 学生重新报修） -->
        <div
          v-if="[0, 1, 2].includes(repair.status)"
          style="
            display: flex;
            gap: 8px;
            margin-bottom: 24px;
            padding: 12px 16px;
            background-color: #f8fafc;
            border-radius: 8px;
          "
        >
          <template v-if="repair.status === 0">
            <el-button type="primary" :icon="CircleCheck" @click="openAccept">受理报修</el-button>
            <el-button type="danger" :icon="CircleClose" @click="openReject">驳回报修</el-button>
          </template>
          <template v-if="repair.status === 1">
            <el-button type="primary" :icon="User" @click="openAssign">分配负责人</el-button>
            <el-button type="warning" :icon="VideoPlay" @click="openStart">开始维修</el-button>
            <el-button :icon="EditPen" @click="openProgress">追加进度</el-button>
            <!-- ㉗ 先后发现新故障（同型号第二台也坏了）→ 管理员追加影响台数 -->
            <el-button @click="openFaultAdjust">调整影响台数</el-button>
          </template>
          <template v-if="repair.status === 2">
            <el-button :icon="EditPen" @click="openProgress">追加进度</el-button>
            <el-button @click="openFaultAdjust">调整影响台数</el-button>
            <el-button type="success" :icon="CircleCheck" @click="openComplete">确认维修完成</el-button>
          </template>
        </div>

        <!-- 报修信息卡：两列描述项 -->
        <el-descriptions :column="2" border>
          <el-descriptions-item label="报修人">
            {{ repair.reporter_name }}（{{ repair.reporter_account }}）
          </el-descriptions-item>
          <el-descriptions-item label="报修设备">{{ repair.equipment_name }}</el-descriptions-item>
          <el-descriptions-item label="所属实验室">{{ repair.lab_name }}</el-descriptions-item>
          <el-descriptions-item label="故障类型">{{ repair.fault_type }}</el-descriptions-item>
          <el-descriptions-item label="优先级">
            <el-tag :type="repair.priority === 1 ? 'danger' : 'info'" size="small">
              {{ repair.priority === 1 ? '紧急' : '普通' }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="维修负责人">
            {{ repair.assignee_name || '未分配' }}
          </el-descriptions-item>
          <!-- ㉗ 影响台数：故障 X 台 / 库存 Y 台（部分停用，管理员受理时填写） -->
          <el-descriptions-item label="影响台数">
            {{ faultCount }} 台
            <span style="font-size: 12px; color: #909399">（该型号库存 {{ equipmentQuantity }} 台）</span>
          </el-descriptions-item>
          <el-descriptions-item label="故障描述" :span="2">
            <span style="white-space: pre-wrap">{{ repair.description }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="提交时间">{{ formatTime(repair.create_time) }}</el-descriptions-item>
          <el-descriptions-item label="受理时间">
            {{ repair.accepted_at ? formatTime(repair.accepted_at) : '—' }}
          </el-descriptions-item>
          <el-descriptions-item v-if="repair.accept_remark" label="受理说明" :span="2">
            {{ repair.accept_remark }}
          </el-descriptions-item>
          <!-- 驳回单：原因必须展示 -->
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

        <!-- ㉗·续 追加报修区：本单名下其他学生提交的追加单（撞单转来的）。
             待确认追加（5）给"采纳/驳回"两按钮——采纳把 fault_count 合并进
             原单（超库存后端 400）、驳回写原因通知追加学生；已并入（6）只展示。
             原单待受理（0）时追加单同样列在这里——管理员受理前就能看到 -->
        <div v-if="appends.length" style="margin-top: 24px">
          <div style="font-size: 14px; font-weight: bold; color: #303133; margin-bottom: 12px">
            追加报修（{{ appends.length }}）
          </div>
          <div
            v-for="ap in appends"
            :key="ap.id"
            style="
              display: flex;
              align-items: flex-start;
              justify-content: space-between;
              gap: 16px;
              padding: 14px 16px;
              margin-bottom: 10px;
              background-color: #f8fafc;
              border: 1px solid #e4e7ed;
              border-radius: 8px;
            "
          >
            <div style="flex: 1; min-width: 0">
              <div style="font-size: 14px; color: #303133; margin-bottom: 6px">
                <span style="font-weight: bold">#{{ ap.id }}</span>
                <span style="color: #606266; margin-left: 8px">
                  {{ ap.reporter_name }}（{{ ap.reporter_account }}）
                </span>
                <el-tag
                  :type="STATUS_MAP[ap.status]?.type || 'info'"
                  :effect="STATUS_MAP[ap.status]?.effect || 'light'"
                  size="small"
                  style="margin-left: 8px"
                >
                  {{ STATUS_MAP[ap.status]?.text || '未知' }}
                </el-tag>
              </div>
              <div style="font-size: 13px; color: #606266; margin-bottom: 4px">
                {{ ap.fault_type }} · 影响 {{ ap.fault_count ?? 1 }} 台 · {{ formatTime(ap.create_time) }}
              </div>
              <div style="font-size: 13px; color: #909399; white-space: pre-wrap">
                {{ ap.description }}
              </div>
            </div>
            <div v-if="ap.status === 5" style="display: flex; gap: 8px; flex-shrink: 0">
              <el-button
                type="primary"
                size="small"
                :disabled="![1, 2].includes(repair.status)"
                @click="handleAcceptAppend(ap)"
              >
                采纳
              </el-button>
              <el-button type="danger" size="small" @click="handleRejectAppend(ap)">驳回</el-button>
            </div>
          </div>
        </div>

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

        <!-- 维修时间线：与学生详情同款（repair_log 是 append-only 事实源，
             操作人姓名由后端 join 查出） -->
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
      <el-empty v-else-if="!loading" description="报修单不存在" />
    </div>

    <!-- ==================== 受理弹窗 ==================== -->
    <el-dialog
      v-model="acceptVisible"
      title="受理报修"
      width="520px"
      :close-on-click-modal="false"
    >
      <el-form ref="acceptFormRef" :model="acceptForm" label-width="110px">
        <el-form-item label="受理说明">
          <el-input
            v-model="acceptForm.acceptRemark"
            type="textarea"
            :rows="2"
            maxlength="255"
            placeholder="受理说明（可选，如：已联系厂商）"
          />
        </el-form-item>
        <el-form-item label="维修负责人">
          <el-select
            v-model="acceptForm.assigneeId"
            placeholder="可选，受理后也可单独分配"
            clearable
            filterable
            style="width: 100%"
          >
            <el-option
              v-for="u in userOptions"
              :key="u.id"
              :label="`${u.name}（${u.account}）`"
              :value="u.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="优先级">
          <el-radio-group v-model="acceptForm.priority">
            <el-radio :value="0">普通</el-radio>
            <el-radio :value="1">紧急</el-radio>
          </el-radio-group>
        </el-form-item>
        <!-- 设备需停用：默认勾选（fail-closed——故障设备默认不该继续可预约，
             管理员判断"不影响使用"时显式取消）；勾选时设备置停用且停用原因=本单 -->
        <!-- ㉗·续 部分停用联动：影响台数扣满库存才整型号下线；部分停用时
             开关置灰（设备状态不动，剩余台数照常可约，预约侧按有效库存扣减） -->
        <el-form-item label="设备需停用">
          <el-switch
            v-model="acceptForm.disableEquipment"
            :disabled="(acceptForm.faultCount ?? 1) < equipmentQuantity"
          />
          <span style="font-size: 12px; color: #909399; margin-left: 10px">
            {{ (acceptForm.faultCount ?? 1) >= equipmentQuantity
              ? '影响台数已扣满库存，勾选后整型号立即不可预约'
              : '影响台数未扣满库存：仅部分停用，不整型号下线，剩余台数照常可约' }}
          </span>
        </el-form-item>
        <!-- ㉗ 影响台数（部分停用）：同型号 quantity>1 台时通常只坏其中几台。
             受理填的台数直接扣预约侧有效库存（quantity - fault_count），
             扣满库存=整型号不可约；不勾停用也按此扣减（受理即挡预约） -->
        <el-form-item label="影响台数">
          <el-input-number
            v-model="acceptForm.faultCount"
            :min="1"
            :max="equipmentQuantity || 1"
            :step="1"
            step-strictly
            style="width: 140px"
          />
          <span style="font-size: 12px; color: #909399; margin-left: 10px">
            该型号共 {{ equipmentQuantity }} 台，故障几台填几台（默认 1 台）
          </span>
        </el-form-item>
        <!-- ㉖ 受理前波及提示：该设备未开始的预约（待审核+已通过）。
             受理停用不取消这些预约，管理员受理前该看到自己会波及谁；
             且受理动作本身（无论勾选与否）即触发预约侧 repair_open 拦截 -->
        <el-alert
          v-if="pendingBookings > 0"
          type="info"
          :closable="false"
          show-icon
          class="accept-pending-tip"
        >
          <template #title>
            该设备当前有 {{ pendingBookings }} 条未开始的预约（含待审核）。
            受理停用不会取消已通过的预约，请酌情通知相关学生
          </template>
        </el-alert>
        <!-- ㉗·续 受理前追加单提醒：本单名下有待确认追加报修，受理后
             在页面"追加报修"区采纳（合并台数）或驳回，别漏处理 -->
        <el-alert
          v-if="pendingAppendsCount > 0"
          type="warning"
          :closable="false"
          show-icon
          class="accept-pending-tip"
        >
          <template #title>
            本单名下还有 {{ pendingAppendsCount }} 条待确认追加报修（其他同学提交），
            受理后请在"追加报修"区采纳或驳回
          </template>
        </el-alert>
      </el-form>
      <template #footer>
        <el-button @click="acceptVisible = false">取消</el-button>
        <el-button type="primary" @click="handleAccept">确认受理</el-button>
      </template>
    </el-dialog>

    <!-- ==================== 驳回弹窗 ==================== -->
    <el-dialog
      v-model="rejectVisible"
      title="驳回报修"
      width="480px"
      :close-on-click-modal="false"
    >
      <el-form ref="rejectFormRef" :model="rejectForm" :rules="rejectRules" label-width="90px">
        <el-form-item label="驳回原因" prop="rejectReason">
          <el-input
            v-model="rejectForm.rejectReason"
            type="textarea"
            :rows="3"
            maxlength="255"
            show-word-limit
            placeholder="驳回原因（必填，学生能看到）"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="rejectVisible = false">取消</el-button>
        <el-button type="danger" @click="handleReject">确认驳回</el-button>
      </template>
    </el-dialog>

    <!-- ==================== 分配负责人弹窗 ==================== -->
    <el-dialog
      v-model="assignVisible"
      title="分配维修负责人"
      width="480px"
      :close-on-click-modal="false"
    >
      <el-form ref="assignFormRef" :model="assignForm" :rules="assignRules" label-width="90px">
        <el-form-item label="负责人" prop="assigneeId">
          <el-select v-model="assignForm.assigneeId" placeholder="请选择维修负责人" filterable style="width: 100%">
            <el-option
              v-for="u in userOptions"
              :key="u.id"
              :label="`${u.name}（${u.account}）`"
              :value="u.id"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="assignVisible = false">取消</el-button>
        <el-button type="primary" @click="handleAssign">确认分配</el-button>
      </template>
    </el-dialog>

    <!-- ==================== 开始维修弹窗 ==================== -->
    <el-dialog
      v-model="startVisible"
      title="开始维修"
      width="480px"
      :close-on-click-modal="false"
    >
      <el-form ref="startFormRef" :model="startForm" label-width="90px">
        <el-form-item label="进度说明">
          <el-input
            v-model="startForm.content"
            type="textarea"
            :rows="3"
            maxlength="1000"
            placeholder="开始维修的说明（可选，如：已领取配件，开始拆机）"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="startVisible = false">取消</el-button>
        <el-button type="warning" @click="handleStart">确认开始</el-button>
      </template>
    </el-dialog>

    <!-- ==================== 追加进度弹窗 ==================== -->
    <el-dialog
      v-model="progressVisible"
      title="追加维修进度"
      width="480px"
      :close-on-click-modal="false"
    >
      <el-form ref="progressFormRef" :model="progressForm" :rules="progressRules" label-width="90px">
        <el-form-item label="进度说明" prop="content">
          <el-input
            v-model="progressForm.content"
            type="textarea"
            :rows="3"
            maxlength="1000"
            show-word-limit
            placeholder="本次维修进展（必填，追加到时间线）"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="progressVisible = false">取消</el-button>
        <el-button type="primary" @click="handleProgress">确认追加</el-button>
      </template>
    </el-dialog>

    <!-- ==================== 确认完成弹窗 ==================== -->
    <el-dialog
      v-model="completeVisible"
      title="确认维修完成"
      width="520px"
      :close-on-click-modal="false"
    >
      <el-form ref="completeFormRef" :model="completeForm" :rules="completeRules" label-width="110px">
        <el-form-item label="维修结果" prop="repairResult">
          <el-input
            v-model="completeForm.repairResult"
            type="textarea"
            :rows="4"
            maxlength="2000"
            show-word-limit
            placeholder="最终维修结果（必填，学生能看到）"
          />
        </el-form-item>
        <!-- 恢复可预约：默认勾选；只有"因本单停用"的设备才被恢复
             （人工停用绝不误恢复，后端条件更新保证） -->
        <el-form-item label="恢复可预约">
          <el-switch v-model="completeForm.restoreEquipment" />
          <span style="font-size: 12px; color: #909399; margin-left: 10px">
            勾选后若设备因本单停用将自动恢复可预约
          </span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="completeVisible = false">取消</el-button>
        <el-button type="success" @click="handleComplete">确认完成</el-button>
      </template>
    </el-dialog>

    <!-- ==================== ㉗ 调整影响台数弹窗 ==================== -->
    <el-dialog
      v-model="faultAdjustVisible"
      title="调整影响台数"
      width="480px"
      :close-on-click-modal="false"
    >
      <el-form :model="faultAdjustForm" label-width="110px">
        <el-form-item label="影响台数">
          <el-input-number
            v-model="faultAdjustForm.faultCount"
            :min="1"
            :max="equipmentQuantity || 1"
            :step="1"
            step-strictly
            style="width: 140px"
          />
          <span style="font-size: 12px; color: #909399; margin-left: 10px">
            该型号共 {{ equipmentQuantity }} 台，当前 {{ faultCount }} 台
          </span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="faultAdjustVisible = false">取消</el-button>
        <el-button type="primary" @click="handleFaultAdjust">确认调整</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, CircleCheck, CircleClose, EditPen, User, VideoPlay } from '@element-plus/icons-vue'
import { ElLoading, ElMessage, ElMessageBox } from 'element-plus'
import {
  acceptAppendRepair,
  acceptRepair,
  addRepairProgress,
  adjustRepairFaultCount,
  assignRepair,
  completeRepair,
  getAdminRepairDetail,
  rejectRepair,
  startRepair
} from '@/api/repair'
import { getUserList } from '@/api/user'

const route = useRoute()
const router = useRouter()
const repairId = route.params.id

// 状态映射（和 repairadmin.vue 同一份，改的时候两处一起改；含 5/6 追加单两态）
const STATUS_MAP = {
  0: { text: '待受理', type: 'warning' },
  1: { text: '已受理', type: 'primary' },
  2: { text: '维修中', type: 'info', effect: 'dark' },
  3: { text: '已完成', type: 'success' },
  4: { text: '已驳回', type: 'danger' },
  5: { text: '待确认追加', type: 'warning', effect: 'light' },
  6: { text: '已并入', type: 'info' }
}

// 时间线动作映射（和学生详情同一份）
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
// ㉗·续 追加报修单列表（仅管理端返回）：追加区展示 + 受理弹窗待确认计数
const appends = ref([])
// ㉖ 该设备未开始的预约数（受理弹窗波及提示；学生端不显示此组件，拿到也无害）
const pendingBookings = ref(0)
// ㉗ 影响台数与设备库存（详情展示 + 受理弹窗 el-input-number 的 max）
const faultCount = ref(0)
const equipmentQuantity = ref(0)
const loading = ref(false)

// 负责人候选：用户列表（不建独立维修人员角色，assignee 指向任意 user）
const userOptions = ref([])

// ==================== 六个动作弹窗的状态与表单 ====================
const acceptVisible = ref(false)
const acceptFormRef = ref()
const acceptForm = reactive({ acceptRemark: '', assigneeId: null, priority: 0, disableEquipment: true, faultCount: 1 })

const rejectVisible = ref(false)
const rejectFormRef = ref()
const rejectForm = reactive({ rejectReason: '' })
const rejectRules = {
  rejectReason: [{ required: true, message: '请填写驳回原因', trigger: 'blur' }]
}

const assignVisible = ref(false)
const assignFormRef = ref()
const assignForm = reactive({ assigneeId: null })
const assignRules = {
  assigneeId: [{ required: true, message: '请选择维修负责人', trigger: 'change' }]
}

const startVisible = ref(false)
const startFormRef = ref()
const startForm = reactive({ content: '' })

const progressVisible = ref(false)
const progressFormRef = ref()
const progressForm = reactive({ content: '' })
const progressRules = {
  content: [{ required: true, message: '请填写进度说明', trigger: 'blur' }]
}

const completeVisible = ref(false)
const completeFormRef = ref()
const completeForm = reactive({ repairResult: '', restoreEquipment: true })
const completeRules = {
  repairResult: [{ required: true, message: '请填写维修结果', trigger: 'blur' }]
}

// ㉗ 调整影响台数（先后发现新故障：管理员追加台数，预约侧有效库存同步扣减）
const faultAdjustVisible = ref(false)
const faultAdjustForm = reactive({ faultCount: 1 })

/** 后端时间格式 "2026-11-11T14:00:00" → 页面显示 "2026-11-11 14:00:00" */
function formatTime(value) {
  return String(value || '')
    .slice(0, 19)
    .replace('T', ' ')
}

/** 拉详情：主单 + 时间线 + 图片 + 追加报修单（管理端） */
async function loadDetail() {
  loading.value = true
  try {
    const res = await getAdminRepairDetail(repairId)
    repair.value = res.data.repair
    logs.value = res.data.logs || []
    images.value = res.data.images || []
    appends.value = res.data.appends || []
    pendingBookings.value = res.data.pending_bookings ?? 0
    faultCount.value = res.data.fault_count ?? 0
    equipmentQuantity.value = res.data.equipment_quantity ?? 0
  } catch {
    // 失败（404 不存在等）：响应拦截器已经统一弹过提示
    repair.value = null
  } finally {
    loading.value = false
  }
}

/** 拉负责人候选用户列表（失败静默：下拉为空，不阻断弹窗打开） */
async function loadUserOptions() {
  try {
    const res = await getUserList({ page: 1, page_size: 100 })
    userOptions.value = res.data.items || []
  } catch {
    // 拦截器已弹提示
  }
}

/** 动作完成后的统一收尾：equipment_hint 非空=联动提示（受理停用/完成恢复
 *  条件不命中时后端给的说明），弹完再刷新详情（状态/时间线当场更新） */
function afterAction(res) {
  if (res?.data?.equipment_hint) {
    ElMessage.warning(res.data.equipment_hint)
  }
  loadDetail()
}

// ==================== 六个动作 ====================

/** 待确认追加数（受理弹窗提醒 + 追加区徽标用） */
const pendingAppendsCount = computed(() =>
  appends.value.filter((ap) => ap.status === 5).length
)

/** ㉗·续 采纳追加报修：原单 1/2 态才能合并（后端校验兜底）。
 *  确认框说明合并影响（原单台数 + 追加台数），成功刷新详情 */
async function handleAcceptAppend(ap) {
  try {
    await ElMessageBox.confirm(
      `将把追加单 #${ap.id} 的 ${ap.fault_count ?? 1} 台影响台数合并进本单` +
        `（${faultCount.value} → ${faultCount.value + (ap.fault_count ?? 1)} 台），确认采纳？`,
      '采纳追加报修',
      { type: 'warning', confirmButtonText: '确认采纳', cancelButtonText: '取消' }
    )
  } catch {
    return // 用户取消
  }
  const loading = ElLoading.service({
    lock: true,
    text: '正在采纳...',
    background: 'rgba(255, 255, 255, 0.7)'
  })
  try {
    await acceptAppendRepair(repairId, ap.id)
    ElMessage.success('已采纳追加报修，影响台数已合并')
    loadDetail()
  } catch {
    // 失败（超库存/状态已流转等）：拦截器已弹具体提示
  } finally {
    loading.close()
  }
}

/** ㉗·续 驳回追加报修：复用驳回接口（追加单 5→4），原因必填弹输入框 */
async function handleRejectAppend(ap) {
  let reason
  try {
    const res = await ElMessageBox.prompt('驳回原因（必填，追加学生能看到）', '驳回追加报修', {
      confirmButtonText: '确认驳回',
      cancelButtonText: '取消',
      inputValidator: (v) => (v && v.trim() ? true : '请填写驳回原因')
    })
    reason = res.value.trim()
  } catch {
    return // 用户取消
  }
  const loading = ElLoading.service({
    lock: true,
    text: '正在驳回...',
    background: 'rgba(255, 255, 255, 0.7)'
  })
  try {
    await rejectRepair(ap.id, { reject_reason: reason })
    ElMessage.success('已驳回追加报修')
    loadDetail()
  } catch {
    // 失败：拦截器已弹提示
  } finally {
    loading.close()
  }
}

function openAccept() {
  acceptForm.acceptRemark = ''
  acceptForm.assigneeId = null
  acceptForm.priority = repair.value?.priority ?? 0
  acceptForm.disableEquipment = true
  acceptForm.faultCount = 1 // ㉗ 默认 1 台；同型号多台时管理员按实际故障数改
  acceptFormRef.value?.clearValidate()
  acceptVisible.value = true
  // 负责人候选用户列表（受理时可直接分配；openAssign 也会拉，幂等刷新）
  loadUserOptions()
}

async function handleAccept() {
  const loading = ElLoading.service({
    lock: true,
    text: '正在受理...',
    background: 'rgba(255, 255, 255, 0.7)'
  })
  try {
    const res = await acceptRepair(repairId, {
      accept_remark: acceptForm.acceptRemark || null,
      assignee_id: acceptForm.assigneeId,
      priority: acceptForm.priority,
      disable_equipment: acceptForm.disableEquipment,
      fault_count: acceptForm.faultCount ?? 1
    })
    ElMessage.success('已受理')
    acceptVisible.value = false
    afterAction(res)
  } catch {
    // 失败（状态已流转等）：响应拦截器已经弹过具体提示
  } finally {
    loading.close()
  }
}

function openReject() {
  rejectForm.rejectReason = ''
  rejectFormRef.value?.clearValidate()
  rejectVisible.value = true
}

async function handleReject() {
  try {
    await rejectFormRef.value.validate()
  } catch {
    return
  }
  const loading = ElLoading.service({
    lock: true,
    text: '正在驳回...',
    background: 'rgba(255, 255, 255, 0.7)'
  })
  try {
    await rejectRepair(repairId, { reject_reason: rejectForm.rejectReason })
    ElMessage.success('已驳回')
    rejectVisible.value = false
    loadDetail()
  } catch {
    // 失败：拦截器已弹提示
  } finally {
    loading.close()
  }
}

function openAssign() {
  assignForm.assigneeId = null
  assignFormRef.value?.clearValidate()
  assignVisible.value = true
  loadUserOptions()
}

async function handleAssign() {
  try {
    await assignFormRef.value.validate()
  } catch {
    return
  }
  const loading = ElLoading.service({
    lock: true,
    text: '正在分配...',
    background: 'rgba(255, 255, 255, 0.7)'
  })
  try {
    await assignRepair(repairId, { assignee_id: assignForm.assigneeId })
    ElMessage.success('已分配维修负责人')
    assignVisible.value = false
    loadDetail()
  } catch {
    // 失败：拦截器已弹提示
  } finally {
    loading.close()
  }
}

function openStart() {
  startForm.content = ''
  startFormRef.value?.clearValidate()
  startVisible.value = true
}

async function handleStart() {
  const loading = ElLoading.service({
    lock: true,
    text: '正在开始维修...',
    background: 'rgba(255, 255, 255, 0.7)'
  })
  try {
    await startRepair(repairId, { content: startForm.content || null })
    ElMessage.success('已开始维修')
    startVisible.value = false
    loadDetail()
  } catch {
    // 失败：拦截器已弹提示
  } finally {
    loading.close()
  }
}

function openProgress() {
  progressForm.content = ''
  progressFormRef.value?.clearValidate()
  progressVisible.value = true
}

async function handleProgress() {
  try {
    await progressFormRef.value.validate()
  } catch {
    return
  }
  const loading = ElLoading.service({
    lock: true,
    text: '正在追加进度...',
    background: 'rgba(255, 255, 255, 0.7)'
  })
  try {
    await addRepairProgress(repairId, { content: progressForm.content })
    ElMessage.success('进度已追加')
    progressVisible.value = false
    loadDetail()
  } catch {
    // 失败：拦截器已弹提示
  } finally {
    loading.close()
  }
}

/** ㉗ 调整影响台数：打开时回填当前值（详情 fault_count），上限=设备库存 */
function openFaultAdjust() {
  faultAdjustForm.faultCount = faultCount.value || 1
  faultAdjustVisible.value = true
}

async function handleFaultAdjust() {
  const loading = ElLoading.service({
    lock: true,
    text: '正在调整影响台数...',
    background: 'rgba(255, 255, 255, 0.7)'
  })
  try {
    await adjustRepairFaultCount(repairId, { fault_count: faultAdjustForm.faultCount ?? 1 })
    ElMessage.success('已调整影响台数')
    faultAdjustVisible.value = false
    loadDetail()
  } catch {
    // 失败（状态已流转/超库存）：拦截器已弹具体提示
  } finally {
    loading.close()
  }
}

function openComplete() {
  completeForm.repairResult = ''
  completeForm.restoreEquipment = true
  completeFormRef.value?.clearValidate()
  completeVisible.value = true
}

async function handleComplete() {
  try {
    await completeFormRef.value.validate()
  } catch {
    return
  }
  const loading = ElLoading.service({
    lock: true,
    text: '正在确认完成...',
    background: 'rgba(255, 255, 255, 0.7)'
  })
  try {
    const res = await completeRepair(repairId, {
      repair_result: completeForm.repairResult,
      restore_equipment: completeForm.restoreEquipment
    })
    ElMessage.success('维修已完成')
    completeVisible.value = false
    afterAction(res)
  } catch {
    // 失败：拦截器已弹提示
  } finally {
    loading.close()
  }
}

/** 返回报修管理列表 */
function goBack() {
  router.push('/manager/repairadmin')
}

onMounted(() => {
  loadDetail()
})
</script>

<style scoped>
/* ㉖ 受理弹窗波及提示：与表单区拉开间距 */
.accept-pending-tip {
  margin-bottom: 18px;
}
</style>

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
      <!-- 状态：1=正常、0=停用。㉗·续 三元展示——有未结束工单的维修中台数
           （repair_fault_count>0）显示"部分停用（X 台维修中）"，学生/管理两端
           同一事实源；全坏/人工停用才整型号"停用" -->
      <el-table-column label="状态" min-width="150" align="center">
        <template #default="{ row }">
          <el-tag v-if="row.status !== 1" type="info">停用</el-tag>
          <el-tag v-else-if="(row.repair_fault_count ?? 0) > 0" type="warning">
            部分停用（{{ row.repair_fault_count }} 台维修中）
          </el-tag>
          <el-tag v-else type="success">正常</el-tag>
        </template>
      </el-table-column>
      <!-- 说明：超长时单行省略 + 鼠标悬停气泡看全文 -->
      <el-table-column prop="description" label="说明" min-width="220" show-overflow-tooltip />
      <!-- 操作：预约这台设备（ReserveDialog 的 type=equ 模式）。
           停用设备、无库存、维修占满全部台数时禁用预约按钮，后端还会再校验一次兜底。
           ㉕ 报修：任何状态的设备都可报修（设备坏了/疑似坏了都能报，
           后端一设备一未结束工单约束），弹窗走下方报修表单 -->
      <el-table-column label="操作" width="150" align="center">
        <template #default="{ row }">
          <el-button
            type="primary"
            link
            :icon="Calendar"
            :disabled="row.status !== 1 || row.quantity <= 0
              || row.quantity - (row.repair_fault_count ?? 0) <= 0"
            @click="openBookingDialog(row)"
          >
            预约
          </el-button>
          <el-button type="warning" link :icon="Tools" @click="openRepairDialog(row)">
            报修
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

    <!-- ㉕ 报修设备弹窗：故障类型预设中文值下拉 + 描述 + 优先级 + 图片（最多 3 张）。
         图片"选完立刻上传"（equ.vue 同款写法），提交报修时才把 file_ids 挂到
         报修单上（后端只挂"本人上传且未挂过单"的图）。同设备已有未结束报修单
         时后端 400 带工单号，拦截器弹提示 -->
    <el-dialog
      :model-value="repairDialogVisible"
      title="报修设备"
      width="560px"
      :close-on-click-modal="false"
      @update:model-value="repairDialogVisible = $event"
      @open="onRepairOpen"
    >
      <el-form ref="repairFormRef" :model="repairForm" :rules="repairRules" label-width="90px">
        <el-form-item label="报修设备">
          <span style="color: #303133">
            {{ repairTarget.name }}（{{ repairTarget.labName }}）
          </span>
        </el-form-item>
        <el-form-item label="故障类型" prop="faultType">
          <el-select v-model="repairForm.faultType" placeholder="请选择故障类型" style="width: 100%">
            <el-option
              v-for="t in FAULT_TYPES"
              :key="t"
              :label="t"
              :value="t"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="故障描述" prop="description">
          <el-input
            v-model="repairForm.description"
            type="textarea"
            :rows="4"
            maxlength="1000"
            show-word-limit
            placeholder="请描述故障现象（5-1000 字）：什么操作下出现、报错信息、发生时间等"
          />
        </el-form-item>
        <!-- ㉗·续 影响台数：同型号多台时学生报坏了几台就填几台（缺省 1，
             上限=该型号库存）。撞上他人未结束工单时本单转为追加报修单，
             这个数是管理员采纳时合并进原单的台数 -->
        <el-form-item label="影响台数">
          <el-input-number
            v-model="repairForm.faultCount"
            :min="1"
            :max="repairTarget.quantity"
            style="width: 160px"
          />
          <span style="font-size: 12px; color: #909399; margin-left: 12px">
            同型号共 {{ repairTarget.quantity }} 台，坏了几台填几台
          </span>
        </el-form-item>
        <el-form-item label="优先级">
          <el-radio-group v-model="repairForm.priority">
            <el-radio :value="0">普通</el-radio>
            <el-radio :value="1">紧急</el-radio>
          </el-radio-group>
        </el-form-item>
        <!-- 图片：picture-card 卡片式上传（最多 3 张，选完立刻上传拿 file id）。
             后端 FileService 只收 jpg/jpeg/png/webp/gif -->
        <el-form-item label="故障图片">
          <div v-loading="imgUploading" style="display: flex; align-items: center">
            <el-upload
              :show-file-list="false"
              list-type="picture-card"
              accept="image/*"
              :http-request="handleRepairImgUpload"
            >
              <el-icon><Plus /></el-icon>
            </el-upload>
            <span style="font-size: 12px; color: #909399; margin-left: 12px">
              选图即传，最多 3 张（当前 {{ repairImages.length }} 张）
            </span>
          </div>
        </el-form-item>
        <!-- 已传图片缩略图列表：可预览、可移除 -->
        <div v-if="repairImages.length" style="display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px">
          <div v-for="img in repairImages" :key="img.id" style="position: relative">
            <el-image
              :src="img.url"
              :preview-src-list="[img.url]"
              fit="cover"
              preview-teleported
              style="width: 64px; height: 64px; border-radius: 4px"
            />
            <el-icon
              style="
                position: absolute;
                top: -6px;
                right: -6px;
                font-size: 18px;
                color: #f56c6c;
                cursor: pointer;
                background: #fff;
                border-radius: 50%;
              "
              @click="removeRepairImage(img)"
            >
              <CircleCloseFilled />
            </el-icon>
          </div>
        </div>
      </el-form>
      <template #footer>
        <el-button @click="repairDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleRepairSubmit">提交报修</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ArrowLeft, Calendar, CircleCloseFilled, Picture, Plus, Tools } from '@element-plus/icons-vue'
import { ElLoading, ElMessage } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import ReserveDialog from '@/components/ReserveDialog.vue'
import { getEquipmentList } from '@/api/equipment'
import { getStudentLabById } from '@/api/lab'
import { submitRepair } from '@/api/repair'
import { uploadFile } from '@/api/file'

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

// ==================== ㉕ 报修设备弹窗 ====================

// 故障类型预设中文值（和后端 RepairCreateRequest 注释一致：服务端只做长度
// 校验不做枚举白名单，新类型加进这里即可，后端不用跟着发版）
const FAULT_TYPES = ['无法启动', '功能异常', '硬件损坏', '网络连接异常', '配件缺失', '其他']

const repairDialogVisible = ref(false)
const repairTarget = ref({})
const repairFormRef = ref()
const repairForm = reactive({ faultType: '', description: '', priority: 0, faultCount: 1 })
// 已上传图片（选图即传，这里只记 id + url 用于缩略图/提交）
const repairImages = ref([])
const imgUploading = ref(false)

const repairRules = {
  faultType: [{ required: true, message: '请选择故障类型', trigger: 'change' }],
  description: [
    { required: true, message: '请填写故障描述', trigger: 'blur' },
    { min: 5, max: 1000, message: '故障描述需 5-1000 字', trigger: 'blur' }
  ]
}

/** 打开报修弹窗：行里已有设备名和 lab_* 字段，直接组装（同 openBookingDialog） */
function openRepairDialog(row) {
  repairTarget.value = {
    id: row.id,
    name: row.name,
    labName: row.lab_name,
    quantity: row.quantity ?? 1
  }
  repairDialogVisible.value = true
}

/** 弹窗打开时重置表单和图片（@open 触发时内容已渲染，repairFormRef 可用） */
function onRepairOpen() {
  repairForm.faultType = ''
  repairForm.description = ''
  repairForm.priority = 0
  repairForm.faultCount = 1
  repairImages.value = []
  repairFormRef.value?.clearValidate()
}

/** 选图即传（equ.vue 的 handleImgUpload 同款）：成功记下 id/url 进缩略图列表。
 *  超过 3 张由 el-upload 的 on-exceed 拦住（在下面 handleRepairSubmit 前体验层提示） */
async function handleRepairImgUpload(options) {
  if (repairImages.value.length >= 3) {
    ElMessage.warning('最多上传 3 张图片')
    return
  }
  imgUploading.value = true
  try {
    const res = await uploadFile(options.file)
    repairImages.value.push({ id: res.data.id, url: res.data.url })
  } catch {
    // 上传失败（非图片扩展名等）：响应拦截器已经弹过具体提示
  } finally {
    imgUploading.value = false
  }
}

/** 移除已传图片（文件记录留在 file 表，与 equ.vue 的取舍一致，留给文件管理回收） */
function removeRepairImage(img) {
  repairImages.value = repairImages.value.filter((i) => i.id !== img.id)
}

/** 提交报修：校验 → file_ids 只传 id 列表 → 调后端。
 *  同设备已有未结束报修单时分两种：撞上自己的工单 → 后端 400 带工单号
 *  （拦截器弹提示）；撞上别人的 → 后端转成追加报修单（status=5）挂到
 *  原单下，成功文案提示"已转追加、等管理员确认" */
async function handleRepairSubmit() {
  try {
    await repairFormRef.value.validate()
  } catch {
    return
  }

  const loading = ElLoading.service({
    lock: true,
    text: '正在提交报修...',
    background: 'rgba(255, 255, 255, 0.7)'
  })

  try {
    const res = await submitRepair({
      equipment_id: repairTarget.value.id,
      fault_type: repairForm.faultType,
      description: repairForm.description,
      priority: repairForm.priority,
      fault_count: repairForm.faultCount,
      file_ids: repairImages.value.length ? repairImages.value.map((i) => i.id) : null
    })
    if (res.data?.status === 5) {
      ElMessage.success('该设备已有其他同学的报修单处理中，你的报修已转为追加单，待管理员确认后并入')
    } else {
      ElMessage.success('报修已提交，请到「我的报修」查看处理进度')
    }
    repairDialogVisible.value = false
  } catch {
    // 失败（重复报修 400 带工单号等）：响应拦截器已经弹过具体提示
  } finally {
    loading.close()
  }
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

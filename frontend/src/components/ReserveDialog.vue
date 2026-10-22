<template>
  <!-- 预约弹窗（公共组件）：实验室卡片（type=lab）和设备行（type=equ）两处复用。
       时间合法性（结束晚于开始、不早于今天、在开放时间内、同时段冲突）
       由后端校验，前端只做必填和"结束晚于开始"的体验层提示 -->
  <el-dialog
    :model-value="visible"
    :title="target.type === 'equ' ? '预约设备' : '预约实验室'"
    width="460px"
    :close-on-click-modal="false"
    @update:model-value="emit('update:visible', $event)"
    @open="onOpen"
  >
    <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
      <!-- 预约对象：设备模式显示"设备名（实验室名）"，实验室模式只显示实验室名 -->
      <el-form-item :label="target.type === 'equ' ? '预约设备' : '预约实验室'">
        <span style="color: #303133">
          {{ target.name }}<template v-if="target.type === 'equ'">（{{ target.labName }}）</template>
        </span>
      </el-form-item>
      <el-form-item label="预约日期" prop="bookDate">
        <el-date-picker
          v-model="form.bookDate"
          type="date"
          value-format="YYYY-MM-DD"
          placeholder="请选择日期"
          style="width: 100%"
          :disabled-date="disablePastDate"
        />
      </el-form-item>
      <el-form-item label="时间段" prop="startTime">
        <div style="display: flex; align-items: center">
          <el-time-picker
            v-model="form.startTime"
            format="HH:mm"
            value-format="HH:mm"
            placeholder="开始时间"
            style="width: 150px"
          />
          <span style="margin: 0 8px; color: #909399">至</span>
          <el-time-picker
            v-model="form.endTime"
            format="HH:mm"
            value-format="HH:mm"
            placeholder="结束时间"
            style="width: 150px"
          />
        </div>
      </el-form-item>
      <el-form-item label="备注">
        <el-input
          v-model="form.remark"
          type="textarea"
          :rows="2"
          maxlength="255"
          placeholder="预约用途（可选）"
        />
      </el-form-item>
      <el-form-item label=" ">
        <span style="font-size: 12px; color: #909399">
          开放时间 {{ target.openTime }} - {{ target.closeTime }}，时段需在该范围内；
          整间与设备互斥，同一时段本人仅可预约一条
        </span>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="emit('update:visible', false)">取消</el-button>
      <el-button type="primary" @click="handleSubmit">确认预约</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { ElLoading, ElMessage } from 'element-plus'
import { createBooking } from '@/api/booking'

/**
 * target 约定（父页面组装好塞进来）：
 *   { type: 'lab' | 'equ', id, name, labId, labName, openTime, closeTime }
 *   · lab 模式：id == labId == 实验室 id，name == labName == 实验室名
 *     （id/labId 冗余是为了组件里逻辑统一，不用分支写两套）
 *   · equ 模式：id = 设备 id，name = 设备名，labId/labName/openTime/
 *     closeTime 取设备行的 lab_* 字段（设备列表接口已 join 返回，不用再调接口）
 */
const props = defineProps({
  visible: { type: Boolean, default: false },
  target: { type: Object, default: () => ({}) }
})
const emit = defineEmits(['update:visible', 'success'])

const formRef = ref()
const form = reactive({ bookDate: '', startTime: '', endTime: '', remark: '' })

// 表单校验：只查必填，时间先后关系在提交函数里单独提示（和原 lablist 弹窗同款）
const rules = {
  bookDate: [{ required: true, message: '请选择预约日期', trigger: 'change' }],
  startTime: [{ required: true, message: '请选择开始时间', trigger: 'change' }],
  endTime: [{ required: true, message: '请选择结束时间', trigger: 'change' }]
}

/** 日期选择器禁用过去的日期：只允许今天及以后 */
function disablePastDate(d) {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  return d.getTime() < today.getTime()
}

/** 弹窗每次打开时重置输入 + 清掉上次校验红字。
 *  用 @open 而不是 watch visible 的原因：el-dialog 的 open 事件触发时
 *  内容已经渲染，formRef 可用；watch 在 visible 变 true 的那一帧 formRef
 *  可能还没挂上 */
function onOpen() {
  form.bookDate = ''
  form.startTime = ''
  form.endTime = ''
  form.remark = ''
  formRef.value?.clearValidate()
}

/** 确认预约：必填校验 → 结束晚于开始 → 调后端。
 *  设备预约带 equipment_id；实验室预约显式传 null（= 约整间实验室）。
 *  时段冲突、超出开放时间等失败由响应拦截器弹具体提示 */
async function handleSubmit() {
  // 1. 必填校验：没填会中止并标红
  try {
    await formRef.value.validate()
  } catch {
    return
  }

  // 2. 体验层校验：结束时间必须晚于开始时间（后端还会再查一次，双保险）
  if (form.endTime <= form.startTime) {
    ElMessage.warning('结束时间必须晚于开始时间')
    return
  }

  // 3. 全屏 loading 遮罩挡重复点击
  const loading = ElLoading.service({
    lock: true,
    text: '正在提交预约...',
    background: 'rgba(255, 255, 255, 0.7)'
  })

  try {
    await createBooking({
      lab_id: props.target.labId,
      equipment_id: props.target.type === 'equ' ? props.target.id : null,
      book_date: form.bookDate,
      start_time: form.startTime,
      end_time: form.endTime,
      remark: form.remark || null
    })
    // 审核流：提交后是"待审核"，管理员通过后才算预约成功
    ElMessage.success('预约已提交，请等待管理员审核')
    emit('update:visible', false)
    emit('success') // 页面需要刷新时监听；lablist/labequ 当前无需刷新可不绑
  } catch {
    // 失败（时段冲突、超出开放时间等）：响应拦截器已经弹过具体提示
  } finally {
    loading.close()
  }
}
</script>

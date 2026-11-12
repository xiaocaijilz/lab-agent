<template>
  <!-- 整页白卡片：和实验室管理页同一套样式（白底 + 灰边框 + 淡阴影） -->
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
      <span style="font-size: 20px; font-weight: bold; color: #303133">设备列表管理</span>
    </div>

    <!-- 搜索栏：关键词同时模糊匹配名称/规格/说明/实验室名（后端 join Lab 处理）。
         关键词右边的下拉是"按实验室筛选"（精确匹配，和关键词是 AND 关系：
         选 A 实验室再搜"示波器" = A 实验室里的示波器）。下拉选项来自
         /api/lab/options——登录即可的轻量接口（见 api/lab.js 的 getLabOptions 注释）。
         本页是管理员专属（菜单 v-if + 路由 requiresAdmin + 后端写接口
         require_admin 三层拦截），学生看实验室的设备走实验室列表页
         （lablist.vue）卡片上的"查看设备"（labequ.vue，只读）。
         按钮顺序和其它列表页保持一致：搜索 → 新增 → 重置 -->
    <div style="display: flex; align-items: center; margin-bottom: 16px">
      <el-input
        v-model="keyword"
        placeholder="输入名称/规格/说明/实验室名搜索"
        clearable
        style="width: 320px; margin-right: 12px"
        @keyup.enter="handleSearch"
      />
      <!-- 实验室筛选下拉：选中立即刷新（@change 直接搜），clearable 清空=查全部。
           labOptions 进页面时就加载好（onMounted） -->
      <el-select
        v-model="labId"
        placeholder="按实验室筛选"
        clearable
        style="width: 200px; margin-right: 12px"
        @change="handleSearch"
      >
        <el-option v-for="lab in labOptions" :key="lab.id" :label="lab.name" :value="lab.id" />
      </el-select>
      <el-button type="primary" :icon="Search" @click="handleSearch">搜索</el-button>
      <el-button type="success" :icon="Plus" @click="openAddDialog">新增设备</el-button>
      <el-button :icon="RefreshLeft" @click="handleReset">重置</el-button>
    </div>

    <!-- 设备管理表格（v-loading 在请求期间盖转圈遮罩） -->
    <el-table v-loading="loading" :data="list" style="width: 100%">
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
      <!-- 所属实验室：后端 join Lab 查出来的 lab_name，管理员看名字更直观 -->
      <el-table-column prop="lab_name" label="所属实验室" min-width="130" />
      <el-table-column prop="spec" label="规格" min-width="130" />
      <!-- 数量：0=无库存（和 models/equipment.py 的字段注释约定一致） -->
      <el-table-column label="数量" width="90" align="center">
        <template #default="{ row }">{{ row.quantity }} 台</template>
      </el-table-column>
      <!-- 说明：超长时单行省略 + 鼠标悬停气泡看全文 -->
      <el-table-column prop="description" label="说明" min-width="220" show-overflow-tooltip />
      <!-- 状态：1=正常、0=停用。㉗·续 三元展示——有未结束工单的维修中台数
           （repair_fault_count>0）显示"部分停用（X 台维修中）"，与学生端同一
           事实源；全坏/人工停用才整型号"停用" -->
      <el-table-column label="状态" min-width="150" align="center">
        <template #default="{ row }">
          <el-tag v-if="row.status !== 1" type="info">停用</el-tag>
          <el-tag v-else-if="(row.repair_fault_count ?? 0) > 0" type="warning">
            部分停用（{{ row.repair_fault_count }} 台维修中）
          </el-tag>
          <el-tag v-else type="success">正常</el-tag>
        </template>
      </el-table-column>
      <!-- 创建时间：后端 ISO 串 "2026-10-19T12:34:56" → "2026-10-19 12:34:56" -->
      <el-table-column label="创建时间" width="170">
        <template #default="{ row }">
          {{ formatTime(row.create_time) }}
        </template>
      </el-table-column>
      <el-table-column label="操作" width="150" align="center" fixed="right">
        <template #default="{ row }">
          <el-button type="primary" link :icon="Edit" @click="openEditDialog(row)">
            编辑
          </el-button>
          <el-button type="danger" link :icon="Delete" @click="handleDelete(row)"> 删除 </el-button>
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

    <!-- 新增 / 编辑共用一个弹窗：isEdit 决定标题、状态栏显隐和提交调哪个接口。
         close-on-click-modal=false：防误点弹窗外空白把填了一半的表单关掉 -->
    <el-dialog
      v-model="dialogVisible"
      :title="isEdit ? '编辑设备' : '新增设备'"
      width="520px"
      :close-on-click-modal="false"
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-width="80px">
        <!-- 所属实验室下拉：选项来自 /api/lab/options（登录即可的轻量接口，
             和搜索栏的筛选下拉同一份数据、进页面就加载）。弹窗打开时再
             刷新一次选项，保证刚新建的实验室也能立刻选到。
             已知取舍：选项是全量一次取回，实验室超过几百个时下拉会变长，
             教学项目够用，以后实验室多了再换成远程搜索 -->
        <el-form-item label="所属实验室" prop="labId">
          <el-select
            v-model="form.labId"
            v-loading="labLoading"
            placeholder="请选择所属实验室"
            style="width: 100%"
          >
            <el-option
              v-for="lab in labOptions"
              :key="lab.id"
              :label="lab.name"
              :value="lab.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="名称" prop="name">
          <el-input v-model="form.name" placeholder="请输入设备名称" />
        </el-form-item>
        <el-form-item label="规格" prop="spec">
          <el-input v-model="form.spec" placeholder="请输入规格型号" />
        </el-form-item>
        <el-form-item label="数量" prop="quantity">
          <!-- el-input-number：数字加减框，min/max 和后端 EquipmentCreate 的 ge/le 对齐 -->
          <el-input-number v-model="form.quantity" :min="0" :max="10000" style="width: 200px" />
        </el-form-item>
        <!-- 图片：el-upload 自定义上传（和资料页换头像同一套写法，走 uploadFile
             带 token、统一响应格式）。选完立刻上传到后端拿 /uploads/xxx 地址，
             填进 form.img；点"确定"保存时才真正写进设备记录。
             已知取舍：上传后取消弹窗，图片文件会留在 file 表里（记录的上传者
             是管理员本人），留给以后的"文件管理"功能统一回收 -->
        <el-form-item label="图片">
          <div v-loading="imgUploading" style="display: flex; align-items: center">
            <el-upload :show-file-list="false" accept="image/*" :http-request="handleImgUpload">
              <div v-if="form.img" style="cursor: pointer">
                <el-image
                  :src="form.img"
                  fit="cover"
                  style="width: 80px; height: 80px; border-radius: 4px"
                />
              </div>
              <div
                v-else
                style="
                  width: 80px;
                  height: 80px;
                  border: 1px dashed #c0c4cc;
                  border-radius: 4px;
                  display: flex;
                  flex-direction: column;
                  align-items: center;
                  justify-content: center;
                  color: #909399;
                  cursor: pointer;
                "
              >
                <el-icon style="font-size: 22px"><Plus /></el-icon>
                <span style="font-size: 12px; margin-top: 4px">上传图片</span>
              </div>
            </el-upload>
            <!-- 移除图片：清空 form.img，提交时空串发给后端转 null（= 清空） -->
            <el-button
              v-if="form.img"
              link
              type="danger"
              style="margin-left: 12px"
              @click="form.img = ''"
            >
              移除图片
            </el-button>
          </div>
        </el-form-item>
        <el-form-item label="说明" prop="description">
          <el-input
            v-model="form.description"
            type="textarea"
            :rows="3"
            maxlength="2000"
            show-word-limit
            placeholder="请输入设备说明（可选）"
          />
        </el-form-item>
        <!-- 状态只在编辑时出现：新增的设备一律默认正常（后端 EquipmentCreate 不收 status） -->
        <el-form-item v-if="isEdit" label="状态" prop="status">
          <el-select v-model="form.status" style="width: 100%">
            <el-option label="正常" :value="1" />
            <el-option label="停用" :value="0" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleSubmit">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { Delete, Edit, Picture, Plus, RefreshLeft, Search } from '@element-plus/icons-vue'
import { ElLoading, ElMessage, ElMessageBox } from 'element-plus'
import { uploadFile } from '@/api/file'
import { getLabOptions } from '@/api/lab'
import { createEquipment, deleteEquipment, getEquipmentList, updateEquipmentById } from '@/api/equipment'

// 列表三件套：当前页数据 / 总条数 / 加载状态
const list = ref([])
const total = ref(0)
const loading = ref(false)

// 查询条件：页码 / 每页条数 / 关键词 / 实验室筛选（发送时转成后端的 snake_case）。
// labId 是"按实验室筛选"下拉的选中值：空串/undefined = 不筛选（查全部），
// 选中的是实验室 id（number）
const page = ref(1)
const pageSize = ref(10)
const keyword = ref('')
const labId = ref('')

// ==================== 新增 / 编辑弹窗（共用一个） ====================

// 弹窗开关 + 编辑态标记：isEdit=false 是新增，true 是编辑
const dialogVisible = ref(false)
const isEdit = ref(false)

// 表单实例：调它的 validate() 方法做校验（和其它页同一套写法）
const formRef = ref()

// 表单数据：字段名 camelCase（前端约定），提交时手动转 snake_case。
// id 只在编辑时用（拼接口地址）；status 只在编辑弹窗里显示
const form = reactive({
  id: null,
  labId: null,
  name: '',
  spec: '',
  quantity: 1,
  img: '',
  description: '',
  status: 1
})

// 实验室下拉的选项 + 加载状态（打开弹窗时拉一次，见模板里的注释）
const labOptions = ref([])
const labLoading = ref(false)

// 图片上传中：给上传区盖转圈遮罩，挡住连点
const imgUploading = ref(false)

// 校验规则：必填项和后端 EquipmentCreate/EquipmentUpdate 的约束对齐
const rules = {
  labId: [{ required: true, message: '请选择所属实验室', trigger: 'change' }],
  name: [{ required: true, message: '请输入名称', trigger: 'blur' }],
  spec: [{ required: true, message: '请输入规格型号', trigger: 'blur' }],
  quantity: [{ required: true, message: '请输入数量', trigger: 'change' }],
  status: [{ required: true, message: '请选择状态', trigger: 'change' }]
}

/** 拉实验室下拉的选项：全量 id+name（取舍见模板注释）。
 *  走 /api/lab/options——轻量接口，不用把位置容量等字段拖过来 */
async function loadLabOptions() {
  labLoading.value = true
  try {
    const res = await getLabOptions()
    labOptions.value = res.data
  } catch {
    // 失败：响应拦截器已经弹过具体提示
  } finally {
    labLoading.value = false
  }
}

/** el-upload 的自定义上传：选完图片立刻上传，拿到 /uploads/xxx 地址填进 form.img。
 *  走自定义上传而不是 action 的原因和 profile.vue 换头像一致：
 *  带 token、统一响应格式、错误由拦截器统一弹提示 */
const handleImgUpload = async (options) => {
  imgUploading.value = true
  try {
    const res = await uploadFile(options.file)
    form.img = res.data.url
    ElMessage.success('图片已上传，保存后生效')
  } catch {
    // 上传失败：响应拦截器已经弹过具体提示
  } finally {
    imgUploading.value = false
  }
}

/** 打开新增弹窗：把表单恢复成初始值再开（上次填了一半的内容不能带到这次） */
function openAddDialog() {
  isEdit.value = false
  formRef.value?.resetFields()
  dialogVisible.value = true
  loadLabOptions()
}

/** 打开编辑弹窗：把表格这行的数据回填进表单（description/img 可能为 null，转空串显示） */
function openEditDialog(row) {
  isEdit.value = true
  form.id = row.id
  form.labId = row.lab_id
  form.name = row.name
  form.spec = row.spec
  form.quantity = row.quantity
  form.img = row.img ?? ''
  form.description = row.description ?? ''
  form.status = row.status
  dialogVisible.value = true
  loadLabOptions()
}

/** 弹窗"确定"：校验 → 按新增/编辑调不同接口 → 关窗刷新列表 */
async function handleSubmit() {
  // 1. 表单校验：必填没填会中止并标红
  try {
    await formRef.value.validate()
  } catch {
    return
  }

  // 2. 全屏 loading 遮罩挡重复点击
  const loading = ElLoading.service({
    lock: true,
    text: isEdit.value ? '正在保存...' : '正在新增...',
    background: 'rgba(255, 255, 255, 0.7)'
  })

  try {
    if (isEdit.value) {
      // 3a. 编辑：img/description 永远发原值（留空 = 空串，后端转 null 清空，
      //     不能自己先转 null——后端 None 表示"不改"）；其余字段也全发，
      //     表单回填的就是库里的值，原样发回等于"不改"
      await updateEquipmentById(form.id, {
        lab_id: form.labId,
        name: form.name,
        spec: form.spec,
        quantity: form.quantity,
        img: form.img,
        description: form.description,
        status: form.status
      })
      ElMessage.success('保存成功')
    } else {
      // 3b. 新增：img/description 留空转 null（不把空串写进库）；
      //     status 不发——后端默认新建设备为正常（1）
      await createEquipment({
        lab_id: form.labId,
        name: form.name,
        spec: form.spec,
        quantity: form.quantity,
        img: form.img || null,
        description: form.description || null
      })
      ElMessage.success('新增成功')
      // 新设备创建时间最新，列表按创建时间倒序：回第一页让管理员直接看到
      page.value = 1
    }

    // 4. 关窗刷新列表
    dialogVisible.value = false
    loadList()
  } catch {
    // 失败（实验室不存在、设备已被删等）：响应拦截器已经弹过具体提示
  } finally {
    loading.close()
  }
}

/** 点击某行的"删除"：先弹确认框（删除不可恢复），确认了才调接口 */
async function handleDelete(row) {
  // 1. 确认框：带出名称和规格，让管理员看清楚删的是哪台设备；
  //    取消时 ElMessageBox 会 reject，catch 住直接返回
  try {
    await ElMessageBox.confirm(
      `确定要删除设备「${row.name}」（${row.spec}）吗？删除后不可恢复`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return // 用户点了取消
  }

  try {
    // 2. 调删除接口
    await deleteEquipment(row.id)
    ElMessage.success('删除成功')

    // 3. 删的是当前页最后一条、且不在第一页时回退一页，避免停在空白页
    if (list.value.length === 1 && page.value > 1) {
      page.value -= 1
    }
    loadList()
  } catch {
    // 失败（设备已被删等）：响应拦截器已经弹过具体提示
  }
}

// ==================== 列表查询（和其它列表页同款骨架） ====================

/** 后端时间格式 "2026-10-19T12:34:56" → 页面显示 "2026-10-19 12:34:56" */
function formatTime(value) {
  return String(value || '')
    .slice(0, 19)
    .replace('T', ' ')
}

/** 拉列表：把当前查询条件发给后端（keyword 空串也照发，后端 strip 后按"无条件"处理；
 *  labId 空串转 undefined，axios 不会把 undefined 拼进 query——后端收不到
 *  lab_id 参数就按"不筛选"处理） */
async function loadList() {
  loading.value = true
  try {
    const res = await getEquipmentList({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value,
      lab_id: labId.value || undefined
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

/** 重置：清空关键词和实验室筛选 + 回到第一页，等价于"查全部" */
function handleReset() {
  keyword.value = ''
  labId.value = ''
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

// 进页面：先拉实验室选项（搜索栏的筛选下拉要用），再拉第一页列表
onMounted(() => {
  loadLabOptions()
  loadList()
})
</script>

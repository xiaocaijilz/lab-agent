<template>
  <!-- 整页白卡片：和个人信息页 / 修改密码页同一套样式（白底 + 灰边框 + 淡阴影）；
       列表内容宽，所以不设 max-width，让卡片铺满内容区 -->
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
    <!-- 标题行：和资料页同款（灰竖条 + 加粗标题 + 底部横线） -->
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
      <span style="font-size: 20px; font-weight: bold; color: #303133">用户管理</span>
    </div>

    <!-- 搜索栏：一个关键词同时模糊匹配账号/姓名/邮箱/手机号（后端 LIKE %kw% 处理）；
         clearable 一键清空；回车 = 点"搜索"。
         "新增用户"紧挨搜索功能（在搜索和重置之间），绿色 + Plus 图标
         和搜索按钮区分主次——它是这个页面的"创建"动作 -->
    <div style="display: flex; align-items: center; margin-bottom: 16px">
      <el-input
        v-model="keyword"
        placeholder="输入账号/姓名/邮箱/手机号搜索"
        clearable
        style="width: 320px; margin-right: 12px"
        @keyup.enter="handleSearch"
      />
      <el-button type="primary" :icon="Search" @click="handleSearch">搜索</el-button>
      <el-button type="success" :icon="Plus" @click="openAddDialog">新增用户</el-button>
      <el-button :icon="RefreshLeft" @click="handleReset">重置</el-button>
    </div>

    <!-- 用户表格：v-loading 在请求期间盖转圈遮罩；
         空数据时 Element Plus 自动显示"暂无数据"占位（zh-cn 语言包） -->
    <el-table v-loading="loading" :data="list" style="width: 100%">
      <!-- 头像：avatar 为空时 el-avatar 自动回退显示 UserFilled 图标
           （和 Layout.vue 头部同款写法；src 是 /uploads/xxx 相对路径，走 vite 代理加载）。
           管理员新增的用户不带头像（avatar=null），所以看到的都是这个默认头像 -->
      <el-table-column label="头像" width="80" align="center">
        <template #default="{ row }">
          <el-avatar :size="32" :src="row.avatar || ''" :icon="UserFilled" />
        </template>
      </el-table-column>
      <el-table-column prop="account" label="账号" min-width="130" />
      <el-table-column prop="name" label="姓名" min-width="110" />
      <!-- 角色：后端存英文标识（admin/student），这里映射成中文标签 -->
      <el-table-column label="角色" width="100" align="center">
        <template #default="{ row }">
          <el-tag :type="row.role === 'admin' ? 'warning' : 'info'">
            {{ row.role === 'admin' ? '管理员' : '学生' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="email" label="邮箱" min-width="170" />
      <el-table-column prop="phone" label="手机号" min-width="130" />
      <!-- 状态：1=正常、0=禁用（和 models/user.py 的字段注释约定一致） -->
      <el-table-column label="状态" width="90" align="center">
        <template #default="{ row }">
          <el-tag :type="row.status === 1 ? 'success' : 'danger'">
            {{ row.status === 1 ? '正常' : '禁用' }}
          </el-tag>
        </template>
      </el-table-column>
      <!-- 创建时间：后端给的是 "2026-10-18T12:34:56" 这种 ISO 串，
           用字符串切一刀换成 "2026-10-18 12:34:56"（故意不引入 dayjs） -->
      <el-table-column label="创建时间" width="170">
        <template #default="{ row }">
          {{ formatTime(row.create_time) }}
        </template>
      </el-table-column>
      <!-- 操作列：每行"编辑 / 删除"两个带小图标的文字按钮；
           当前登录账号那一行的"删除"按钮置灰（前端体验优化）——
           真正的约束在后端 DELETE 接口里，前端置灰永远可以被绕过 -->
      <el-table-column label="操作" width="150" align="center" fixed="right">
        <template #default="{ row }">
          <el-button type="primary" link :icon="Edit" @click="openEditDialog(row)">
            编辑
          </el-button>
          <el-button
            type="danger"
            link
            :icon="Delete"
            :disabled="row.id === currentUserId"
            @click="handleDelete(row)"
          >
            删除
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <!-- 分页：v-model 双向绑定当前页/每页条数（只用 :current-page 不改回去的话，
         点完页码会"弹回"）；加载逻辑挂在 size-change / current-change 两个事件上，
         触发时机已避开"重复请求"坑（见下方 handleSizeChange 的注释） -->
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

    <!-- 新增用户弹窗：表单没有头像这一项——管理员新增的用户统一用默认头像
         （后端 UserCreate 请求体里也没有 avatar 字段，两边口径一致）。
         close-on-click-modal=false：防误点弹窗外空白把填了一半的表单关掉 -->
    <el-dialog
      v-model="addDialogVisible"
      title="新增用户"
      width="480px"
      :close-on-click-modal="false"
    >
      <div style="color: #909399; font-size: 12px; margin-bottom: 16px">
        新用户使用系统默认头像，创建后可点列表里的"编辑"修改资料
      </div>
      <el-form ref="addFormRef" :model="addForm" :rules="addRules" label-width="80px">
        <!-- 账号/密码的长度下限和后端 UserCreate 的约束（3 位 / 6 位）保持一致 -->
        <el-form-item label="账号" prop="account">
          <el-input v-model="addForm.account" placeholder="请输入账号（登录用）" />
        </el-form-item>
        <el-form-item label="姓名" prop="name">
          <el-input v-model="addForm.name" placeholder="请输入姓名" />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input
            v-model="addForm.password"
            type="password"
            show-password
            placeholder="请输入初始密码（至少 6 位）"
          />
        </el-form-item>
        <el-form-item label="角色" prop="role">
          <el-select v-model="addForm.role" style="width: 100%">
            <el-option label="学生" value="student" />
            <el-option label="管理员" value="admin" />
          </el-select>
        </el-form-item>
        <!-- 邮箱/手机号选填：留空发给后端的就是 null（不发空串，避免空串占用唯一索引） -->
        <el-form-item label="邮箱" prop="email">
          <el-input v-model="addForm.email" placeholder="请输入邮箱（可选）" />
        </el-form-item>
        <el-form-item label="手机号" prop="phone">
          <el-input v-model="addForm.phone" placeholder="请输入手机号（可选）" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="addDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleCreate">确定</el-button>
      </template>
    </el-dialog>

    <!-- 编辑用户弹窗：账号只读（登录凭证，后端也没开放改账号的接口，和资料页同款处理）；
         密码框留空 = 不重置密码（只有填了才发给后端） -->
    <el-dialog
      v-model="editDialogVisible"
      title="编辑用户"
      width="480px"
      :close-on-click-modal="false"
    >
      <el-form ref="editFormRef" :model="editForm" :rules="editRules" label-width="80px">
        <el-form-item label="账号">
          <el-input :model-value="editForm.account" disabled />
        </el-form-item>
        <el-form-item label="姓名" prop="name">
          <el-input v-model="editForm.name" placeholder="请输入姓名" />
        </el-form-item>
        <el-form-item label="角色" prop="role">
          <el-select v-model="editForm.role" style="width: 100%">
            <el-option label="学生" value="student" />
            <el-option label="管理员" value="admin" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态" prop="status">
          <!-- 0=禁用（不能登录/预约）、1=正常，和 models/user.py 的注释约定一致 -->
          <el-select v-model="editForm.status" style="width: 100%">
            <el-option label="正常" :value="1" />
            <el-option label="禁用" :value="0" />
          </el-select>
        </el-form-item>
        <!-- 邮箱/手机号：留空 = 清空联系方式（后端把空串转 null）；
             这和管理员新建时的"留空 = null"是同一个结果 -->
        <el-form-item label="邮箱" prop="email">
          <el-input v-model="editForm.email" placeholder="请输入邮箱（留空则清空）" />
        </el-form-item>
        <el-form-item label="手机号" prop="phone">
          <el-input v-model="editForm.phone" placeholder="请输入手机号（留空则清空）" />
        </el-form-item>
        <el-form-item label="重置密码" prop="password">
          <el-input
            v-model="editForm.password"
            type="password"
            show-password
            placeholder="留空则不修改密码"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleUpdate">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Delete, Edit, Plus, RefreshLeft, Search, UserFilled } from '@element-plus/icons-vue'
import { ElLoading, ElMessage, ElMessageBox } from 'element-plus'
import { createUser, deleteUser, getUserList, updateUserById } from '@/api/user'
import { useUser } from '@/stores/user'

// 当前登录用户（utils/user.js 的全局响应式状态）：
// 操作列里"删除自己那行"的按钮靠它置灰——但后端 DELETE 接口还有同款校验兜底，
// 这里只是体验优化（让管理员一看就知道哪行不能删）
const { userInfo } = useUser()
const currentUserId = computed(() => userInfo.value?.id)

// 列表三件套：当前页数据 / 总条数（分页组件靠它算页码）/ 加载状态
const list = ref([])
const total = ref(0)
const loading = ref(false)

// 查询条件：页码 / 每页条数 / 关键词。
// 本页变量保持 camelCase（前端约定），发送时手动转成后端的 snake_case
const page = ref(1)
const pageSize = ref(10)
const keyword = ref('')

// ==================== 新增用户弹窗 ====================

// 弹窗开关：v-model 绑定，点"确定"成功后置 false 关窗
const addDialogVisible = ref(false)

// 表单实例：调它的 validate() 方法做校验（和 register.vue 同一套写法）
const addFormRef = ref()

// 表单数据：role 默认 student（新建学生是常态，管理员才需要手动切）；
// email/phone 选填，提交时留空转 null 发给后端
const addForm = reactive({
  account: '',
  name: '',
  password: '',
  role: 'student',
  email: '',
  phone: ''
})

// 校验规则：账号/密码的长度下限和后端 UserCreate 的约束（3 位 / 6 位）保持一致；
// 邮箱/手机号非必填——async-validator 对非必填字段自动跳过空值，格式只在填了才查
const addRules = {
  account: [
    { required: true, message: '请输入账号', trigger: 'blur' },
    { min: 3, message: '账号至少 3 个字符', trigger: 'blur' }
  ],
  name: [{ required: true, message: '请输入姓名', trigger: 'blur' }],
  password: [
    { required: true, message: '请输入初始密码', trigger: 'blur' },
    { min: 6, message: '密码至少 6 位', trigger: 'blur' }
  ],
  role: [{ required: true, message: '请选择角色', trigger: 'change' }],
  email: [{ type: 'email', message: '请输入正确的邮箱格式', trigger: 'blur' }],
  phone: [{ pattern: /^1[3-9]\d{9}$/, message: '请输入正确的手机号格式', trigger: 'blur' }]
}

/** 打开新增弹窗：先把表单恢复成初始值再开——上次填了一半（或取消时留下的
 *  内容）不能带到这次。resetFields 恢复到 reactive 声明时的初始值。
 *  ?. 兜底：el-dialog 内容首次渲染前 formRef 还是 undefined */
function openAddDialog() {
  addFormRef.value?.resetFields()
  addDialogVisible.value = true
}

/** 点击新增弹窗的"确定"：校验 → 调接口 → 回第一页刷新列表
 *  新用户的创建时间是最新的，列表按创建时间倒序，所以它一定在第一页最前面 */
async function handleCreate() {
  // 1. 表单校验：必填没填 / 长度不够 / 格式不对都会中止并标红
  try {
    await addFormRef.value.validate()
  } catch {
    return
  }

  // 2. 盖一层全屏 loading 遮罩，挡住重复点击
  const loading = ElLoading.service({
    lock: true,
    text: '正在新增...',
    background: 'rgba(255, 255, 255, 0.7)'
  })

  try {
    // 3. 调新增接口：email/phone 留空转 null 发（不发空串，避免空串占用唯一索引）；
    //    avatar 不传——后端默认 null，列表里自动显示默认头像
    await createUser({
      account: addForm.account,
      name: addForm.name,
      password: addForm.password,
      role: addForm.role,
      email: addForm.email || null,
      phone: addForm.phone || null
    })

    // 4. 成功：关窗 → 回第一页刷新，让管理员立刻在列表最前面看到新用户
    ElMessage.success('新增成功')
    addDialogVisible.value = false
    page.value = 1
    loadList()
  } catch {
    // 失败（账号/邮箱/手机号被占用等）：响应拦截器已经弹过具体提示
  } finally {
    loading.close()
  }
}

// ==================== 编辑用户弹窗 ====================

// 弹窗开关 + 表单实例（和新增弹窗同一套结构）
const editDialogVisible = ref(false)
const editFormRef = ref()

// 表单数据：id 是"改谁"的关键，提交时拼进接口地址；
// account 只读展示；password 留空 = 不重置密码（提交时转 null，后端 None=不改）
const editForm = reactive({
  id: null,
  account: '',
  name: '',
  role: 'student',
  status: 1,
  email: '',
  phone: '',
  password: ''
})

// 校验规则：password 只有 min 下限、没有 required——留空时 async-validator
// 自动跳过（非必填），填了至少 6 位（和后端 UserAdminUpdate 的 min_length=6 对齐）
const editRules = {
  name: [{ required: true, message: '请输入姓名', trigger: 'blur' }],
  role: [{ required: true, message: '请选择角色', trigger: 'change' }],
  status: [{ required: true, message: '请选择状态', trigger: 'change' }],
  email: [{ type: 'email', message: '请输入正确的邮箱格式', trigger: 'blur' }],
  phone: [{ pattern: /^1[3-9]\d{9}$/, message: '请输入正确的手机号格式', trigger: 'blur' }],
  password: [{ min: 6, message: '密码至少 6 位', trigger: 'blur' }]
}

/** 打开编辑弹窗：把表格里这行（row）的数据回填进表单。
 *  email/phone 可能为 null（注册时没填），转成空串显示；password 每次清空 */
function openEditDialog(row) {
  editForm.id = row.id
  editForm.account = row.account
  editForm.name = row.name
  editForm.role = row.role
  editForm.status = row.status
  editForm.email = row.email ?? ''
  editForm.phone = row.phone ?? ''
  editForm.password = ''
  editDialogVisible.value = true
}

/** 点击编辑弹窗的"确定"：校验 → 调接口 → 关窗刷新列表 */
async function handleUpdate() {
  // 1. 表单校验（和新增同一套写法）
  try {
    await editFormRef.value.validate()
  } catch {
    return
  }

  // 2. 全屏 loading 遮罩挡重复点击
  const loading = ElLoading.service({
    lock: true,
    text: '正在保存...',
    background: 'rgba(255, 255, 255, 0.7)'
  })

  try {
    // 3. 调编辑接口：email/phone 永远发原值（留空 = 空串，后端转 null 清空，
    //    不能自己先转 null——后端 None 表示"不改"，转了清空就不生效）；
    //    password 留空必须转 null 发——后端 None 表示"不重置"，空串会撞 min_length 校验
    await updateUserById(editForm.id, {
      name: editForm.name,
      role: editForm.role,
      status: editForm.status,
      email: editForm.email,
      phone: editForm.phone,
      password: editForm.password || null
    })

    // 4. 成功：关窗刷新，列表里立刻看到改后的值
    ElMessage.success('保存成功')
    editDialogVisible.value = false
    loadList()
  } catch {
    // 失败（邮箱/手机号被占用、用户已被删等）：响应拦截器已经弹过具体提示
  } finally {
    loading.close()
  }
}

// ==================== 删除用户 ====================

/** 点击某行的"删除"：先弹确认框（删除不可恢复），确认了才调接口 */
async function handleDelete(row) {
  // 1. 确认框：带出姓名和账号，让管理员看清楚删的是谁；
  //    取消时 ElMessageBox 会 reject，catch 住直接返回
  try {
    await ElMessageBox.confirm(
      `确定要删除用户「${row.name}」（账号：${row.account}）吗？删除后不可恢复`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return // 用户点了取消
  }

  try {
    // 2. 调删除接口。"不能删除当前登录账号"由后端把关：按钮已置灰点不到，
    //    但接口层的校验才是不被绕过的真正约束
    await deleteUser(row.id)
    ElMessage.success('删除成功')

    // 3. 删的是当前页最后一条、且不在第一页时回退一页——否则刷新后
    //    会停在一页空白上（页码超出了新的总页数）
    if (list.value.length === 1 && page.value > 1) {
      page.value -= 1
    }
    loadList()
  } catch {
    // 失败（用户不存在、删除自己等）：响应拦截器已经弹过具体提示
  }
}

// ==================== 列表查询（原有逻辑） ====================

/** 后端时间格式 "2026-10-18T12:34:56" → 页面显示 "2026-10-18 12:34:56"
 *  前 19 位正好到秒，把中间的 T 换成空格即可（教学项目杀鸡不用牛刀，不引入 dayjs） */
function formatTime(value) {
  return String(value || '').slice(0, 19).replace('T', ' ')
}

/** 拉列表：把当前查询条件发给后端（keyword 空串也照发，后端 strip 后按"无条件"处理） */
async function loadList() {
  loading.value = true
  try {
    const res = await getUserList({
      page: page.value,
      page_size: pageSize.value, // 字段名转 snake_case，和后端 Query(page_size) 对齐
      keyword: keyword.value
    })
    list.value = res.data.items
    total.value = res.data.total
  } catch {
    // 失败（401/403/网络错误等）：响应拦截器已经统一弹过提示，这里只接住错误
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

/** 每页条数变化：回到第一页再查。
 *  必须显式把 page 置 1：Element Plus 只保证"当前页超过新页数时自动改小"，
 *  不会自动回到第一页。这里置 1 发生在 size-change 事件处理过程中（Vue 事件
 *  同步执行，props 立刻更新），组件随后的"页码纠偏"看到的就是 1，不会再触发
 *  current-change——因此整个操作只发一次请求，不会重复拉取 */
function handleSizeChange() {
  page.value = 1
  loadList()
}

/** 页码变化：v-model 已把 page 更新成新页码，直接按它拉数据即可 */
function handleCurrentChange() {
  loadList()
}

// 进页面先拉第一页
onMounted(loadList)
</script>

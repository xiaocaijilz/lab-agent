<template>
  <!-- 整页卡片：白底 + 灰边框 + 淡阴影，靠这圈边框和阴影和 el-main 的空白区分开；
       max-width 限宽，右边留白更透气 -->
  <div
    style="
      box-sizing: border-box;
      max-width: 560px;
      padding: 24px 32px 32px;
      background-color: #fff;
      border: 1px solid #e4e7ed;
      border-radius: 8px;
      box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
    "
  >
    <!-- 标题行："个人信息"四个字底下压一条横线，把标题和下面的头像/表单分开；
         左边再挂一根灰色小竖条当点缀 -->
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
      <span style="font-size: 20px; font-weight: bold; color: #303133">个人信息</span>
    </div>

    <!-- 头像：el-upload 包着 el-avatar，点击头像弹出文件选择框，选完立刻上传。
         accept="image/*" 只过滤文件选择框里能选什么；后端不限类型、仅限 50MB。
         v-loading 在上传期间给整块盖个转圈遮罩，顺便挡住连点 -->
    <div v-loading="uploading" style="display: flex; align-items: center; margin-bottom: 24px">
      <el-upload :show-file-list="false" accept="image/*" :http-request="handleAvatarUpload">
        <el-avatar
          :size="80"
          :icon="UserFilled"
          :src="form.avatar || ''"
          style="cursor: pointer"
        />
      </el-upload>
      <span style="margin-left: 16px; color: #909399; font-size: 14px">
        点击头像更换，上传成功后自动保存
      </span>
    </div>

    <el-form ref="formRef" :model="form" :rules="rules" label-width="80px">
      <!-- 账号是登录凭证：只读展示（后端也没有提供改账号的接口） -->
      <el-form-item label="账号">
        <el-input v-model="form.account" disabled />
      </el-form-item>
      <!-- 角色由注册时决定、管理员才能改，个人不能自己改：映射成中文展示 -->
      <el-form-item label="角色">
        <el-input :model-value="roleText" disabled />
      </el-form-item>
      <el-form-item label="名称" prop="name">
        <el-input v-model="form.name" placeholder="请输入名称" />
      </el-form-item>
      <el-form-item label="邮箱" prop="email">
        <el-input v-model="form.email" placeholder="请输入邮箱" />
      </el-form-item>
      <el-form-item label="手机号" prop="phone">
        <el-input v-model="form.phone" placeholder="请输入手机号" />
      </el-form-item>
      <el-form-item style="margin-bottom: 0">
        <el-button type="primary" style="width: 100%" @click="handleSave">保存</el-button>
      </el-form-item>
    </el-form>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { UserFilled } from '@element-plus/icons-vue'
import { ElLoading, ElMessage } from 'element-plus'
import { uploadFile } from '@/api/file'
import { getUserInfo, updateUserInfo } from '@/api/user'
import { useUser } from '@/stores/user'

// updateUser：保存成功（或换完头像）后把最新用户信息同步回"当前用户状态"
// （响应式 + localStorage 一起更新，见 utils/user.js），
// 右上角导航栏的姓名/头像就会立刻跟着变
const { updateUser } = useUser()

// 表单实例：调它的 validate() 方法做校验（和 register.vue 同一套写法）
const formRef = ref()

// 表单数据：account/role 只读展示；name/email/phone 可修改；
// avatar 存的是相对路径 /uploads/xxx（后端就是这么存的，走 vite 代理能直接显示）
const form = reactive({
  account: '',
  role: '',
  name: '',
  email: '',
  phone: '',
  avatar: ''
})

// 头像上传中：给头像区域显示转圈遮罩
const uploading = ref(false)

// 角色映射成中文展示（后端存的是英文标识：student=学生，admin=管理员；
// 以后加了新角色忘了映射时，回退显示原始值，不会显示 undefined）
const roleText = computed(() => ({ admin: '管理员', student: '学生' })[form.role] || form.role)

// 校验规则：字段名要和 el-form-item 的 prop 对应；
// 三个字段全部必填——后端 UserUpdate 的语义是"None=不改、传了空字符串也会写进库"，
// 必填校验恰好保证了空字符串永远发不出去，两道限制互相咬合
const rules = {
  name: [{ required: true, message: '请输入名称', trigger: 'blur' }],
  email: [
    { required: true, message: '请输入邮箱', trigger: 'blur' },
    { type: 'email', message: '请输入正确的邮箱格式', trigger: 'blur' }
  ],
  phone: [
    { required: true, message: '请输入手机号', trigger: 'blur' },
    { pattern: /^1[3-9]\d{9}$/, message: '请输入正确的手机号格式', trigger: 'blur' }
  ]
}

/** 把后端返回的用户信息回填到表单（邮箱/手机号刚注册时是 null，转成空字符串显示） */
function fillForm(user) {
  form.account = user.account
  form.role = user.role
  form.name = user.name
  form.email = user.email ?? ''
  form.phone = user.phone ?? ''
  form.avatar = user.avatar ?? ''
}

// 进页面时拉一次最新资料：填满表单，同时校准右上角的显示
// （localStorage 里缓存的是登录时的信息，可能已经过期）
onMounted(async () => {
  try {
    const res = await getUserInfo()
    fillForm(res.data)
    updateUser(res.data)
  } catch {
    // 拉取失败（token 过期等）：拦截器已弹提示并踢回登录页，这里不用再做
  }
})

/** el-upload 的自定义上传：options.file 就是用户选中的那个文件
 *
 * 为什么不用 el-upload 自带的 action 直接传？因为那样绕过了 utils/request.js：
 * 带不上 token、不走统一响应格式、错误也不会被拦截器弹提示。
 * 走自定义上传后，token、信封解析、错误弹窗和其它接口完全一致。
 *
 * 故意不调 options.onSuccess/onError：它们只影响 el-upload 内部的
 * 文件列表状态，而这里 show-file-list=false 列表根本不显示，成败由我们自己提示
 */
const handleAvatarUpload = async (options) => {
  uploading.value = true
  try {
    // 1. 先传文件：POST /api/file/upload，res.data 是 FileOut（url 形如 /uploads/xxx.png）
    const uploadRes = await uploadFile(options.file)

    // 2. 再把新头像地址存进当前用户：PUT /api/user/me（只传 avatar 一个字段）
    //    已知取舍：旧头像的磁盘文件和 file 表记录本轮不清理，
    //    留给以后的"文件管理"功能统一回收（后端 services/user.py 里有注释）
    const updateRes = await updateUserInfo({ avatar: uploadRes.data.url })

    // 3. 表单和全局状态一起更新：页面大头像 + 右上角小头像立刻都变
    form.avatar = updateRes.data.avatar
    updateUser(updateRes.data)
    ElMessage.success('头像已更新')
  } catch {
    // 上传失败 / 保存失败：响应拦截器已经弹过具体提示，这里只接住错误
  } finally {
    uploading.value = false
  }
}

// 点击"保存"：先校验 → 调修改接口 → 同步全局状态（和 register.vue 同一套写法）
const handleSave = async () => {
  // 1. 表单校验：有必填项没填 / 格式不对时中止，输入框标红
  try {
    await formRef.value.validate()
  } catch {
    return
  }

  // 2. 盖一层全屏 loading 遮罩，挡住重复点击
  const loading = ElLoading.service({
    lock: true,
    text: '正在保存...',
    background: 'rgba(255, 255, 255, 0.7)'
  })

  try {
    // 3. 只传可改的三个字段（account/role 后端不收；
    //    avatar 在换头像时就单独保存过了，不用再传一遍）
    const res = await updateUserInfo({
      name: form.name,
      email: form.email,
      phone: form.phone
    })

    // 4. 用接口返回的最新资料刷新表单 + 全局状态（右上角姓名立刻变）
    fillForm(res.data)
    updateUser(res.data)
    ElMessage.success('保存成功')
  } catch {
    // 保存失败（邮箱/手机号被其他账号占用等）：拦截器已弹过具体提示
  } finally {
    loading.close()
  }
}
</script>

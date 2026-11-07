<template>
  <!-- 白底卡片：样式和个人信息页同一套（白底 + 灰边框 + 淡阴影），
       两个页面从下拉菜单进来，看起来是一家人 -->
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
    <!-- 标题行："修改密码"四个字底下压一条横线，和下面的表单分开；
         左边再挂一根灰色小竖条当点缀（和信息页一致） -->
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
      <span style="font-size: 20px; font-weight: bold; color: #303133">修改密码</span>
    </div>

    <el-form ref="formRef" :model="form" :rules="rules" label-width="80px">
      <el-form-item label="旧密码" prop="oldPassword">
        <el-input
          v-model="form.oldPassword"
          type="password"
          show-password
          placeholder="请输入旧密码"
        />
      </el-form-item>
      <el-form-item label="新密码" prop="newPassword">
        <el-input
          v-model="form.newPassword"
          type="password"
          show-password
          placeholder="请输入新密码（至少 6 位）"
        />
      </el-form-item>
      <!-- confirmPassword 只做前端校验（两次输入一致），不发后端——
           和注册页的"确认密码"同一个设计 -->
      <el-form-item label="确认密码" prop="confirmPassword">
        <el-input
          v-model="form.confirmPassword"
          type="password"
          show-password
          placeholder="请再次输入新密码"
        />
      </el-form-item>
      <el-form-item style="margin-bottom: 0">
        <el-button type="primary" style="width: 100%" @click="handleSubmit">提交修改</el-button>
      </el-form-item>
    </el-form>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { ElLoading, ElMessage } from 'element-plus'
import { changePassword } from '@/api/user'
import { useUser } from '@/stores/user'

// updateUser：改密成功后顺手把最新用户信息同步回"当前用户状态"
// （改密接口响应也是 UserOut，和资料接口同款，见 utils/user.js）
const { updateUser } = useUser()

// 表单实例：调它的 validate() 方法做校验（和 register.vue 同一套写法）
const formRef = ref()

// 表单数据：confirmPassword 是前端自己校验用的，不发后端；
// 提交时只把 oldPassword / newPassword 换成 snake_case 发 {old_password, new_password}
const form = reactive({
  oldPassword: '',
  newPassword: '',
  confirmPassword: ''
})

// 自定义校验函数：新密码不能和旧密码相同（后端有同款兜底，
// 这里先拦一道，用户不用等接口返回才知道不行）
const validateNewPassword = (rule, value, callback) => {
  if (value === form.oldPassword) {
    callback(new Error('新密码不能与旧密码相同'))
  } else {
    callback()
  }
}

// 自定义校验函数：确认密码必须和新密码一致（照 register.vue 的写法）
const validateConfirmPassword = (rule, value, callback) => {
  if (value !== form.newPassword) {
    callback(new Error('两次输入的新密码不一致'))
  } else {
    callback()
  }
}

// 校验规则：字段名要和 el-form-item 的 prop 对应；
// 新密码 6 位下限和后端 UserPasswordUpdate 的 min_length=6 保持一致
const rules = {
  oldPassword: [{ required: true, message: '请输入旧密码', trigger: 'blur' }],
  newPassword: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 6, message: '新密码至少 6 位', trigger: 'blur' },
    { validator: validateNewPassword, trigger: 'blur' }
  ],
  confirmPassword: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    { validator: validateConfirmPassword, trigger: 'blur' }
  ]
}

// 点击"提交修改"：先校验 → 调改密接口 → 清空表单
const handleSubmit = async () => {
  // 1. 表单校验：必填没填 / 长度不够 / 两次不一致 / 新旧相同都会中止并标红
  try {
    await formRef.value.validate()
  } catch {
    return
  }

  // 2. 盖一层全屏 loading 遮罩，挡住重复点击
  const loading = ElLoading.service({
    lock: true,
    text: '正在修改密码...',
    background: 'rgba(255, 255, 255, 0.7)'
  })

  try {
    // 3. 只发新旧两个密码（字段名转成后端要的 snake_case）
    const res = await changePassword({
      old_password: form.oldPassword,
      new_password: form.newPassword
    })

    // 4. 成功：清空表单——否则下次直接点提交会撞"新密码不能与旧密码相同"，
    //    然后同步最新用户资料到全局状态（右上角显示用的还是这份数据）
    formRef.value.resetFields()
    updateUser(res.data)
    ElMessage.success('密码修改成功')
  } catch {
    // 修改失败（旧密码错误等）：响应拦截器已经弹过具体提示，这里只接住错误
  } finally {
    loading.close()
  }
}
</script>

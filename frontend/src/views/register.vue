<template>
  <div style="height: 100vh; display: flex; justify-content: center; align-items: center">
    <div style="text-align: center">
      <div style="font-size: 32px; font-weight: bold">实验室预约系统</div>
      <div style="font-size: 18px; color: #909399; margin-top: 12px">注册新账号</div>

      <!-- 白色表单卡片 -->
      <div
        style="
          width: 300px;
          margin-top: 24px;
          padding: 24px;
          background-color: #fff;
          border-radius: 8px;
          box-shadow: 0 2px 12px rgba(0, 0, 0, 0.08);
          text-align: left;
        "
      >
        <el-form ref="formRef" :model="registerForm" :rules="rules">
          <el-form-item prop="account">
            <el-input
              v-model="registerForm.account"
              size="large"
              placeholder="请输入账号"
              :prefix-icon="User"
            />
          </el-form-item>
          <el-form-item prop="name">
            <el-input
              v-model="registerForm.name"
              size="large"
              placeholder="请输入姓名"
              :prefix-icon="Postcard"
            />
          </el-form-item>
          <el-form-item prop="password">
            <el-input
              v-model="registerForm.password"
              size="large"
              type="password"
              placeholder="请输入密码"
              :prefix-icon="Lock"
              show-password
            />
          </el-form-item>
          <el-form-item prop="confirmPassword">
            <el-input
              v-model="registerForm.confirmPassword"
              size="large"
              type="password"
              placeholder="请确认密码"
              :prefix-icon="Key"
              show-password
            />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" size="large" style="width: 100%" @click="handleRegister">
              注册并登录
            </el-button>
          </el-form-item>
        </el-form>

        <!-- 右下角：去登录，和登录页的"请注册"一样用 router-link 跳转 -->
        <div style="text-align: right; font-size: 14px">
          <span style="color: #909399">已有账号，</span>
          <router-link to="/login" style="color: #409eff; text-decoration: none">
            去登录
          </router-link>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { User, Postcard, Lock, Key } from '@element-plus/icons-vue'
import { ElLoading, ElMessage } from 'element-plus'
import { login, register } from '@/api/auth'
import { useUser } from '@/stores/user'

const router = useRouter()

// 登录态的"操作台"（见 utils/user.js）：注册成功后自动登录时，
// 用它把 token + 新用户信息存好，首页"欢迎你"立刻就是新注册的这个人
const { saveLoginData } = useUser()

// 表单实例：调它的 validate() 方法做校验
const formRef = ref()

// 表单数据：字段名（account / name / password）和后端 UserRegister 请求体对齐，
// 请求时不用再改名换姓；confirmPassword 是前端自己校验用的，不发后端
const registerForm = reactive({
  account: '',
  name: '',
  password: '',
  confirmPassword: ''
})

// 自定义校验函数：确认密码必须和密码一致
const validateConfirmPassword = (rule, value, callback) => {
  if (value !== registerForm.password) {
    callback(new Error('两次输入的密码不一致'))
  } else {
    callback()
  }
}

// 校验规则：字段名要和 el-form-item 的 prop 对应；
// 账号/密码的长度下限和后端 UserRegister 的约束（3 位 / 6 位）保持一致
const rules = {
  account: [
    { required: true, message: '请输入账号', trigger: 'blur' },
    { min: 3, message: '账号至少 3 个字符', trigger: 'blur' }
  ],
  name: [{ required: true, message: '请输入姓名', trigger: 'blur' }],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 6, message: '密码至少 6 位', trigger: 'blur' }
  ],
  confirmPassword: [
    { required: true, message: '请再次输入密码', trigger: 'blur' },
    { validator: validateConfirmPassword, trigger: 'blur' }
  ]
}

// 点击"注册并登录"：先校验 → 调注册接口 → 紧接着用同一份账号密码登录 → 直接进后台
const handleRegister = async () => {
  // 1. 表单校验：有必填项没填 / 校验不过时 validate() 会失败，输入框标红并中止
  try {
    await formRef.value.validate()
  } catch {
    return
  }

  // 2. 盖一层全屏 loading 遮罩：这一步要连发两个请求（注册 + 登录），
  //    盖一次遮罩就够，转圈 + 挡点击防重复提交
  const loading = ElLoading.service({
    lock: true,
    text: '正在注册...',
    background: 'rgba(255, 255, 255, 0.7)'
  })

  try {
    // 3. 先注册：查重、哈希、入库都在后端完成
    await register({
      account: registerForm.account,
      name: registerForm.name,
      password: registerForm.password
    })

    // 4. 注册成功后马上登录一次——这就是"注册并登录"：
    //    用户只点了一次按钮，前端替他连发两个请求，感觉上是一步完成。
    //    （注册接口本身不发 token，token 归登录接口签发）
    const res = await login({
      account: registerForm.account,
      password: registerForm.password
    })

    // 5. 保存登录态：token + 用户信息一次写进响应式状态和 localStorage。
    //    必须存！不存的话进首页还是"未登录/上一个用户"的状态
    saveLoginData(res.data)

    // 6. 直接进后台首页——不跳登录页，用户不用再用新账号登一遍
    ElMessage.success('注册成功')
    router.push('/manager/home')
  } catch {
    // 注册失败（账号被占用等）或登录失败：响应拦截器已经弹过具体提示了，
    // 这里 catch 只是接住错误不做处理，不接会报"未捕获的 Promise 错误"
  } finally {
    // 7. 不管成功还是失败，遮罩都要关掉
    loading.close()
  }
}
</script>

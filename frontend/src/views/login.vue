<template>
  <div style="height: 100vh; display: flex; justify-content: center; align-items: center">
    <div style="text-align: center">
      <div style="font-size: 32px; font-weight: bold">实验室预约系统</div>
      <div style="font-size: 18px; color: #909399; margin-top: 12px">基于Agent智能预约系统</div>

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
        <!-- ref 用来在代码里拿到表单组件调校验；:model 绑定数据；:rules 绑定校验规则 -->
        <el-form ref="loginFormRef" :model="loginForm" :rules="rules">
          <!-- prop 指向规则名：校验失败时这个输入框才会标红 -->
          <el-form-item prop="account">
            <el-input
              v-model="loginForm.account"
              size="large"
              placeholder="请输入账号"
              :prefix-icon="User"
            />
          </el-form-item>
          <el-form-item prop="password">
            <el-input
              v-model="loginForm.password"
              size="large"
              type="password"
              placeholder="请输入密码"
              :prefix-icon="Lock"
              show-password
            />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" size="large" style="width: 100%" @click="handleLogin">
              登录
            </el-button>
          </el-form-item>
        </el-form>

        <!-- 右下角：去注册。router-link 渲染出来就是一个 <a> 链接，点击走 vue-router 跳转 -->
        <div style="text-align: right; font-size: 14px">
          <span style="color: #909399">还没有账号，</span>
          <router-link to="/register" style="color: #409eff; text-decoration: none">
            请注册
          </router-link>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { User, Lock } from '@element-plus/icons-vue'
import { ElLoading, ElMessage } from 'element-plus'
import { login } from '@/api/auth'
import { useUser } from '@/stores/user'

const router = useRouter()

// 登录态的存取"操作台"（见 utils/user.js）：saveLoginData 会把
// token + 用户信息同时写进响应式状态（界面跟着变）和 localStorage（刷新后还在）
const { saveLoginData } = useUser()

// 表单数据：字段名（account / password）和后端 UserLogin 请求体保持一致，
// 请求时不用再改名换姓
const loginForm = reactive({
  account: '',
  password: ''
})

// 校验规则：账号、密码都必填；trigger: 'blur' = 光标离开输入框时触发校验
const rules = {
  account: [{ required: true, message: '请输入账号', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }]
}

// el-form 组件的引用：拿到它才能调 validate() 做校验
const loginFormRef = ref()

// 点击登录：先校验 → 调登录接口并保存登录态 → 成功进后台
const handleLogin = async () => {
  // 1. 表单校验：有必填项没填时 validate() 会失败，输入框标红并中止
  try {
    await loginFormRef.value.validate()
  } catch {
    return
  }

  // 2. 盖一层全屏 loading 遮罩：转圈 + 文字，同时挡住鼠标点击（防止重复提交）
  const loading = ElLoading.service({
    lock: true,
    text: '正在登录...',
    background: 'rgba(255, 255, 255, 0.7)'
  })

  try {
    // 3. 调登录接口：成功时后端返回 token + 用户信息
    const res = await login({ account: loginForm.account, password: loginForm.password })

    // 保存登录态（token + 用户信息）：登录这步才算真正完成，
    // saveLoginData 同时写响应式状态和 localStorage，刷新后登录态还在
    saveLoginData(res.data)

    // 4. 登录成功 → 提示 + 进后台首页
    ElMessage.success('登录成功')
    router.push('/manager/home')
  } catch {
    // 登录失败（账号密码错误、账号被禁用等）：
    // 响应拦截器已经弹过具体错误提示了，这里 catch 只是接住错误不做处理，
    // 不接的话控制台会报"未捕获的 Promise 错误"
  } finally {
    // 5. 不管成功还是失败，遮罩都要关掉，不然页面一直转圈
    loading.close()
  }
}
</script>

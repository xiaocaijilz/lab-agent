<template>
  <div>系统首页</div>

  <!-- 用户信息直接来自"当前用户状态管理处"：
       登录时 saveLoginData 已经写进去了，这里一绑定就能显示，
       不需要发任何请求 -->
  <div style="margin-top: 12px; font-size: 18px">欢迎你，{{ userInfo?.name }}</div>
</template>

<script setup>
import { useUser } from '@/stores/user'

// 解构出响应式的 userInfo：
// 界面绑定它之后，userInfo 一变（比如重新登录、改了名字），这里自动跟着刷新
const { userInfo } = useUser()
</script>

<template>
  <!-- ⑮ 首页按角色裁剪：管理员=完整看板（KPI/趋势/状态分布/热度/待审核/AI 面板），
       学生=轻量个人概览（我的预约各状态 + 快捷入口）。
       role 来自 ④ Pinia store 的 userInfo（登录时写入，刷新后 reloadUser 校准）；
       组件级切换只是体验层，真正的数据权限在后端（/api/stats/* 是 require_admin） -->
  <AdminDashboard v-if="userInfo?.role === 'admin'" />
  <StudentHome v-else />
</template>

<script setup>
import { useUser } from '@/stores/user'
import AdminDashboard from '@/components/AdminDashboard.vue'
import StudentHome from '@/components/StudentHome.vue'

const { userInfo } = useUser()
</script>

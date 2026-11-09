<template>
  <!-- ⑮ 学生首页（轻量版）：欢迎语 + 我的预约各状态统计 + 快捷入口。
       管理员的完整看板见 AdminDashboard.vue；本页不调任何统计接口，
       复用 /api/booking/my 现有数据在前端数状态——学生端零新增后端。 -->
  <div
    style="
      box-sizing: border-box;
      padding: 32px 40px 40px;
      background-color: #fff;
      border: 1px solid #e4e7ed;
      border-radius: 8px;
      box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
    "
  >
    <!-- 欢迎行：和旧首页同款问候，加一行角色说明 -->
    <div style="margin-bottom: 24px">
      <div style="font-size: 20px; font-weight: bold; color: #303133">
        欢迎你，{{ userInfo?.name }}
      </div>
      <div style="font-size: 13px; color: #909399; margin-top: 6px">
        学生账号 · 可预约实验室/设备，预约需管理员审核
      </div>
    </div>

    <!-- 我的预约状态卡片：数据来自 /api/booking/my（全部=已取消/待审核/已通过/已拒绝/已过期） -->
    <div v-loading="loading" style="display: flex; gap: 20px; margin-bottom: 24px">
      <div v-for="card in statCards" :key="card.label" class="stat-card">
        <div class="stat-value" :style="{ color: card.color }">{{ card.value }}</div>
        <div class="stat-label">{{ card.label }}</div>
      </div>
    </div>

    <!-- 快捷入口：三个高频动作一键到达 -->
    <div style="display: flex; gap: 20px">
      <div v-for="link in quickLinks" :key="link.path" class="quick-card">
        <router-link :to="link.path" style="text-decoration: none; color: inherit">
          <div class="quick-icon" :style="{ backgroundColor: link.bg, color: link.color }">
            <el-icon :size="20"><component :is="link.icon" /></el-icon>
          </div>
          <div class="quick-title">{{ link.title }}</div>
          <div class="quick-desc">{{ link.desc }}</div>
        </router-link>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Calendar, ChatDotRound, School } from '@element-plus/icons-vue'
import { useUser } from '@/stores/user'
import { useNotice } from '@/stores/notice'
import { getMyBookings } from '@/api/booking'

const { userInfo } = useUser()

const loading = ref(false)
const myList = ref([])

/** 学生视角的四张卡：全部 / 待审核 / 已通过 / 已关闭（取消+拒绝+过期） */
const statCards = computed(() => {
  const total = myList.value.length
  const by = status => myList.value.filter(b => b.status === status).length
  return [
    { label: '我的预约', value: total, color: '#409EFF' },
    { label: '待审核', value: by(1), color: '#E6A23C' },
    { label: '已通过', value: by(2), color: '#67C23A' },
    { label: '已关闭（取消/拒绝/过期）', value: by(0) + by(3) + by(4), color: '#909399' }
  ]
})

const quickLinks = [
  { path: '/manager/lablist', title: '预约实验室', desc: '浏览实验室与设备，选时段提交预约', icon: School, bg: '#ecf5ff', color: '#409EFF' },
  { path: '/manager/chat', title: 'AI 助手', desc: '问可约性、查设备库存、起草预约', icon: ChatDotRound, bg: '#f0f9eb', color: '#67C23A' },
  { path: '/manager/mybooking', title: '我的预约', desc: '查看审核进度、取消预约', icon: Calendar, bg: '#fdf6ec', color: '#E6A23C' }
]

let lastFetchedAt = 0

async function loadData() {
  loading.value = true
  try {
    // page_size 拉 100：首页只是数个数，一次拉够避免翻页请求
    const res = await getMyBookings({ page: 1, page_size: 100 })
    myList.value = res.data.items || []
    lastFetchedAt = Date.now()
  } finally {
    loading.value = false
  }
}

/** 切回本标签页时补一次刷新（与 AdminDashboard 同款）：刚在别的标签页
 *  提交的预约，切回来不用重新进页面就能看到计数变化 */
function handleVisibility() {
  if (document.visibilityState === 'visible' && Date.now() - lastFetchedAt > 5000) {
    loadData()
  }
}

onMounted(() => {
  loadData()
  window.addEventListener('focus', handleVisibility)
  document.addEventListener('visibilitychange', handleVisibility)
})

onBeforeUnmount(() => {
  window.removeEventListener('focus', handleVisibility)
  document.removeEventListener('visibilitychange', handleVisibility)
})

// ⑲ 人正停在首页时收到审核推送 → 四卡计数立刻刷新。和上面的 focus 补刷
// 互补：focus 兜"别的标签页改了没看到"，WS 兜"本页挂着时服务端变了"——
// 后台标签页也能收到（WS 不依赖页面焦点）
const { last } = useNotice()
watch(last, () => {
  loadData()
})
</script>

<style scoped>
.stat-card {
  flex: 1;
  padding: 18px 20px;
  background-color: #fafafa;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  text-align: center;
}
.stat-value {
  font-size: 26px;
  font-weight: bold;
  line-height: 1.2;
}
.stat-label {
  font-size: 13px;
  color: #909399;
  margin-top: 4px;
}
.quick-card {
  flex: 1;
  padding: 20px;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  background-color: #fafafa;
  transition: box-shadow 0.2s;
  cursor: pointer;
}
.quick-card:hover {
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.1);
}
.quick-icon {
  width: 40px;
  height: 40px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 10px;
}
.quick-title {
  font-size: 15px;
  font-weight: bold;
  color: #303133;
}
.quick-desc {
  font-size: 12px;
  color: #909399;
  margin-top: 4px;
}
</style>

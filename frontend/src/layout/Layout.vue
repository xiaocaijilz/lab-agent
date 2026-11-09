<template>
  <div class="common-layout">
    <el-container class="layout-root" style="height: 100vh">
      <el-header
        style="
          display: flex;
          align-items: center;
          border-bottom: 1px solid #ddd;
          background-color: #fff;
        "
      >
        <el-icon style="margin-right: 8px; font-size: 32px; color: #409eff">
          <Opportunity />
        </el-icon>
        <div style="font-size: 24px; font-weight: bold">智能实验预约系统</div>
        <!-- 右侧：当前登录用户（鼠标悬停出下拉菜单）
             头像和姓名绑定 userInfo（响应式，见 stores/user.js）：
             资料页保存后这里会自动跟着变，不用手动刷新 -->
        <el-dropdown style="margin-left: auto" @command="handleCommand">
          <!-- outline: none —— el-dropdown 渲染时（内部 ElTooltip）会给这个 div 加
               tabindex="0"（键盘可达性），它一旦拿到焦点，浏览器按默认样式画一圈
               黑色焦点框（outline: auto），而且菜单收起后焦点仍留在这里，黑框就一直
               挂在用户名旁边。这里把它关掉；代价是键盘 Tab 到用户名时没有焦点提示
               （教学项目取舍，想要提示可在 global.css 给 :focus-visible 配浅色框） -->
          <div style="display: flex; align-items: center; cursor: pointer; outline: none">
            <!-- avatar 存的是相对路径 /uploads/xxx，走 vite 代理能直接加载；
                 没设头像时 src 是空值，el-avatar 会自动改显示 UserFilled 图标 -->
            <el-avatar :size="36" :icon="UserFilled" :src="userInfo?.avatar || ''" />
            <span style="margin-left: 8px">{{ userInfo?.name || '未登录' }}</span>
          </div>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="profile">个人信息</el-dropdown-item>
              <el-dropdown-item command="password">修改密码</el-dropdown-item>
              <!-- divided：在该项上方画一条分割线，把"跳转类"和"退出类"分开 -->
              <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </el-header>
      <el-container class="layout-body">
        <el-aside width="220px">
          <el-menu style="height: 100%" router :default-active="$route.path">
            <!-- ⑲ 徽标：学生收到审核通知后，系统首页和我的预约两个入口带未读数
                 （el-badge 的 hidden 控制显示；进入这两页时路由 watch 清零） -->
            <el-menu-item index="/manager/home">
              <el-icon><icon-menu /></el-icon>
              <el-badge :value="unread" :hidden="unread === 0" :offset="[4, 0]" style="width: 100%">
                <span>系统首页</span>
              </el-badge>
            </el-menu-item>
            <!-- AI 助手：学生专属菜单（2026-11-09 起从管理员端移除——⑳ admin AI
                 角色化决定不做，AI 助手定位收敛为学生端智能预约入口）。
                 直接输 URL 会被路由守卫拦回首页，后端 /api/chat 还有 403 兜底 -->
            <el-menu-item v-if="userInfo?.role !== 'admin'" index="/manager/chat">
              <el-icon><ChatDotRound /></el-icon>
              <span>AI 助手</span>
            </el-menu-item>
            <!-- 实验室管理：和用户管理一样是管理员专属，对学生隐藏菜单。
                 直接输 URL 会被路由守卫 + 后端 require_admin 双重拦截 -->
            <el-menu-item v-if="userInfo?.role === 'admin'" index="/manager/lab">
              <el-icon><School /></el-icon>
              <span>实验室管理</span>
            </el-menu-item>
            <!-- 实验室列表：学生专属菜单。学生看到的是实验室卡片（预约
                 实验室的入口，lablist.vue），卡片上的"查看设备"跳到该实验室
                 的设备页（labequ.vue，只读）。管理员的实验室入口是上面的
                 "实验室管理"，所以这里对学生才显示 -->
            <el-menu-item v-if="userInfo?.role !== 'admin'" index="/manager/lablist">
              <el-icon><School /></el-icon>
              <span>实验室列表</span>
            </el-menu-item>
            <!-- 设备列表管理：管理员专属菜单（学生的设备查看入口在实验室
                 卡片里，不需要独立菜单）。直接输 URL 会被路由守卫 +
                 后端写接口 require_admin 双重拦截 -->
            <el-menu-item v-if="userInfo?.role === 'admin'" index="/manager/equ">
              <el-icon><Cpu /></el-icon>
              <span>设备列表管理</span>
            </el-menu-item>
            <!-- 审核预约：管理员专属菜单（学生的预约入口是下面的"我的预约"）。
                 直接输 URL 会被路由守卫 + 后端 require_admin 双重拦截 -->
            <el-menu-item v-if="userInfo?.role === 'admin'" index="/manager/bookingadmin">
              <el-icon><Checked /></el-icon>
              <span>审核预约</span>
            </el-menu-item>
            <!-- 我的预约：学生查看/取消自己的预约（含审核状态：待审核/
                 已通过/已拒绝/已过期，管理员审核入口是上面的"审核预约"） -->
            <el-menu-item v-if="userInfo?.role !== 'admin'" index="/manager/mybooking">
              <el-icon><Calendar /></el-icon>
              <el-badge :value="unread" :hidden="unread === 0" :offset="[4, 0]" style="width: 100%">
                <span>我的预约</span>
              </el-badge>
            </el-menu-item>
            <!-- 用户管理：只对管理员显示。隐藏菜单只是"看不到入口"，
                 后端接口还有 require_admin 兜底——直接输 URL 会被路由守卫 + 接口 403 双重拦截 -->
            <el-menu-item v-if="userInfo?.role === 'admin'" index="/manager/user">
              <el-icon><UserFilled /></el-icon>
              <span>用户管理</span>
            </el-menu-item>
            <!-- 操作日志（全栈补强 ③）：管理员查看敏感操作留痕，只读页。
                 和用户管理同一套三层防护：菜单隐藏 + 路由守卫 + 后端 require_admin -->
            <el-menu-item v-if="userInfo?.role === 'admin'" index="/manager/auditlog">
              <el-icon><Document /></el-icon>
              <span>操作日志</span>
            </el-menu-item>
          </el-menu>
        </el-aside>
        <el-main>
          <router-view />
        </el-main>
      </el-container>
    </el-container>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, watch } from 'vue'
import { Menu as IconMenu, School, Cpu, UserFilled, Opportunity, Calendar, Checked, ChatDotRound, Document } from '@element-plus/icons-vue'
import { ElLoading, ElMessage, ElNotification } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import { useUser } from '@/stores/user'
import { useNotice } from '@/stores/notice'
import { connectWs, disconnectWs } from '@/utils/ws'
import { logout } from '@/api/auth'

const router = useRouter()
const route = useRoute()

// userInfo：右上角显示姓名和头像（响应式——资料页改了 name/avatar 后这里自动刷新）；
// clearLoginData：退出登录用，localStorage 和内存里的 userInfo 一起清，
// 避免残留上一个用户的姓名（详见 utils/user.js）
const { userInfo, clearLoginData } = useUser()
// ⑲ 审核通知状态：unread 未读数（菜单徽标）、last 最近一条（页面 watch 刷新用）
const { unread, pushNotice, clearUnread } = useNotice()

// ==================== ⑲ WebSocket 审核通知（学生登录即连、退出即断） ====================
// WS 不依赖页面焦点：后台标签页/最小化也能收（和看板的 focus 补刷互补）。
// 只给非管理员连：通知场景只有"审核结果推给学生"，管理员不产生订阅。
// 服务端推送的每条消息都在这里按 type 分发，UI 联动走 notice store。

/** WS 消息分发：booking_review = 审核通过/拒绝推送 */
function handleWsMessage(msg) {
  if (msg.type !== 'booking_review') {
    return
  }
  pushNotice(msg) // 徽标 + 页面刷新联动（mybooking/StudentHome watch last）
  const approved = msg.status === 2
  // 弹窗：全局右下角，页面不可见时也弹（浏览器通知权限另说，这里用站内弹窗）
  ElNotification({
    title: approved ? '预约审核通过' : '预约审核未通过',
    message: msg.message,
    type: approved ? 'success' : 'error',
    duration: 6000
  })
}

onMounted(() => {
  if (userInfo.value?.role !== 'admin') {
    connectWs(handleWsMessage)
  }
})

// 退出登录走路由跳转时组件卸载，这里是"断开 WS"的兜底（正常路径在
// handleCommand 的 finally 里主动断，见下）
onBeforeUnmount(() => {
  disconnectWs()
})

// 进入首页/我的预约（审核状态的两处展示页）→ 徽标清零：看过了就不再提醒
watch(
  () => route.path,
  (path) => {
    if (path === '/manager/home' || path === '/manager/mybooking') {
      clearUnread()
    }
  }
)

// 下拉菜单里点了某一项时触发，command 就是被点那一项上写的 command 值
const handleCommand = async (command) => {
  // 个人信息：跳到资料页（它挂在需要登录的 /manager 下面，
  // 路由守卫会自动放行已登录用户）
  if (command === 'profile') {
    router.push('/manager/profile')
    return
  }

  // 修改密码：跳到改密页（同样挂在 /manager 下，登录守卫自动放行）
  if (command === 'password') {
    router.push('/manager/password')
    return
  }

  if (command !== 'logout') return

  // 1. 盖一层全屏 loading 遮罩：旋转图标 + 文字，同时挡住鼠标点击
  const loading = ElLoading.service({
    lock: true,
    text: '正在退出登录...',
    background: 'rgba(255, 255, 255, 0.7)'
  })

  // 2. 调后端退出接口：服务端把该 token 的 jti 写进 Redis 黑名单（TTL=剩余
  //    有效期），之后旧 token 再访问任何接口都会被 401 挡下（服务端主动吊销）
  try {
    await logout()
    ElMessage.success('已退出登录')
  } catch (e) {
    // 接口失败（后端/Redis 挂了）也不挡用户退出：照常清本地登录态。
    // 代价只是这条 token 服务端仍有效到自然过期——和改造前行为一致
    console.warn('退出接口调用失败，仍清理本地登录态：', e)
  } finally {
    loading.close() // 关掉遮罩
    // ⑲ 先断 WS 再清登录态：晚一步的话，断线重连逻辑可能拿着已吊销的
    // token 去重试（白打一轮 401 握手）
    disconnectWs()
    // 清空登录态：路由守卫有"已登录访问登录页会弹回后台"的规则，
    // 不清 token 的话下面跳 /login 会被守卫弹回后台，退出登录等于没退。
    // clearLoginData 同时清 localStorage 和内存状态（见 utils/user.js）
    clearLoginData()
    router.push('/login') // 回到登录页
  }
}
</script>

<style scoped>
/* 布局高度链：整页钉死一屏，滚动只发生在内容区内部，侧边栏永不跟着变长。
   - common-layout 兜底：body 级页面滚动彻底关掉；
   - layout-body（header 下的 aside+main 容器）是 flex 链里唯一"内容驱动
     高度"的环节——min-height: 0 禁止它被内容撑高，overflow: hidden 保证
     超出部分交给 el-main（自带 overflow: auto）或页面自己（如聊天页
     chat-body 的 overflow-y）滚动；
   - el-main 的 overflow: auto 是 Element Plus 默认值，普通内容页（列表/
     表格）继续在 el-main 里滚，聊天页 height: 100% 在自己内部滚，两边
     互不影响。 */
.common-layout {
  height: 100vh;
  overflow: hidden;
}
.layout-body {
  min-height: 0;
  overflow: hidden;
}
</style>

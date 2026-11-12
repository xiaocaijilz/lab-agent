import { createRouter, createWebHistory } from 'vue-router'
import { ElMessage } from 'element-plus'
import { getToken, getUserInfo } from '@/utils/auth'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    // 访问根路径时重定向到登录页
    {
      path: '/',
      redirect: '/login'
    },
    // 登录页：独立页面，不套后台外壳
    {
      path: '/login',
      name: 'Login',
      component: () => import('@/views/login.vue')
    },
    // 注册页：独立页面，不套后台外壳
    {
      path: '/register',
      name: 'Register',
      component: () => import('@/views/register.vue')
    },
    // 后台整体框架（外壳）：头部 + 左侧菜单 + 右侧内容区
    {
      path: '/manager',
      component: () => import('@/layout/Layout.vue'),
      redirect: '/manager/home',
      // meta.requiresAuth = 这个路由（包括它下面所有子路由）需要登录才能进。
      // 写在父路由上，子路由会自动继承，不用每个子路由都写一遍
      meta: { requiresAuth: true },
      children: [
        // 子路由：会渲染在 Layout.vue 右侧 el-main 里的 <router-view> 中
        {
          path: '/manager/home',
          name: 'Home',
          component: () => import('@/views/home.vue')
        },
        {
          path: '/manager/lab',
          name: 'Lab',
          // 实验室管理是管理员专属功能（和用户管理一致）：菜单对学生隐藏，
          // 这里再拦一道直接输 URL 的；后端 lab 接口全部 require_admin 兜底
          meta: { requiresAdmin: true },
          component: () => import('@/views/lab.vue')
        },
        {
          path: '/manager/equ',
          name: 'Equ',
          // 设备列表管理是管理员专属功能（和实验室管理一致）：菜单对
          // 学生隐藏，这里再拦一道直接输 URL 的；后端写接口 require_admin 兜底
          meta: { requiresAdmin: true },
          component: () => import('@/views/equ.vue')
        },
        {
          path: '/manager/bookingadmin',
          name: 'BookingAdmin',
          // 审核预约是管理员专属（和设备列表管理一致）：菜单对学生隐藏，
          // 这里再拦一道直接输 URL 的；后端三个接口 require_admin 兜底
          meta: { requiresAdmin: true },
          component: () => import('@/views/bookingadmin.vue')
        },
        // ㉕ 设备报修管理：管理员专属（学生端入口是"我的报修"）。
        // 菜单对学生隐藏 + 这里拦直接输 URL 的；后端管理接口 @RequireAdmin 兜底
        {
          path: '/manager/repairadmin',
          name: 'RepairAdmin',
          meta: { requiresAdmin: true },
          component: () => import('@/views/repairadmin.vue')
        },
        // ㉕ 报修处理详情：管理员专属；:id 是报修单 id，详情页自己拉数据
        {
          path: '/manager/repairdetail/:id',
          name: 'RepairDetail',
          meta: { requiresAdmin: true },
          component: () => import('@/views/repairdetail.vue')
        },
        {
          path: '/manager/lablist',
          name: 'LabList',
          // 实验室列表：学生专属（预约实验室的入口，登录即可访问）。
          // 管理员看实验室走的是上面的"实验室管理"（/manager/lab）
          component: () => import('@/views/lablist.vue')
        },
        {
          path: '/manager/labeq',
          name: 'LabEqu',
          // 实验室设备页：学生从实验室卡片点"查看设备"跳进来，
          // lab_id 走 URL query（?lab_id=9），登录即可访问
          component: () => import('@/views/labequ.vue')
        },
        {
          path: '/manager/mybooking',
          name: 'MyBooking',
          // 我的预约：登录即可访问（学生查看/取消自己的预约），
          // 不需要 requiresAdmin——后端按 token 里的人过滤数据，天然安全
          component: () => import('@/views/mybooking.vue')
        },
        // ㉕ 我的报修：学生专属（后端三个接口都是 @RequireStudent，管理员调 403），
        // meta.studentOnly 由全局守卫拦下管理员（与 AI 助手同款体验层拦截），
        // 后端 @RequireStudent 还有 403 兜底
        {
          path: '/manager/myrepair',
          name: 'MyRepair',
          meta: { studentOnly: true },
          component: () => import('@/views/myrepair.vue')
        },
        // ㉕ 我的报修详情：同上学生专属；:id 是报修单 id，后端按 token 校验归属
        {
          path: '/manager/myrepair/:id',
          name: 'MyRepairDetail',
          meta: { studentOnly: true },
          component: () => import('@/views/myrepairdetail.vue')
        },
        {
          path: '/manager/user',
          name: 'User',
          // meta.requiresAdmin = 只有管理员能进：和父路由的 requiresAuth 一样，
          // 由全局守卫统一检查（子路由自己的 meta 会合并进 to.meta）
          meta: { requiresAdmin: true },
          component: () => import('@/views/user.vue')
        },
        {
          path: '/manager/auditlog',
          name: 'AuditLog',
          // 操作日志是管理员专属（全栈补强 ③）：菜单对学生隐藏，
          // 这里再拦一道直接输 URL 的；后端 /api/audit-log/list 也 require_admin 兜底
          meta: { requiresAdmin: true },
          component: () => import('@/views/auditlog.vue')
        },
        // AI 助手：学生专属（2026-11-09 起）。meta.studentOnly 由全局守卫拦下
        // 管理员——与 requiresAdmin 对称的体验层拦截；后端 /api/chat 还有 403 兜底
        {
          path: '/manager/chat',
          name: 'Chat',
          meta: { studentOnly: true },
          component: () => import('@/views/chat.vue')
        },
        // 个人信息页：从右上角下拉菜单的"个人信息"进来
        // （不在左侧菜单里，所以不需要对应的 el-menu-item）
        {
          path: '/manager/profile',
          name: 'Profile',
          component: () => import('@/views/profile.vue')
        },
        // 修改密码页：从右上角下拉菜单的"修改密码"进来（同样不在左侧菜单里）
        {
          path: '/manager/password',
          name: 'Password',
          component: () => import('@/views/password.vue')
        }
      ]
    },
    // 兜底：任何不存在的路径都重定向回登录页
    {
      path: '/:pathMatch(.*)*',
      redirect: '/login'
    }
  ]
})

/**
 * 全局前置守卫：每一次路由跳转（包括首次打开页面）都会先过这里。
 * 三种返回：
 *   return 一个地址  → 改道去那个地址（路由对象或路径字符串）
 *   return false     → 取消本次跳转，留在当前页
 *   什么都不 return  → 放行
 */
router.beforeEach((to) => {
  const token = getToken()

  // 1. 没登录就去需要登录的页面（后台 /manager 下的页面）→ 改道登录页
  if (to.meta.requiresAuth && !token) {
    return { name: 'Login' }
  }

  // 2. 需要管理员身份的页面（用户管理）：按 localStorage 里的 role 拦一道。
  //    这只是"体验层"（把进不去的页面拦在跳转之前），真正的权限由后端
  //    require_admin 依赖把关——即使有人改 localStorage 骗过这里，接口仍会 403。
  //    已知取舍：localStorage 里的 role 可能不是最新（比如管理员身份被回收），
  //    本轮接受；要更严谨可在守卫里实时调 GET /api/user/me 校验
  if (to.meta.requiresAdmin) {
    const info = getUserInfo()
    if (!info || info.role !== 'admin') {
      ElMessage.warning('仅管理员可访问')
      return { name: 'Home' }
    }
  }

  // 2.5 学生专属页面（AI 助手）：管理员被拦回首页。与 requiresAdmin 对称的
  //     体验层拦截，真正的产品边界由后端 /api/chat 的角色校验把关——
  //     管理员即使改 localStorage 骗过这里，接口仍会 403
  if (to.meta.studentOnly) {
    const info = getUserInfo()
    if (info && info.role === 'admin') {
      ElMessage.info('AI 助手仅学生可用')
      return { name: 'Home' }
    }
  }

  // 3. 已登录还去登录页 / 注册页 → 拦回后台首页
  //    注意：Layout 里"退出登录"必须先清掉 token 再跳登录页，
  //    不然会被这条规则弹回后台，退出登录等于没退
  if (token && (to.name === 'Login' || to.name === 'Register')) {
    return { path: '/manager/home' }
  }
})

export default router

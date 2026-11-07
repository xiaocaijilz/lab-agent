/**
 * "当前用户"状态的 Pinia store（全栈补强 ④：状态管理从手写 composable 迁到官方库）
 *
 * 迁移前这里是一个手写的模块级 ref 单例（utils/user.js）——它解决的问题和
 * Pinia 一模一样：多个页面（导航栏/资料页/用户管理……）要共享同一份会变的
 * 全局数据（登录用户信息），改一处其它页面自动跟着变。迁移是"把同一套
 * 逻辑搬进官方框架"：state 还是那个响应式数据，actions 还是那五个函数，
 * 持久化分工不变（token/localStorage 仍归 utils/auth.js 管，见下）。
 *
 * 和 utils/auth.js 的分工（保留迁移前的设计）：
 *   auth.js 管"存哪里"——localStorage 读写工具（死数据，界面不会自动变），
 *   也被 request.js 拦截器 / router 守卫直接使用，所以 token 不进 store；
 *   本 store 管"状态"——在它上面包一层响应式，让界面能跟着变。
 *
 * 页面里的用法（<script setup> 中，迁移前后调用方式完全不变）：
 *     import { useUser } from '@/stores/user'
 *     const { userInfo, reloadUser } = useUser()   // 用到哪个解构哪个
 *
 * 为什么不直接用 useUserStore 解构（Pinia 高频坑）：
 *   const { userInfo } = useUserStore() 里的 userInfo 会失去响应性——Pinia 的
 *   state 挂在 reactive 对象上，直接解构拿到的只是当时的快照值，之后 store
 *   里改了它、解构出去的这个不会跟着变。正确姿势是 storeToRefs（把 state
 *   取成 ref，ref 是引用语义，解构不丢响应性）。本文件底部的 useUser()
 *   把这层 storeToRefs 包好，页面解构时拿到的 userInfo 仍是 ref——模板
 *   自动解包、脚本里 .value 访问，两种用法都和迁移前逐字一致。
 */

import { ref } from 'vue'
import { defineStore, storeToRefs } from 'pinia'
import { getUserInfo, removeToken, removeUserInfo, setToken, setUserInfo } from '@/utils/auth'
// 接口调用统一走 api 层（页面 → api → request 的分层约定）；
// 必须起别名：本文件上面已经从 utils/auth 引入了同名的 getUserInfo
//（那个是读 localStorage 缓存，这个是调后端接口），不起别名会重复声明报错
import { getUserInfo as fetchUserInfo } from '@/api/user'

/**
 * setup 风格的 user store：回调里写的 ref/函数就是 state/actions，
 * return 什么暴露什么（和项目全部 <script setup> 组合式风格一致）。
 * Pinia 保证整个应用共享同一个 store 实例（等价于迁移前的模块级单例）。
 */
export const useUserStore = defineStore('user', () => {
  // state：初值从 localStorage 恢复——刷新先显示缓存，再靠 reloadUser 校准
  const userInfo = ref(getUserInfo())

  /** 把一份新的用户数据写进"当前用户状态"：界面 + localStorage 一起更新 */
  function updateUser(data) {
    userInfo.value = data // 响应式：用了 userInfo 的界面自动刷新
    setUserInfo(data) // 持久化：刷新页面后初值还能从这里恢复
  }

  /** 登录/注册成功后调用：把 token 和用户信息都安顿好（data 就是接口返回的那份） */
  function saveLoginData(data) {
    setToken(data.token) // token 归 utils/auth.js 管
    updateUser(data.user) // 用户信息：一份给界面（响应式），一份进 localStorage
  }

  /** 退出登录时调用：把登录态彻底清干净（localStorage 和内存里的响应式状态一起清）
   *
   * 只清 localStorage 是不够的：内存里的 userInfo 还留着上一个人的数据，
   * 界面正用着它（比如首页的"欢迎你，xxx"）就会显示上一个用户的姓名。
   * 两边一起清，才不会出现"退出了还顶着旧名字"的情况。
   */
  function clearLoginData() {
    removeToken() // localStorage：清 token
    removeUserInfo() // localStorage：清用户信息
    userInfo.value = null // 响应式状态：界面立刻跟着变
  }

  /** 从后端重新拉取当前用户：刷新页面 / 进后台时调用，校准本地缓存 */
  async function reloadUser() {
    // fetchUserInfo 就是 api/user.js 里的 GET /api/user/me（import 时起了别名，
    // 和 utils/auth 里"读 localStorage 缓存"的 getUserInfo 区分开）；
    // token 由 request 的请求拦截器自动带上；token 失效时拦截器会清登录态踢回登录页
    const res = await fetchUserInfo()
    updateUser(res.data)
  }

  return { userInfo, updateUser, saveLoginData, clearLoginData, reloadUser }
})

/**
 * 页面用的薄封装：storeToRefs 解 state 保响应性（理由见文件头注释），
 * actions 是函数直接返回。迁移前 7 个页面就是这么调用 useUser() 的，
 * 所以它们只改 import 路径、页面代码零改动。
 */
export function useUser() {
  const store = useUserStore()
  const { userInfo } = storeToRefs(store)
  return {
    userInfo,
    updateUser: store.updateUser,
    saveLoginData: store.saveLoginData,
    clearLoginData: store.clearLoginData,
    reloadUser: store.reloadUser
  }
}

/**
 * "当前用户"状态的集中管理处（Vue 3 组合式函数 composable）
 *
 * 解决的问题：登录后用户信息要在很多地方用——
 * 导航栏显示"欢迎，xxx"、资料页表单回填、刷新页面后恢复……
 * 如果每个页面各自去 localStorage 读，改了一处其它地方不会跟着变。
 * 所以集中在这里管理：
 *
 *   userInfo       响应式数据：界面哪里用了它，它一变界面自动刷新
 *   saveLoginData  登录成功后调用：token + 用户信息一次存好
 *   updateUser     把一份新的用户数据写进状态（响应式 + localStorage 一起）
 *   reloadUser     从后端重新拉当前用户（GET /api/user/me），刷新页面用
 *   clearLoginData 退出登录时调用：token + 用户信息一起清掉（内存 + localStorage）
 *
 * 和 utils/auth.js 的分工：
 *   auth.js 管"存哪里"——localStorage 读写工具（死数据，界面不会自动变）
 *   user.js 管"状态"——在它上面包一层响应式，让界面能跟着变
 *
 * 页面里的用法（<script setup> 中）：
 *     import { useUser } from '@/utils/user'
 *     const { userInfo, reloadUser } = useUser()   // 用到哪个解构哪个
 */

import { ref } from 'vue'
import { getUserInfo, removeToken, removeUserInfo, setToken, setUserInfo } from '@/utils/auth'
// 接口调用统一走 api 层（页面 → api → request 的分层约定）；
// 必须起别名：本文件上面已经从 utils/auth 引入了同名的 getUserInfo
//（那个是读 localStorage 缓存，这个是调后端接口），不起别名会重复声明报错
import { getUserInfo as fetchUserInfo } from '@/api/user'

// 注意这个 ref 写在模块级（函数外面）：
// 整个应用共用同一份，导航栏和资料页看到的永远是同一个对象。
// 如果写在 useUser() 里面，每调用一次就新建一份，两个页面会各说各话
const userInfo = ref(getUserInfo()) // 初始值从 localStorage 恢复：刷新先显示缓存，再靠 reloadUser 校准

/** 把一份新的用户数据写进"当前用户状态"：界面 + localStorage 一起更新 */
function updateUser(data) {
  userInfo.value = data // 响应式：用了 userInfo 的界面自动刷新
  setUserInfo(data) // 持久化：刷新页面后初始值还能从这里恢复
}

/** 登录成功后调用：把 token 和用户信息都安顿好（data 就是登录接口返回的那份） */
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

/** 页面在 <script setup> 里调用它，一行拿到上面四样东西 */
export function useUser() {
  return { userInfo, saveLoginData, updateUser, reloadUser, clearLoginData }
}

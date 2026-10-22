/**
 * axios 封装：全前端所有请求的统一出口
 *
 * 页面和接口层都不直接 import axios，而是 import 这个 request。
 * "发请求"的公共逻辑（带 token、错误提示、401 处理）只写一次，
 * 挂在下面两个拦截器上：
 *
 *   请求拦截器：请求发出去之前自动加请求头 Authorization: Bearer <token>
 *   响应拦截器：响应回来后统一处理——成功交出 data，
 *              失败统一弹提示，401 就清登录态踢回登录页
 */

import axios from 'axios'
import { ElMessage } from 'element-plus'

import router from '@/router'
import { getToken, removeToken, removeUserInfo } from '@/utils/auth'

// 创建一个 axios 实例（相当于一个"配置好的 request 工具"）
const request = axios.create({
  // 故意不写 baseURL：接口路径只写 '/api/xxx' 这种相对地址，
  // 请求会打到 vite 自己（5173），由 vite 的代理转发给 8000 的后端
  // （代理配置见 vite.config.js）。好处是前端代码里不再出现后端地址，
  // 以后换端口 / 部署时只改 vite.config.js 一处。
  // 后端 main.py 的 CORS 配置保留着：万一哪天不走代理直接跨域访问，还能兜底
  //
  // 超时：超过 10 秒后端还没响应就主动断开，避免页面一直转圈
  timeout: 10000
})

// ==================== 请求拦截器 ====================
// 每个请求真正发出去之前都会先过这里
request.interceptors.request.use(
  (config) => {
    // 登录后本地存了 token：取出来按后端要求的格式塞进请求头
    const token = getToken()
    if (token) {
      // 必须是 "Bearer <token>" 这个写法（Bearer 后有空格）：
      // 后端 HTTPBearer 只认这种格式
      config.headers.Authorization = `Bearer ${token}`
    }
    return config // 必须 return：不返回的话请求就发不出去了
  },
  (error) => Promise.reject(error)
)

// ==================== 响应拦截器 ====================
// 后端响应回来（或出错）之后先过这里，再决定交给页面什么
request.interceptors.response.use(
  (response) => {
    // 2xx 走到这。后端统一格式是 {code, message, data}，
    // 这里把整个响应体交出去，页面用 res.data.xxx 取自己要的数据
    return response.data
  },
  (error) => {
    // 非 2xx 走到这。因为后端把 HTTP 状态码设得和 code 一致，
    // 所以 401/403/400 这类业务失败全是从这里进来的
    const res = error.response

    if (res) {
      // 后端返回了统一格式的错误体 {code, message, data:null}：
      // 直接拿 message 弹给用户看
      ElMessage.error(res.data?.message || `请求失败（${res.status}）`)

      // 401 = token 没带 / 无效 / 已过期：清干净本地登录态，踢回登录页
      if (res.status === 401) {
        removeToken()
        removeUserInfo()
        router.push('/login')
      }
    } else if (error.code === 'ECONNABORTED') {
      // 超时：10 秒都没等到后端响应
      ElMessage.error('请求超时，请稍后再试')
    } else {
      // error.response 都没有 = 请求根本没到后端（后端没启动 / 断网）
      ElMessage.error('网络异常，请确认后端服务已启动')
    }

    // 弹提示只是"顺便"——错误继续抛给调用方，
    // 页面想在失败时额外做点什么（比如清空表单）还能自己 catch
    return Promise.reject(error)
  }
)

export default request

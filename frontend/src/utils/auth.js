/**
 * token + 用户信息的统一存取处（前端的"钥匙保管员"）
 *
 * 整个前端只有这个文件知道登录态存放在哪、键名叫什么。
 * 需要登录态的地方一律 import 这几个函数，谁都不许自己直接读写 localStorage：
 *
 *   token（登录凭证，后端说了算）：
 *     登录成功    → setToken(token)      把后端发的 token 存起来
 *     发请求之前  → getToken()           取出来塞进请求头（axios 请求拦截器里用）
 *     退出 / 401  → removeToken()        清掉（用户被踢回登录页时也要清）
 *
 *   用户信息（id、账号、姓名、角色等，只负责"显示"）：
 *     登录成功    → setUserInfo(user)    把登录接口返回的 user 存起来
 *     进后台时    → getUserInfo()        取出来显示"欢迎，xxx"、按角色画菜单
 *     退出 / 401  → removeUserInfo()     和 removeToken 一起清
 *
 * 为什么存 localStorage：关掉浏览器、刷新页面都还在，
 * 用户不用每次打开网页都重新登录；刷新后 getToken() 还能拿到 token，
 * 配合后端的 GET /api/user/me 就能确认"我还登录着没"。
 */

// 两个键名只在这两行出现。
// 以后想改名（比如 'lab-token'）只改这里，用到的地方一行都不用动——
// 这就是"统一存取处"的好处
const TOKEN_KEY = 'token'
const USER_KEY = 'user'

/** 存 token：登录接口成功返回后调用 */
export function setToken(token) {
  localStorage.setItem(TOKEN_KEY, token)
}

/** 取 token：没登录过时返回 null（前端靠判断它来知道"登没登录"） */
export function getToken() {
  return localStorage.getItem(TOKEN_KEY)
}

/** 清 token：退出登录、token 过期被后端返回 401 时调用 */
export function removeToken() {
  localStorage.removeItem(TOKEN_KEY)
}

/** 存用户信息：登录接口返回的 user 对象（UserOut：id、账号、姓名、角色……不含密码） */
export function setUserInfo(user) {
  // localStorage 只能存字符串，对象要先 JSON.stringify 序列化成文本
  localStorage.setItem(USER_KEY, JSON.stringify(user))
}

/** 取用户信息：返回对象；从没存过时返回 null */
export function getUserInfo() {
  const raw = localStorage.getItem(USER_KEY)
  // 没存过时 raw 是 null，直接 JSON.parse(null) 会得到 null 不算错，
  // 但写清楚判断更好读；存过则 JSON.parse 还原成对象
  return raw ? JSON.parse(raw) : null
}

/** 清用户信息：和 removeToken 一起，在退出登录 / 收到 401 时调用 */
export function removeUserInfo() {
  localStorage.removeItem(USER_KEY)
}

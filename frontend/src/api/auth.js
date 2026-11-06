/**
 * 认证相关的"接口封装"：后端 /api/auth/* 的接口 = 这里一个函数
 *
 * 注意它和 utils/auth.js 同名但职责完全不同，别混了：
 *   utils/auth.js  → 管 token "存哪里"（localStorage 存取工具）
 *   本文件          → 管登录/注册接口"怎么调"（import request，定义 login / register 函数）
 *
 * 这对同名文件在后端也有一份，正好一一对应：
 *   app/dependencies/auth.py（验证登录态的工具）  ↔  utils/auth.js
 *   app/api/auth.py（登录/注册接口本体）          ↔  api/auth.js
 *
 * 分层约定：页面 → api（接口）→ request（axios）。
 * 后端对应结构：app/api/auth.py（接口，只转发）→ app/services/auth.py（业务逻辑）。
 */

import request from '@/utils/request'

/** 登录：POST /api/auth/login。成功返回 {token, user}；失败（密码错/禁用）由响应拦截器统一弹提示 */
export function login(data) {
  return request.post('/api/auth/login', data)
}

/** 注册：POST /api/auth/register。成功返回新用户信息；失败（账号被占用等）由响应拦截器统一弹提示 */
export function register(data) {
  return request.post('/api/auth/register', data)
}

/**
 * 退出登录：POST /api/auth/logout。服务端把该 token 的 jti 写进 Redis 黑名单
 * （TTL=剩余有效期），旧 token 即刻失效。调用方（Layout）在成功回调里清本地登录态。
 */
export function logout() {
  return request.post('/api/auth/logout')
}

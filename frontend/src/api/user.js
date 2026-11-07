/**
 * 用户资料相关的"接口封装"：后端 /api/user/* 的接口 = 这里一个函数
 *
 * 别和 utils/auth.js 里的同名函数 getUserInfo 搞混，两者职责完全不同：
 *   utils/auth.js 的 getUserInfo  → 读 localStorage 里的用户信息缓存（本地、同步）
 *   本文件的        getUserInfo  → 调后端 GET /api/user/me 拉最新资料（网络请求）
 * 所以 stores/user.js 引入本文件时起了别名 fetchUserInfo 加以区分。
 *
 * 分层约定：页面 → api（接口封装）→ request（axios）。
 */

import request from '@/utils/request'

/** 拉取当前登录用户资料：GET /api/user/me。
 *  失败（token 失效等）由响应拦截器统一弹提示并踢回登录页 */
export function getUserInfo() {
  return request.get('/api/user/me')
}

/** 修改当前登录用户资料：PUT /api/user/me。
 *  传哪个字段就改哪个（后端是部分更新），比如 {name, email, phone} 或 {avatar}；
 *  邮箱/手机号被别的账号占用时返回 400，由响应拦截器弹提示 */
export function updateUserInfo(data) {
  return request.put('/api/user/me', data)
}

/** 修改当前登录用户密码：PUT /api/user/me/password。
 *  传 {old_password, new_password}（snake_case 对齐后端 UserPasswordUpdate）；
 *  旧密码错误 / 新旧密码相同时后端返回 400，由响应拦截器弹提示 */
export function changePassword(data) {
  return request.put('/api/user/me/password', data)
}

/** 管理员分页查询用户列表：GET /api/user/list。
 *  params：{ page, page_size, keyword }——page_size 是 snake_case，和后端 Query 参数对齐；
 *  keyword 可传空串（后端 strip 后当作"不筛选"）。
 *  非管理员调用后端会返 403，由响应拦截器统一弹提示 */
export function getUserList(params) {
  return request.get('/api/user/list', { params })
}

/** 管理员新增用户：POST /api/user。
 *  传 {account, password, name, role, email?, phone?}——role 可选默认 student；
 *  没有 avatar 字段：新建用户的头像统一是默认头像（后端 avatar 存 null，
 *  前端 el-avatar 回退显示默认图标）。
 *  账号/邮箱/手机号被占用时返回 400，由响应拦截器统一弹提示 */
export function createUser(data) {
  return request.post('/api/user', data)
}

/** 管理员编辑指定用户：PUT /api/user/{id}。
 *  传哪个字段改哪个（后端部分更新），password 传了就重置密码；
 *  email/phone 传空串 = 清空联系方式（后端转 null）；
 *  用户不存在返回 404、邮箱/手机号被占用返回 400，均由拦截器弹提示 */
export function updateUserById(id, data) {
  return request.put(`/api/user/${id}`, data)
}

/** 管理员删除指定用户：DELETE /api/user/{id}。
 *  删除当前登录账号时后端返回 400（"不能删除当前登录的账号"），由拦截器弹提示 */
export function deleteUser(id) {
  return request.delete(`/api/user/${id}`)
}

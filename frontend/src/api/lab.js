/**
 * 实验室相关的"接口封装"：后端 /api/lab/* 的接口 = 这里一个函数
 *
 * 和 api/user.js 同一个分层约定：页面 → api（接口封装）→ request（axios）。
 * 权限（和后端 api/lab.py 对应）：管理接口（列表/新增/编辑/删除）是
 * "管理员专属"，全部挂 require_admin——非管理员调用返 403 由拦截器弹提示；
 * 学生用的只读接口走 getStudentLabList / getStudentLabById / getLabOptions
 * （挂 get_current_user，登录即可）。
 * 前端配套：实验室管理菜单只对管理员显示（Layout.vue），/manager/lab 路由
 * 带 requiresAdmin 守卫（router/index.js），和接口层一起构成三层拦截。
 */

import request from '@/utils/request'

/** 实验室分页列表：GET /api/lab/list（管理员专属）。
 *  params：{ page, page_size, keyword }——keyword 模糊匹配名称/位置/简介，
 *  可传空串（后端 strip 后当作"不筛选"） */
export function getLabList(params) {
  return request.get('/api/lab/list', { params })
}

/** 学生实验室分页列表：GET /api/lab/student（登录即可）。
 *  params：{ page, page_size, keyword }——keyword 模糊匹配名称/位置/简介。
 *  学生"实验室列表"页（lablist.vue）的卡片数据源；和管理员的 getLabList
 *  走同一个后端 service（数据/分页/搜索逻辑一致），区别只在接口层权限。
 *  停用的实验室也返回——卡片上贴"停用"角标、预约按钮禁用 */
export function getStudentLabList(params) {
  return request.get('/api/lab/student', { params })
}

/** 学生查单个实验室：GET /api/lab/student/{id}（登录即可）。
 *  实验室设备页（labequ.vue）的头部信息用——实验室可能一台设备都没有，
 *  设备列表接口拿不到实验室信息，所以单独查一次 */
export function getStudentLabById(id) {
  return request.get(`/api/lab/student/${id}`)
}

/** 实验室下拉选项：GET /api/lab/options（登录即可，非管理员专属）。
 *  返回全量 [{id, name}]，给设备列表页的"按实验室筛选"下拉用——
 *  设备页对学生也开放，学生调 /api/lab/list 会 403，所以选项走这个
 *  轻量接口（id/name 两列，无分页） */
export function getLabOptions() {
  return request.get('/api/lab/options')
}

/** 管理员新增实验室：POST /api/lab。
 *  传 {name, location, capacity, open_time, close_time, description?, img?}
 *  （时间格式 HH:mm，和 el-time-picker 的 value-format 对齐）；
 *  img 是 /uploads/xxx 地址——图片要先用 uploadFile 传上去再填这个字段。
 *  关闭时间不晚于开放时间时返回 400，由拦截器弹提示 */
export function createLab(data) {
  return request.post('/api/lab', data)
}

/** 管理员编辑实验室：PUT /api/lab/{id}。
 *  传哪个字段改哪个（后端部分更新）；description/img 传空串 = 清空（后端转 null）；
 *  实验室不存在返回 404，由拦截器弹提示 */
export function updateLabById(id, data) {
  return request.put(`/api/lab/${id}`, data)
}

/** 管理员删除实验室：DELETE /api/lab/{id}。
 *  实验室不存在返回 404，由拦截器弹提示 */
export function deleteLab(id) {
  return request.delete(`/api/lab/${id}`)
}

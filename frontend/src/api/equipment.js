/**
 * 设备相关的"接口封装"：后端 /api/equipment/* 的接口 = 这里一个函数
 *
 * 和 api/user.js 同一个分层约定：页面 → api（接口封装）→ request（axios）。
 * 权限分工（和后端 api/equipment.py 对应，和 lab 模块正好相反）：
 *   读接口（getEquipmentList）登录即可——学生在实验室卡片点"查看设备"
 *   跳进的实验室设备页（labequ.vue）要看设备（只读，支持 lab_id 筛选）；
 *   写接口（新增/编辑/删除）只有管理员能调，非管理员后端返 403 由拦截器弹提示。
 * 前端配套：管理员在"设备列表管理"页（equ.vue）管理设备，增删改按钮
 * 只对管理员渲染——前端藏按钮只是体验优化，真正的权限在接口层。
 */

import request from '@/utils/request'

/** 设备分页列表：GET /api/equipment/list（所有登录用户可读）。
 *  params：{ page, page_size, keyword }——keyword 模糊匹配名称/规格/说明/实验室名，
 *  可传空串（后端 strip 后当作"不筛选"）。
 *  返回的每项带 lab_* 字段（所属实验室的名称/位置/容量/开放时间，后端
 *  join Lab 查出）——实验室设备页的详情弹窗直接显示即可 */
export function getEquipmentList(params) {
  return request.get('/api/equipment/list', { params })
}

/** 管理员新增设备：POST /api/equipment。
 *  传 {lab_id, name, spec, quantity, description?, img?}；
 *  lab_id 必须指向已存在的实验室（否则 404，由拦截器弹提示）；
 *  img 是 /uploads/xxx 地址——图片要先用 uploadFile 传上去再填这个字段；
 *  status 不用传，新设备默认正常（1） */
export function createEquipment(data) {
  return request.post('/api/equipment', data)
}

/** 管理员编辑设备：PUT /api/equipment/{id}。
 *  传哪个字段改哪个（后端部分更新）；description/img 传空串 = 清空（后端转 null）；
 *  lab_id 可改（设备挪到别的实验室，新实验室不存在返回 404）；
 *  设备不存在返回 404，由拦截器弹提示 */
export function updateEquipmentById(id, data) {
  return request.put(`/api/equipment/${id}`, data)
}

/** 管理员删除设备：DELETE /api/equipment/{id}。
 *  设备不存在返回 404，由拦截器弹提示 */
export function deleteEquipment(id) {
  return request.delete(`/api/equipment/${id}`)
}

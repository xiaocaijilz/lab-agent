/**
 * 预约相关的"接口封装"：后端 /api/booking/* 的接口 = 这里一个函数
 *
 * 和 api/equipment.js 同一个分层约定：页面 → api（接口封装）→ request（axios）。
 * 权限（和后端 api/booking.py 对应）：学生三个接口（创建/我的列表/取消）
 * 都是 get_current_user——预约是学生端的核心功能，登录即可用；取消接口
 * "只能取消自己的"由后端服务层校验（取消别人的预约会 403，由拦截器弹提示）。
 * 管理员三个接口（admin/list、approve、reject）是 require_admin，
 * 学生调了会 403。
 * 前端配套：学生"实验室列表"页（lablist.vue）的卡片上有"预约"按钮，
 * "实验室设备"页（labequ.vue）的设备行有"预约"按钮（两处共用
 * ReserveDialog.vue 弹窗组件），"我的预约"页面查看/取消自己的预约
 * （mybooking.vue，含审核状态）；管理员"审核预约"页（bookingadmin.vue）
 * 列表/通过/拒绝。
 */

import request from '@/utils/request'

/** 预约实验室/设备：POST /api/booking。
 *  传 {lab_id, equipment_id?, book_date, start_time, end_time, remark?}——
 *  equipment_id 为 null/不传 = 预约整间实验室，非 null = 预约这台设备
 *  （lab_id 必须是设备的所属实验室，否则后端 400）；
 *  book_date 是 YYYY-MM-DD（el-date-picker value-format 同款），
 *  start_time/end_time 是 HH:mm（el-time-picker value-format 同款）；
 *  remark 可选。后端校验：实验室/设备存在且开放（设备还要有库存）、
 *  日期不早于今天、结束晚于开始、在实验室开放时间内、同维度时段不冲突
 *  ——不满足返回 400，由拦截器弹提示。
 *  新预约一律"待审核"（status=1），管理员审核通过后才生效 */
export function createBooking(data) {
  return request.post('/api/booking', data)
}

/** 我的预约分页列表：GET /api/booking/my（只查当前登录用户自己的预约）。
 *  每项带 lab_name / lab_location / equipment_name（后端 join Lab /
 *  Equipment 查出，设备预约才非空），前端直接显示即可。
 *  status 是五态审核状态：0=已取消，1=待审核，2=已通过，3=已拒绝，
 *  4=已过期（列表前后端会先把"时段已过仍未审核"的单子置为已过期） */
export function getMyBookings(params) {
  return request.get('/api/booking/my', { params })
}

/** 取消预约：POST /api/booking/{id}/cancel（状态置"已取消"，时段随即释放）。
 *  只能取消自己的（别人的 403）；只有待审核/已通过的可取消，
 *  已取消/已拒绝/已过期再取消返回 400 */
export function cancelBooking(id) {
  return request.post(`/api/booking/${id}/cancel`)
}

/** 管理员预约列表：GET /api/booking/admin/list（require_admin 接口，学生调 403）。
 *  传 {page, page_size, status?, date?}——status 0~4（0已取消/1待审核/2已通过/
 *  3已拒绝/4已过期）；date 为 YYYY-MM-DD（按创建时间筛当天，看板"今日新增
 *  预约"卡片跳转用，格式错误后端 400）。不传/undefined = 不筛（axios 不会把
 *  undefined 拼进 query）。每项比学生版多 user_name（预约人姓名，后端 join User 查出） */
export function getAdminBookings(params) {
  return request.get('/api/booking/admin/list', { params })
}

/** 审核通过：POST /api/booking/{id}/approve（待审核→已通过；非待审核状态 400） */
export function approveBooking(id) {
  return request.post(`/api/booking/${id}/approve`)
}

/** 审核拒绝：POST /api/booking/{id}/reject（待审核→已拒绝；非待审核状态 400） */
export function rejectBooking(id) {
  return request.post(`/api/booking/${id}/reject`)
}

/**
 * ㉕ 设备报修相关的"接口封装"：后端 /api/repair/* 的接口 = 这里一个函数。
 * 分层约定同 api/booking.js：页面 → api（接口封装）→ request（axios）。
 *
 * 权限（和后端 RepairController 对应）：
 *  - 学生三个接口（提交报修/我的列表/我的详情）是 @RequireStudent——
 *    报修人只能是学生，管理员调会 403（管理员发现故障直接走设备管理停用，
 *    不走报修流程）；
 *  - 管理接口（列表/统计/详情/受理/驳回/分配/开始维修/追加进度/确认完成）
 *    是 @RequireAdmin + 写操作全带审计日志（audit_log 留痕），学生调 403。
 * 前端配套：学生"实验室设备"页（labequ.vue）的设备行有"报修"按钮，
 * "我的报修"页（myrepair.vue）查看进度时间线，报修详情页
 * （myrepairdetail.vue）看维修全过程；管理员"设备报修管理"页
 * （repairadmin.vue，阶段三）+ 报修详情页（repairdetail.vue）处理全流程。
 *
 * 状态机（和 equipment_repair.status 注释一致）：
 * 0=待受理，1=已受理，2=维修中，3=已完成，4=已驳回；
 * 5=待确认追加（追加报修单），6=已并入（追加报修单，结束态）。
 * 结束态（3/4/6）不可再流转——如需重新维修，重新提交报修单。
 */

import request from '@/utils/request'

/** 提交报修：POST /api/repair。
 *  传 {equipment_id, fault_type, description, priority?, fault_count?, file_ids?}——
 *  lab_id 不用传（后端从设备所属实验室拷快照）；priority 0=普通 1=紧急，
 *  缺省普通；fault_count 影响台数 1..设备库存（缺省 1）；file_ids 是
 *  "先调上传接口拿到 id 的图片"列表（最多 3 张，只挂本人上传且未挂过单的图片）。
 *  后端校验：设备存在、fault_type ≤32 字、description 5~1000 字。
 *  撞上"别人的"未结束工单时本单自动转为追加报修单（5=待确认追加）挂到原单
 *  下，管理员在原单详情采纳（fault_count 合并）或驳回；撞上自己的工单仍 400 */
export function submitRepair(data) {
  return request.post('/api/repair', data)
}

/** 我的报修分页列表：GET /api/repair/my（只查当前登录用户自己的报修单）。
 *  传 {page, page_size, status?}——status 0~4（不传=全部）。每项带
 *  equipment_name / lab_name（后端 join 查出） */
export function getMyRepairs(params) {
  return request.get('/api/repair/my', { params })
}

/** 我的报修详情：GET /api/repair/my/{id}。
 *  返回 {repair: 主单, logs: 时间线（含操作人姓名）, images: 图片地址列表}。
 *  别人的报修单 404（不暴露存在性） */
export function getMyRepairDetail(id) {
  return request.get(`/api/repair/my/${id}`)
}

/** 管理员报修列表：GET /api/repair/admin/list（require_admin，学生调 403）。
 *  传 {page, page_size, status?, priority?, lab_id?, equipment_id?, keyword?,
 *  date?}——keyword 匹配报修人姓名/账号/设备名；date 为 YYYY-MM-DD
 *  （按创建时间筛当天，格式错误后端 400）。每项比学生版多
 *  reporter_name / reporter_account / assignee_name 等字段 */
export function getAdminRepairs(params) {
  return request.get('/api/repair/admin/list', { params })
}

/** 管理页四态统计：GET /api/repair/admin/summary。
 *  返回 {pending, accepted, in_progress, completed}（待受理/已受理/维修中/已完成） */
export function getRepairSummary() {
  return request.get('/api/repair/admin/summary')
}

/** 管理员报修详情：GET /api/repair/admin/{id}（同学生详情结构，无归属限制） */
export function getAdminRepairDetail(id) {
  return request.get(`/api/repair/admin/${id}`)
}

/** 受理：POST /api/repair/{id}/accept（待受理→已受理）。
 *  传 {accept_remark?, assignee_id?, priority?, disable_equipment?}——
 *  disable_equipment 缺省 true（"设备需停用"默认勾选，fail-closed）；
 *  勾选时设备 status→0 且停用原因=本单。返回 {repair_id, equipment_hint}，
 *  hint 非空 = 设备本就被人工停着，本单未改变设备状态（提示语，不是错误） */
export function acceptRepair(id, data) {
  return request.post(`/api/repair/${id}/accept`, data)
}

/** 驳回：POST /api/repair/{id}/reject（待受理→已驳回；待确认追加→已驳回）。
 *  传 {reject_reason}（必填，≤255 字），不碰设备、不删记录；
 *  驳回主单时级联驳回其名下待确认追加单 */
export function rejectRepair(id, data) {
  return request.post(`/api/repair/${id}/reject`, data)
}

/** ㉗·续 采纳追加报修：POST /api/repair/{id}/appends/{appendId}/accept。
 *  原单须已受理/维修中，追加单 5→6、fault_count 合并进原单（超库存 400）。
 *  无请求体；追加单本人会收到"追加报修已并入"通知 */
export function acceptAppendRepair(id, appendId) {
  return request.post(`/api/repair/${id}/appends/${appendId}/accept`)
}

/** 分配维修负责人：POST /api/repair/{id}/assign（仅已受理/维修中可分配）。
 *  传 {assignee_id}，不流转状态 */
export function assignRepair(id, data) {
  return request.post(`/api/repair/${id}/assign`, data)
}

/** 开始维修：POST /api/repair/{id}/start（已受理→维修中）。
 *  传 {content?}（进度说明可空） */
export function startRepair(id, data) {
  return request.post(`/api/repair/${id}/start`, data)
}

/** 追加维修进度：POST /api/repair/{id}/progress（仅已受理/维修中可追加）。
 *  传 {content}（必填，≤1000 字），不流转状态，append-only 时间线 */
export function addRepairProgress(id, data) {
  return request.post(`/api/repair/${id}/progress`, data)
}

/** 确认维修完成：POST /api/repair/{id}/complete（维修中→已完成）。
 *  传 {repair_result, restore_equipment?}——repair_result 必填 ≤2000 字；
 *  restore_equipment 缺省 true（"恢复可预约"默认勾选），只有"因本单停用"
 *  的设备才被恢复（人工停用绝不误恢复）。返回 {repair_id, equipment_hint}，
 *  hint 非空 = 设备仍停用且原因非本单，需到设备管理确认 */
export function completeRepair(id, data) {
  return request.post(`/api/repair/${id}/complete`, data)
}

/** ㉗ 调整影响台数：POST /api/repair/{id}/fault-count（仅已受理/维修中可调）。
 *  传 {fault_count}（1..设备库存）——先后发现新故障时管理员追加台数，
 *  预约侧有效库存立即按新值扣减；不流转状态，记 ADJUST_FAULT 日志 */
export function adjustRepairFaultCount(id, data) {
  return request.post(`/api/repair/${id}/fault-count`, data)
}

/**
 * 操作审计日志的"接口封装"：后端 /api/audit-log/* 的接口 = 这里一个函数
 *
 * 对应的后端结构（全栈补强 ③）：
 *   AuditLogController（GET /list，@RequireAdmin 管理员专属，只读）
 *   ← AuditLogService（MyBatis-Plus 分页查询）
 *   ← audit_log 表（数据只由 AuditLogAspect 切面异步写入，本模块无任何写接口）
 *
 * 使用方：views/auditlog.vue（管理端"操作日志"查询页）。
 */

import request from '@/utils/request'

/**
 * 分页查询操作日志：POST 无、PUT 无、DELETE 无——只读。
 * params（snake_case，后端 Query 参数）：{ page, page_size, keyword?, success? }
 * 返回 { data: { total, items } }，items 元素字段也是 snake_case
 * （user_name / error_msg / create_time），表格直接用 prop 读。
 */
export function getAuditLogList(params) {
  return request.get('/api/audit-log/list', { params })
}

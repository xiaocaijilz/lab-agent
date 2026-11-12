/**
 * ⑮ 首页看板统计接口封装：后端 /api/stats/*（管理员专属）
 *
 * 分层约定同 api/booking.js：页面 → api（接口封装）→ request（axios）。
 * 两个接口都是 require_admin（对应后端 @RequireAdmin），学生调用 403；
 * 学生首页的轻量概览不用任何统计接口——复用 /api/booking/my 现有数据。
 */
import request from '@/utils/request'

/** 看板总览：GET /api/stats/overview。
 *  params.days = 趋势窗口（7 或 30，默认 7；看板"近 7 天/近 30 天"切换用）。
 *  返回 data：labs/equipment/users/today_bookings/pending_bookings 五个 KPI，
 *  trend = 近 N 天 [{date, count}]（后端已补零，无数据的日期也在），
 *  status_dist = [{status, count}]（0已取消/1待审核/2已通过/3已拒绝/4已过期），
 *  lab_top = 近 30 天热度 [{lab_name, count}] 最多 5 条 */
export function getStatsOverview(params = {}) {
  return request.get('/api/stats/overview', { params })
}

/** AI 面板：GET /api/stats/ai。
 *  返回 data：days=7，sessions/prompt_tokens/completion_tokens/cost_yuan/
 *  avg_rounds/rag_hits/tool_success/tool_fail/avg_response_ms。
 *  只统计真实登录用户会话（ai_usage 表 user_id 非空，评测直连流量天然排除）；
 *  cost_yuan 按 DeepSeek 非高峰价估算；成功率由前端按
 *  tool_success/(tool_success+tool_fail) 计算（0/0 展示 —） */
export function getAiStats() {
  return request.get('/api/stats/ai')
}

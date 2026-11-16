-- 一次性结构变更：AI 会话表补 trace_id（AI trace 下钻功能，2026-11-15）
-- 作用：ai_usage.trace_id —— 本次会话的五层链路 trace_id（Java TraceIdFilter
--   生成的 12 位 hex，前端→Java→Python→LLM→工具同 id）。下钻功能按会话 id 查
--   出 trace_id 后去两个服务日志 grep 该 id 还原链路。
--   NULL = 本列上线前的存量会话（详情页降级提示，只展示 DB 指标不下钻日志）。
-- 不建索引：没有按 trace_id 查库的查询路径（列表按 id 倒序、详情按主键）。
--
-- 注意：
--   1. tool_success / tool_fail / response_ms 三列已在线手工执行过
--      （⑳.5，2026-11-14），本文件不重复包含，避免重跑报"列已存在"；
--      backend/sql/ai_usage.sql 已同步为含全部列的建表语句。
--   2. MySQL 8 不支持 ADD COLUMN IF NOT EXISTS——本文件不可盲目重跑
--      （重复执行报"列已存在"）。
-- 执行：mysql -uroot -p<密码> lab_booking < backend/sql/alter_ai_usage_trace_2026_11.sql
-- 回滚：ALTER TABLE ai_usage DROP COLUMN trace_id;
ALTER TABLE ai_usage ADD COLUMN trace_id VARCHAR(12) NULL
    COMMENT '会话五层链路 trace_id（Java TraceIdFilter 生成 12 位 hex；NULL=改造前存量会话）';

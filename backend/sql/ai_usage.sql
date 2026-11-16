-- AI 会话用量表建表语句（⑮ 首页看板 AI 面板数据源，2026-11-07）
-- 与 ⑨ 的日志账本互补：日志是明细（usage_stats.py 离线算日/月成本），
-- 本表是 DB 聚合——Python AI 服务每次会话结束（正常或中断）写一行汇总，
-- Java /api/stats/ai 聚合近 7 天给首页 AI 面板。
-- finished：1=正常结束，0=客户端中断（中断也有部分 token 成本，⑨ 同口径）。
-- user_id 可空：评测脚本直连 8001（不经过 Java 登录代理）的流量写 NULL，
-- AI 面板按 user_id IS NOT NULL 过滤，天然排除评测噪声。
-- 执行：mysql -uroot -p<密码> lab_booking < backend/sql/ai_usage.sql（幂等）
CREATE TABLE IF NOT EXISTS ai_usage (
    id                BIGINT   NOT NULL AUTO_INCREMENT COMMENT '主键ID',
    user_id           INT      NULL COMMENT '对话用户 ID（外键 → user.id）；NULL=评测/直连流量',
    prompt_tokens     INT      NOT NULL DEFAULT 0 COMMENT '本次会话 prompt token 合计（含工具轮）',
    completion_tokens INT      NOT NULL DEFAULT 0 COMMENT '本次会话 completion token 合计（含工具轮）',
    tool_rounds       INT      NOT NULL DEFAULT 0 COMMENT '工具循环轮数（=0 纯 RAG 对话）',
    rag_hits          INT      NOT NULL DEFAULT 0 COMMENT 'RAG 检索命中条数',
    finished          TINYINT  NOT NULL DEFAULT 1 COMMENT '1=正常结束，0=客户端中断（部分汇总）',
    tool_success      INT      NOT NULL DEFAULT 0 COMMENT '工具调用成功次数（⑳.5）',
    tool_fail         INT      NOT NULL DEFAULT 0 COMMENT '工具调用失败次数（⑳.5）',
    response_ms       INT      NOT NULL DEFAULT 0 COMMENT '会话从请求到流结束耗时 ms（⑳.5，含工具与 RAG）',
    trace_id          VARCHAR(12) NULL COMMENT '会话五层链路 trace_id（Java TraceIdFilter 12 位 hex；NULL=改造前存量会话）',
    create_time       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '会话结束时间',
    PRIMARY KEY (id),
    KEY idx_create_time (create_time),
    CONSTRAINT ai_usage_ibfk_1 FOREIGN KEY (user_id) REFERENCES user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='AI 会话用量（⑮ 首页 AI 面板数据源）';

-- 操作审计日志表（全栈补强 ③，2026-11-05）
-- append-only 设计：无 update_time 字段，后端无 UPDATE/DELETE 接口；
-- user_id 故意不加外键——用户可以被删除，审计日志必须留存（快照语义）。
-- create_time 无数据库级默认值（与现有表一致）：由切面在请求线程填操作时间，
-- 不是异步写入时间。索引 (create_time, id) 支撑 ORDER BY create_time DESC, id DESC 稳定分页。
-- 执行：mysql -uroot -p123456 lab_booking < backend/sql/audit_log.sql（IF NOT EXISTS 幂等）
CREATE TABLE IF NOT EXISTS audit_log (
    id          BIGINT        NOT NULL AUTO_INCREMENT COMMENT '主键',
    user_id     BIGINT        NULL                     COMMENT '操作人ID（无外键：快照语义，用户删除日志留存）',
    user_name   VARCHAR(50)   NOT NULL DEFAULT ''      COMMENT '操作人姓名快照',
    module      VARCHAR(50)   NOT NULL                 COMMENT '模块中文标签（直接落库，前端免映射）',
    action      VARCHAR(50)   NOT NULL                 COMMENT '动作中文标签',
    detail      VARCHAR(2000) NOT NULL DEFAULT ''      COMMENT '参数JSON，密码已脱敏，Java侧截断2000',
    success     TINYINT       NOT NULL DEFAULT 1       COMMENT '1=成功 0=失败',
    error_msg   VARCHAR(500)  NULL                     COMMENT '失败原因，截断500',
    ip          VARCHAR(45)   NOT NULL DEFAULT ''      COMMENT '来源IP（45兼容IPv6）',
    create_time DATETIME      NOT NULL                 COMMENT '操作时间（切面请求线程填值）',
    PRIMARY KEY (id),
    KEY idx_create_time_id (create_time, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='操作审计日志';

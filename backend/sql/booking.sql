-- 预约表建表语句（⑫ 索引/慢查询补录，2026-11-07）
-- 此前本表只在活库手工建过，DDL 从未入库；本文件 = 活库 SHOW CREATE TABLE
-- 快照 + 新增组合索引 idx_status_book_date。status 注释按实体五态修正
-- （活库旧注释"0=已取消，1=已预约"是两态时代的遗留，与 booking.py/实体不一致）。
--
-- 索引设计（EXPLAIN 实测见 docs/计划-全栈补强.md ⑫ 节）：
--   idx_status_book_date (status, book_date)：一个组合索引同时服务
--   冲突矩阵四条 selectCount（status IN(1,2) AND book_date=某天，两次点区间）
--   和 expireStale（status=1 等值 + book_date 区间）。lab_id/equipment_id/
--   user_id/时段重叠条件在"当天有效预约"上过滤——单日活跃行在校园体量下是
--   百级，再往下加列（选择性优化）收益为负、每次插入多维护一棵索引树。
--   数据量跨多年后再考虑 (status, book_date, lab_id) /
--   (status, book_date, equipment_id) 的升格路径。
--   其余三个单列索引是外键约束自动需要的（user_id/lab_id/equipment_id）。
-- 执行：mysql -uroot -p<密码> lab_booking < backend/sql/booking.sql（IF NOT EXISTS 幂等；
-- 存量库加索引用：ALTER TABLE booking ADD INDEX idx_status_book_date (status, book_date);）
CREATE TABLE IF NOT EXISTS booking (
    id           INT          NOT NULL AUTO_INCREMENT COMMENT '主键ID',
    create_time  DATETIME     NOT NULL                COMMENT '创建时间',
    update_time  DATETIME     NOT NULL                COMMENT '更新时间',
    user_id      INT          NOT NULL                COMMENT '预约人 ID（外键 → user.id）',
    lab_id       INT          NOT NULL                COMMENT '预约的实验室 ID（外键 → lab.id）',
    equipment_id INT          NULL                    COMMENT '预约的设备 ID（外键 → equipment.id）；NULL=预约整间实验室，非 NULL=预约这台设备',
    book_date    DATE         NOT NULL                COMMENT '预约日期（只存日期，时段看 start_time / end_time）',
    start_time   VARCHAR(5)   NOT NULL                COMMENT '开始时间 HH:mm（如 09:00）',
    end_time     VARCHAR(5)   NOT NULL                COMMENT '结束时间 HH:mm（如 10:00）',
    remark       VARCHAR(255) NULL                    COMMENT '备注（实验内容等，可选）',
    status       INT          NOT NULL                COMMENT '状态：0=已取消，1=待审核，2=已通过，3=已拒绝，4=已过期',
    PRIMARY KEY (id),
    KEY user_id (user_id),
    KEY booking_ibfk_lab (lab_id),
    KEY equipment_id (equipment_id),
    KEY idx_status_book_date (status, book_date),
    CONSTRAINT booking_ibfk_1 FOREIGN KEY (user_id) REFERENCES user (id),
    CONSTRAINT booking_ibfk_2 FOREIGN KEY (equipment_id) REFERENCES equipment (id),
    CONSTRAINT booking_ibfk_lab FOREIGN KEY (lab_id) REFERENCES lab (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='预约';

-- 设备报修与维修表建表语句（㉕ 设备报修模块，2026-11-11）
-- 两张新表：equipment_repair（报修主表，五态状态机）+ repair_log（维修过程/
-- 状态流转日志，学生端时间线与管理端追责的事实源）。
--
-- 索引设计（⑫ 原则：最小集，只建查询真实用到的）：
--   uk_open_equip：本模块最核心的业务不变量——"同一设备同时最多一张未结束
--   报修单"。用生成列 + 唯一索引实现：只有未结束状态（0待受理/1已受理/
--   2维修中）的行才携带 equipment_id，结束的行（3已完成/4已驳回）是 NULL；
--   MySQL 唯一索引允许多个 NULL，所以"未结束时占位互斥、结束后自动让位"。
--   数据库级硬保证，服务层的前置检查只负责友好文案，并发兜底靠它。
--   idx_repair_status_time：管理员按状态筛选 + 时间倒序（最热路径）。
--   idx_repair_reporter_time：学生"我的报修"列表。
--   idx_repair_equipment_time：设备维修历史（设备详情页/管理员筛选）。
--   未建 (lab_id, status)：按实验室筛选是低频管理操作，数据量校园体量百级，
--   不值得多维护一棵索引树（⑫ 同款取舍）。
-- 报修人筛选按 account/name：user 表没有学号字段（需求文档的"按学号筛选"
-- 退化为账号/姓名关键词）。
--
-- 执行：mysql -uroot -p<密码> lab_booking < backend/sql/repair.sql
-- （IF NOT EXISTS 幂等；本文件只建新表，存量表加列见 alter_repair_2026_11.sql）
CREATE TABLE IF NOT EXISTS equipment_repair (
    id            INT          NOT NULL AUTO_INCREMENT COMMENT '主键ID（对外就是报修单编号，如"报修单 #12"）',
    equipment_id  INT          NOT NULL                COMMENT '报修设备 ID（外键 → equipment.id）',
    lab_id        INT          NOT NULL                COMMENT '报修时设备所属实验室 ID（外键 → lab.id，快照不随设备换实验室变化）',
    reporter_id   INT          NOT NULL                COMMENT '报修学生 ID（外键 → user.id）',
    fault_type    VARCHAR(32)  NOT NULL                COMMENT '故障类型：无法启动/功能异常/硬件损坏/网络连接异常/配件缺失/其他',
    description   TEXT         NOT NULL                COMMENT '故障描述（学生填写，现象/发生时间/已观察情况）',
    priority      TINYINT      NOT NULL DEFAULT 0      COMMENT '优先级：0=普通，1=紧急（学生可填，管理员受理时可改）',
    fault_count   INT          NOT NULL DEFAULT 1      COMMENT '㉗ 影响台数：同一型号 quantity>1 台时部分停用（受理时管理员填，1..设备库存；提交时默认 1=一台报修一台故障）。预约侧有效库存 = equipment.quantity - fault_count',
    status        INT          NOT NULL                COMMENT '状态：0=待受理，1=已受理，2=维修中，3=已完成，4=已驳回，5=待确认追加，6=已并入（5/6 为追加报修单专属，见 parent_id）',
    parent_id     INT          NULL                    COMMENT '㉗·续 追加报修单挂靠的原报修单ID（status=5 待确认追加/6 已并入时非空；主单恒 NULL，自引用外键）',
    assignee_id   INT          NULL                    COMMENT '维修负责人 ID（外键 → user.id，可空=未分配；不建独立维修人员角色）',
    accept_remark VARCHAR(255) NULL                    COMMENT '受理说明（管理员受理时填写，可空）',
    reject_reason VARCHAR(255) NULL                    COMMENT '驳回原因（驳回时必填）',
    repair_result TEXT         NULL                    COMMENT '最终维修结果（确认完成时必填）',
    accepted_at   DATETIME     NULL                    COMMENT '受理时间',
    completed_at  DATETIME     NULL                    COMMENT '完成时间',
    create_time   DATETIME     NOT NULL                COMMENT '创建时间（=提交时间，报修单创建即提交，不另设 submitted_at）',
    update_time   DATETIME     NOT NULL                COMMENT '更新时间',
    open_equip_key BIGINT GENERATED ALWAYS AS
        (CASE WHEN status IN (0,1,2) THEN equipment_id ELSE NULL END) STORED
        COMMENT '未结束工单占位（生成列）：未结束状态=设备ID，结束状态=NULL',
    PRIMARY KEY (id),
    UNIQUE KEY uk_open_equip (open_equip_key),
    KEY idx_repair_status_time (status, create_time),
    KEY idx_repair_reporter_time (reporter_id, create_time),
    KEY idx_repair_equipment_time (equipment_id, create_time),
    CONSTRAINT equipment_repair_ibfk_1 FOREIGN KEY (equipment_id) REFERENCES equipment (id),
    CONSTRAINT equipment_repair_ibfk_2 FOREIGN KEY (lab_id) REFERENCES lab (id),
    CONSTRAINT equipment_repair_ibfk_3 FOREIGN KEY (reporter_id) REFERENCES `user` (id),
    CONSTRAINT equipment_repair_ibfk_4 FOREIGN KEY (assignee_id) REFERENCES `user` (id),
    CONSTRAINT equipment_repair_ibfk_5 FOREIGN KEY (parent_id) REFERENCES equipment_repair (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='设备报修单';

CREATE TABLE IF NOT EXISTS repair_log (
    id          INT          NOT NULL AUTO_INCREMENT COMMENT '主键ID',
    repair_id   INT          NOT NULL                COMMENT '报修单 ID（外键 → equipment_repair.id）',
    operator_id INT          NOT NULL                COMMENT '操作人 ID（外键 → user.id，学生提交/管理员各动作）',
    action_type VARCHAR(16)  NOT NULL                COMMENT '操作类型：SUBMIT/ACCEPT/REJECT/ASSIGN/START/PROGRESS/COMPLETE',
    old_status  INT          NULL                    COMMENT '原状态（SUBMIT 为 NULL）',
    new_status  INT          NULL                    COMMENT '新状态（ASSIGN/PROGRESS 不流转状态，为 NULL）',
    content     TEXT         NULL                    COMMENT '处理说明/维修进度/驳回原因（按动作类型有不同语义）',
    create_time DATETIME     NOT NULL                COMMENT '操作时间',
    PRIMARY KEY (id),
    KEY idx_repair_log_repair (repair_id),
    CONSTRAINT repair_log_ibfk_1 FOREIGN KEY (repair_id) REFERENCES equipment_repair (id),
    CONSTRAINT repair_log_ibfk_2 FOREIGN KEY (operator_id) REFERENCES `user` (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='报修维修日志';

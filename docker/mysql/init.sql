-- ============================================================
-- 智能实验室预约系统 · MySQL 容器一次性初始化脚本（自动生成）
-- 生成时间：由 docker/assemble_mysql_init.py 产出；演示账号密码 Vtest123456
-- 内容 = 活库 SHOW CREATE TABLE（user/lab/equipment/notification/file）
-- + backend/sql/ 下建表与种子文件按依赖顺序拼接。改表结构/种子后
-- 重跑 assemble 脚本再生成，不要手改本文件。
-- docker-entrypoint-initdb.d 只在数据目录为空时执行。
-- ============================================================

-- 关键：入口脚本用 mysql 客户端导入，客户端默认字符集可能是 latin1——
-- 本文件全是中文，不先 SET NAMES 会整库乱码（2026-11-18 实测：
-- 实验室名/设备名/学生名全部 mojibake，重灌数据才修好）
SET NAMES utf8mb4;

-- ---------- 1. 基础表（活库 DDL 快照） ----------
CREATE TABLE `user` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `create_time` datetime NOT NULL COMMENT '创建时间',
  `update_time` datetime NOT NULL COMMENT '更新时间',
  `account` varchar(50) COLLATE utf8mb4_general_ci NOT NULL COMMENT '账号（登录用）',
  `password` varchar(255) COLLATE utf8mb4_general_ci NOT NULL COMMENT '密码。注意：真实项目绝不能存明文，要存哈希（bcrypt 等）；长度给 255 是因为哈希串比原始密码长得多',
  `name` varchar(50) COLLATE utf8mb4_general_ci NOT NULL COMMENT '名称（姓名或昵称）',
  `role` varchar(20) COLLATE utf8mb4_general_ci NOT NULL COMMENT '角色：student=学生，admin=管理员',
  `email` varchar(100) COLLATE utf8mb4_general_ci DEFAULT NULL COMMENT '邮箱',
  `phone` varchar(20) COLLATE utf8mb4_general_ci DEFAULT NULL COMMENT '手机号',
  `avatar` varchar(255) COLLATE utf8mb4_general_ci DEFAULT NULL COMMENT '头像：存图片的 URL 或文件路径，前端拿到后直接展示',
  `status` int NOT NULL COMMENT '状态：0=禁用（不能登录/预约），1=正常',
  PRIMARY KEY (`id`),
  UNIQUE KEY `account` (`account`),
  UNIQUE KEY `email` (`email`),
  UNIQUE KEY `phone` (`phone`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
CREATE TABLE `lab` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `create_time` datetime NOT NULL COMMENT '创建时间',
  `update_time` datetime NOT NULL COMMENT '更新时间',
  `name` varchar(100) COLLATE utf8mb4_general_ci NOT NULL COMMENT '实验室名称',
  `description` text COLLATE utf8mb4_general_ci COMMENT '实验室简介。用 Text 而不是 String：简介可能上百字，VARCHAR 上限小且要提前定长度',
  `img` varchar(255) COLLATE utf8mb4_general_ci DEFAULT NULL COMMENT '图片：/uploads/xxx 相对路径，约定同 user.avatar（走 vite 代理直接加载）',
  `location` varchar(100) COLLATE utf8mb4_general_ci NOT NULL COMMENT '位置（楼栋/房间号等）',
  `capacity` int NOT NULL COMMENT '容纳人数',
  `open_time` varchar(5) COLLATE utf8mb4_general_ci NOT NULL COMMENT '开放时间，格式 HH:mm（如 08:00）',
  `close_time` varchar(5) COLLATE utf8mb4_general_ci NOT NULL COMMENT '关闭时间，格式 HH:mm（如 18:00）',
  `status` int NOT NULL COMMENT '状态：0=停用（不可预约），1=开放',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
CREATE TABLE `equipment` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `create_time` datetime NOT NULL COMMENT '创建时间',
  `update_time` datetime NOT NULL COMMENT '更新时间',
  `lab_id` int NOT NULL COMMENT '所属实验室 ID（外键 → lab.id）',
  `name` varchar(100) COLLATE utf8mb4_general_ci NOT NULL COMMENT '设备名称',
  `spec` varchar(100) COLLATE utf8mb4_general_ci NOT NULL COMMENT '规格型号（如 3D 打印机的打印尺寸、显微镜的放大倍数）',
  `quantity` int NOT NULL COMMENT '数量：0=无库存（设备登记了但暂无可借的台数），上限由 schema 的 le=10000 约束',
  `description` text COLLATE utf8mb4_general_ci COMMENT '设备说明（用途、注意事项等）。用 Text 的理由同 lab.description',
  `img` varchar(255) COLLATE utf8mb4_general_ci DEFAULT NULL COMMENT '图片：/uploads/xxx 相对路径，约定同 user.avatar（走 vite 代理直接加载）',
  `status` int NOT NULL COMMENT '状态：0=停用（不可借），1=正常',
  `disable_reason` bigint DEFAULT NULL COMMENT '停用原因：报修单ID=因报修停用；NULL=人工停用（设备管理页手动停用）',
  PRIMARY KEY (`id`),
  KEY `lab_id` (`lab_id`),
  CONSTRAINT `equipment_ibfk_1` FOREIGN KEY (`lab_id`) REFERENCES `lab` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- ---------- booking.sql ----------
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

-- ---------- repair.sql ----------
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

-- ---------- audit_log.sql ----------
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

-- ---------- ai_usage.sql ----------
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

-- ---------- notification / file（活库 DDL 快照，尚无分表 SQL 入库） ----------
CREATE TABLE `notification` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `user_id` int NOT NULL COMMENT '接收人（学生）ID，外键 → user.id',
  `type` varchar(32) COLLATE utf8mb4_general_ci NOT NULL DEFAULT 'booking_review' COMMENT '消息类型',
  `booking_id` int DEFAULT NULL COMMENT '关联预约 ID（type=booking_review 时使用，外键 → booking.id；报修通知该列为 NULL）',
  `title` varchar(128) COLLATE utf8mb4_general_ci NOT NULL COMMENT '标题（预约审核通过/未通过）',
  `message` varchar(512) COLLATE utf8mb4_general_ci NOT NULL COMMENT '正文（与 WS 推送 message 一致）',
  `read_flag` tinyint NOT NULL DEFAULT '0' COMMENT '0=未读 1=已读',
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '审核落库时间',
  `repair_id` bigint DEFAULT NULL COMMENT '关联报修单ID（type=repair_update 时使用，外键 → equipment_repair.id）',
  PRIMARY KEY (`id`),
  KEY `idx_user_read` (`user_id`,`read_flag`),
  KEY `fk_notification_booking` (`booking_id`),
  CONSTRAINT `fk_notification_booking` FOREIGN KEY (`booking_id`) REFERENCES `booking` (`id`),
  CONSTRAINT `fk_notification_user` FOREIGN KEY (`user_id`) REFERENCES `user` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='审核通知（㉓ 离线补偿：审核结果持久化，学生登录拉未读）';
CREATE TABLE `file` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `create_time` datetime NOT NULL COMMENT '创建时间',
  `update_time` datetime NOT NULL COMMENT '更新时间',
  `filename` varchar(255) COLLATE utf8mb4_general_ci NOT NULL COMMENT '原始文件名（用户上传时叫的名字，可以含中文；只存库里，不用于磁盘路径）',
  `stored_name` varchar(255) COLLATE utf8mb4_general_ci NOT NULL COMMENT '磁盘上的存储名：uuid4().hex + 小写扩展名，唯一且不含路径分隔符',
  `size` int NOT NULL COMMENT '文件大小（字节）。INT 最大约 2GB，50MB 的上传上限绰绰有余',
  `content_type` varchar(100) COLLATE utf8mb4_general_ci DEFAULT NULL COMMENT 'MIME 类型（来自上传请求头，是客户端自己填的，仅供参考、不做安全判断）',
  `url` varchar(255) COLLATE utf8mb4_general_ci NOT NULL COMMENT '访问地址：/uploads/<stored_name> 这种相对路径。前端 <img src> 直接用它；以后存进 user.avatar 的也是这个值',
  `uploader_id` int NOT NULL COMMENT '上传者用户 ID（外键 → user.id）',
  `repair_id` bigint DEFAULT NULL COMMENT '关联报修单ID（报修图片归属；其他上传恒为 NULL）',
  PRIMARY KEY (`id`),
  UNIQUE KEY `stored_name` (`stored_name`),
  KEY `uploader_id` (`uploader_id`),
  CONSTRAINT `file_ibfk_1` FOREIGN KEY (`uploader_id`) REFERENCES `user` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- 种子硬约束：实验室 id 必须落 8~17（img 文件名 + 设备种子 lab_id 绑定）
ALTER TABLE lab AUTO_INCREMENT = 8;

-- ---------- labs_seed.sql ----------
-- 实验室种子数据：10 间实验室
-- 说明：
--   img 与当前库一致，指向 uploads/lab/lab_<id>.jpg（图片名跟着实验室的 id 走：
--   当前库中这 10 间实验室的 id 是 8~17，所以是 lab_8.jpg ~ lab_17.jpg）。
--   若在全新数据库里导入（id 会从 1 开始自增），需要把 img 的文件名同步改成
--   lab_1.jpg ~ lab_10.jpg 或先跑一次把库里 id 对齐，否则前端会 404。
--   status 全部为 1（开放，可预约）
--   create_time / update_time 用 NOW()：表结构里这两个字段没有数据库级默认值，
--   直接 INSERT 时必须显式给出，否则会是 NULL
-- 重新执行会再插 10 条（id 自增），如需清空重来先执行 DELETE FROM lab;

INSERT INTO lab (name, description, img, location, capacity, open_time, close_time, status, create_time, update_time) VALUES
('计算机组成原理实验室', '配备 40 套计算机组成原理实验箱与示波器，支持寄存器、ALU、存储器等部件级实验，是《计算机组成原理》课程的主要教学场所。', '/uploads/lab/lab_8.jpg', '实验楼A 201', 40, '08:00', '21:00', 1, NOW(), NOW()),
('计算机网络实验室', '配备三层交换机、路由器和协议分析仪，可完成组网、路由配置与抓包分析实验，支持网络工程方向课程设计与竞赛训练。', '/uploads/lab/lab_9.jpg', '实验楼A 205', 45, '08:00', '21:30', 1, NOW(), NOW()),
('嵌入式系统实验室', '配有 ARM 开发板、STM32 实验平台和仿真器，支持嵌入式系统设计与驱动开发实验，适合物联网与嵌入式方向实训。', '/uploads/lab/lab_10.jpg', '实验楼B 301', 30, '08:30', '20:30', 1, NOW(), NOW()),
('人工智能实验室', '配备多台高性能 GPU 工作站与深度学习框架环境，支持机器学习、图像识别与自然语言处理等课程的实验和科研项目。', '/uploads/lab/lab_11.jpg', '实验楼B 402', 35, '08:00', '22:00', 1, NOW(), NOW()),
('软件工程实验室', '每人一台开发工作站，装有主流 IDE 与版本管理工具，支持软件工程课程设计、团队项目开发与编程类竞赛集训。', '/uploads/lab/lab_12.jpg', '信息楼 501', 50, '08:00', '21:00', 1, NOW(), NOW()),
('物联网综合实验室', '集成各类传感器、无线通信模块与云平台接入设备，可完成从感知层到应用层的物联网综合实训。', '/uploads/lab/lab_13.jpg', '信息楼 305', 36, '08:30', '20:00', 1, NOW(), NOW()),
('大数据与云计算实验室', '配置 Hadoop/Spark 集群与云计算虚拟化平台，支持大数据处理、分布式计算与云部署实验。', '/uploads/lab/lab_14.jpg', '信息楼 601', 40, '08:00', '22:00', 1, NOW(), NOW()),
('数字电路实验室', '配有数字电路实验箱、逻辑分析仪与可编程逻辑器件开发板，支持组合逻辑、时序逻辑与 FPGA 入门实验。', '/uploads/lab/lab_15.jpg', '实验楼C 102', 48, '08:00', '18:00', 1, NOW(), NOW()),
('网络安全实验室', '建有隔离实验网段，配备漏洞靶机、防火墙与渗透测试工具，支持网络安全攻防演练与 CTF 竞赛训练。', '/uploads/lab/lab_16.jpg', '实验楼C 210', 30, '08:30', '21:00', 1, NOW(), NOW()),
('机器人与智能控制实验室', '配备移动机器人平台、机械臂与运动控制设备，支持机器人控制、路径规划与机器视觉相关实训与竞赛备赛。', '/uploads/lab/lab_17.jpg', '工程实训楼 108', 24, '09:00', '19:00', 1, NOW(), NOW());

-- ---------- equipment_seed.sql ----------
-- 设备种子数据：40 台设备，按设备类型与实验室方向的对应关系精确挂靠
--   （示波器 → 计算机组成原理、机械臂 → 机器人、防火墙 → 网络安全……）
-- 说明：img 全部指向 uploads/equ/ 下与设备匹配的分类图片；status 全 1（正常）；
--       数量按真实度分层（2026-10-22 重调）：工位类设备 ≈ 实验室容量（一工位一台），
--       贵重/专用设备 1~8 台（共享使用）；全部满足 数量 ≤ 所属实验室容量。
--       重新执行会再插 40 条（id 自增），清空重来先执行 DELETE FROM equipment;

INSERT INTO equipment (lab_id, name, spec, quantity, description, img, status, create_time, update_time) VALUES
(8, '数字示波器', '鼎阳 SDS1104X-E（100MHz 四通道）', 40, '使用前先校准探头，测量高压信号需注意安全', '/uploads/equ/oscilloscope.jpg', 1, NOW(), NOW()),
(8, '示波记录仪', '横河 DL350（便携式）', 3, '支持长时间波形记录，存储卡用后清空', '/uploads/equ/oscilloscope.jpg', 1, NOW(), NOW()),
(9, '三层交换机', '华为 S5735S-L48T4X-A（48 口千兆）', 6, '用于组网实验，配置改动实验后需恢复初始配置', '/uploads/equ/switch.jpg', 1, NOW(), NOW()),
(9, '企业路由器', '华为 AR6120（多业务网关）', 8, '支持静态路由与动态路由实验，使用后恢复出厂设置', '/uploads/equ/router.jpg', 1, NOW(), NOW()),
(9, '千兆交换机', 'TP-LINK TL-SG1048（48 口）', 20, '普通接入层设备，跳线需按座位编号插接', '/uploads/equ/switch.jpg', 1, NOW(), NOW()),
(9, '网络测试仪', '福禄克 DSX-6000', 3, '线缆认证测试用，测试完导出报告并归还', '/uploads/equ/cabletester.jpg', 1, NOW(), NOW()),
(10, 'STM32 实验平台', '正点原子战舰 V4（STM32F407）', 30, '集成常用外设模块，支持裸机与 RTOS 实验', '/uploads/equ/stm32.jpg', 1, NOW(), NOW()),
(10, '嵌入式开发板', '树莓派 5（8GB 版）', 30, '支持 Linux 嵌入式开发，SD 卡镜像请勿随意格式化', '/uploads/equ/rpi.jpg', 1, NOW(), NOW()),
(10, '嵌入式仿真器', 'J-Link V11', 30, '支持 Cortex-M 全系列调试下载，用完归还至指定位置', '/uploads/equ/jlink.jpg', 1, NOW(), NOW()),
(10, '恒温焊台', '快克 203H（90W 高频）', 12, '用于电子元器件焊接与维修；使用后调至最低温度并关闭电源，海绵保持湿润', '/uploads/equ/soldering.jpg', 1, NOW(), NOW()),
(10, '防静电工作台', '定制（1800×800mm 带接地）', 15, '用于电子装配、焊接与调试操作；焊接与装配操作区，腕带需与接地柱可靠连接', '/uploads/equ/esdbench.jpg', 1, NOW(), NOW()),
(11, '高性能图形工作站', '戴尔 Precision T5820（Xeon W-2245/64GB/RTX A4000）', 20, '用于图形渲染与仿真计算，请勿安装与教学无关的软件', '/uploads/equ/workstation.jpg', 1, NOW(), NOW()),
(11, '深度学习服务器', '浪潮 NF5280M5（2×Xeon 6248R/8×RTX 3090）', 4, '训练任务需提前预约使用时段，禁止运行挖矿程序', '/uploads/equ/server.jpg', 1, NOW(), NOW()),
(12, '开发工作站', '联想 ThinkStation P620（Ryzen 5945WX/64GB）', 40, '用于软件开发、编译调试与课程设计；每人固定机位，下机时注销账号', '/uploads/equ/workstation.jpg', 1, NOW(), NOW()),
(12, '教学投影仪', '爱普生 CB-2065（5500 流明）', 3, '用于课堂教学演示与汇报展示；教师机专属，遥控器在讲台抽屉', '/uploads/equ/projector.jpg', 1, NOW(), NOW()),
(13, '物联网网关', '研华 ECU-1051（4G+以太网）', 18, '用于物联网数据汇聚实验，需配置对应平台账号', '/uploads/equ/iot.jpg', 1, NOW(), NOW()),
(13, '温湿度传感器模块', 'DHT22（数字输出）', 36, '用于环境温湿度数据采集与物联网感知层实验；量程 -40~80 摄氏度，接线注意电源极性', '/uploads/equ/iot.jpg', 1, NOW(), NOW()),
(13, '无线通信模块', 'ESP32-S3（WiFi+蓝牙双模）', 36, '支持组网与无线通信实验，天线接口勿弯折', '/uploads/equ/iot.jpg', 1, NOW(), NOW()),
(13, '智能摄像头', '海康威视 DS-2CD3T46（400 万像素）', 10, '用于图像采集实验，实验数据仅限教学使用', '/uploads/equ/camera.jpg', 1, NOW(), NOW()),
(13, '频谱分析仪', '鼎阳 SSA3021X（9kHz-2.1GHz）', 4, '输入功率不可超过 +30dBm，防止烧毁前端', '/uploads/equ/spectrumanalyzer.jpg', 1, NOW(), NOW()),
(14, '机架式服务器', '戴尔 R750（2×Xeon 6330/256GB）', 4, '用于大数据平台与虚拟化集群计算节点；虚拟化平台宿主机，重启需提前申请', '/uploads/equ/server.jpg', 1, NOW(), NOW()),
(14, '核心交换机', '华为 S12700E', 2, '用于集群网络核心互联与高速数据交换；集群网络核心设备，配置变更需记录台账', '/uploads/equ/switch.jpg', 1, NOW(), NOW()),
(14, '存储服务器', '浪潮 AS2200G2（24 盘位）', 4, '存放实验数据，每日自动备份', '/uploads/equ/server.jpg', 1, NOW(), NOW()),
(15, '函数信号发生器', '普源 DG1022Z（25MHz 双通道）', 48, '可输出正弦/方波/三角波，实验后关闭输出', '/uploads/equ/siggen.jpg', 1, NOW(), NOW()),
(15, '直流稳压电源', '固纬 GPS-4303C（双路 0-30V/3A）', 48, '输出端严禁短路，实验前检查限流旋钮', '/uploads/equ/powersupply.jpg', 1, NOW(), NOW()),
(15, '数字万用表', '福禄克 F15B+（四位半）', 48, '用于电压、电流、电阻等基础电参数的测量；测电流后表笔插回电压插孔，避免下次误测烧表', '/uploads/equ/multimeter.jpg', 1, NOW(), NOW()),
(15, '逻辑分析仪', '皇晶 LAP-C Pro（32 通道）', 6, '用于数字信号时序分析与多通道逻辑状态观测；采样率最高 500MHz，配合协议解码软件使用', '/uploads/equ/logic.jpg', 1, NOW(), NOW()),
(15, 'FPGA 开发板', 'Xilinx Artix-7 XC7A100T', 24, '用于可编程逻辑器件开发与 FPGA 入门实验；烧写程序需在断电状态插拔下载线', '/uploads/equ/fpga.jpg', 1, NOW(), NOW()),
(15, '数字电路实验箱', '天煌 THD-2', 48, '支持组合/时序逻辑实验，芯片缺口朝左插装', '/uploads/equ/expbox.jpg', 1, NOW(), NOW()),
(15, '直流电子负载', '艾德克斯 IT8511A+（150W）', 3, '用于电源带载测试与负载特性分析；测试时注意散热，勿覆盖通风口', '/uploads/equ/eload.jpg', 1, NOW(), NOW()),
(16, '硬件防火墙', '华为 USG6305E', 4, '安全策略实验用，实验后恢复默认策略', '/uploads/equ/firewall.jpg', 1, NOW(), NOW()),
(16, '漏洞靶机服务器', '戴尔 R740（2×Xeon 4214/128GB）', 4, '用于网络安全攻防演练与漏洞复现实训；靶场环境专用，禁止存放个人数据', '/uploads/equ/server.jpg', 1, NOW(), NOW()),
(16, '渗透测试笔记本', '联想 ThinkPad X1（i7/32GB/2TB）', 15, '仅限在隔离网段内使用，禁止接入外网', '/uploads/equ/laptop.jpg', 1, NOW(), NOW()),
(16, '安全审计系统', '绿盟 NSAS（软硬件一体）', 2, '用于日志审计实验，审计记录仅教学使用', '/uploads/equ/server.jpg', 1, NOW(), NOW()),
(17, '六轴机械臂', '越疆 Dobot Magician（教育版）', 6, '用于机器人运动控制、轨迹规划与示教编程实验；操作前确认工作区无人，急停按钮随时可用', '/uploads/equ/robotarm.jpg', 1, NOW(), NOW()),
(17, '移动机器人平台', '松灵 Scout Mini（差速轮式）', 4, '底盘电量低于 20% 需充电后再实验', '/uploads/equ/mobilerobot.jpg', 1, NOW(), NOW()),
(17, '运动控制器', '雷赛 SMC304（四轴脉冲型）', 8, '用于多轴伺服电机联动控制与运动控制实验；连接电机前确认使能关闭，防止飞车', '/uploads/equ/motionctrl.jpg', 1, NOW(), NOW()),
(17, '工业相机', '海康 MV-CE050（500 万像素）', 8, '用于机器视觉图像采集与视觉检测实验；配套镜头与光源使用，镜头请勿用手直接擦拭', '/uploads/equ/camera.jpg', 1, NOW(), NOW()),
(17, '3D 打印机', '创想三维 CR-10S Pro', 4, '打印前调平热床，打印中勿触碰运动部件', '/uploads/equ/printer3d.jpg', 1, NOW(), NOW()),
(17, '激光切割机', '大族粤铭 CMA0604（60W）', 2, '必须在指导教师陪同下使用，加工材料需报备', '/uploads/equ/lasercutter.jpg', 1, NOW(), NOW());

-- ---------- 演示账号（bcrypt $2a$，与 Java BCryptPasswordEncoder 兼容） ----------
INSERT INTO `user` (create_time, update_time, account, password, name, role, email, phone, avatar, status) VALUES
(NOW(), NOW(), 'stu1018', '$2a$10$KLMZdqGexmMLss.j0euI2OeioBEK8hgBJYZco/EXu5/CLdJZDWiYa', '学生1018', 'student', NULL, NULL, NULL, 1),
(NOW(), NOW(), 'admin_test_1020', '$2a$10$KLMZdqGexmMLss.j0euI2OeioBEK8hgBJYZco/EXu5/CLdJZDWiYa', 'Admin Test', 'admin', NULL, NULL, NULL, 1);

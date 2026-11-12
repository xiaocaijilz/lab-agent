-- 一次性结构变更：设备报修模块（㉕，2026-11-11）
-- 作用（四句，全部可空语义，不动存量数据）：
--   1. equipment.disable_reason  —— 设备停用原因。报修受理置停用时写入报修单 ID，
--      NULL=人工停用（设备管理页手动停用）。确认维修完成时用
--      WHERE disable_reason=<本单ID> 条件更新恢复——只有"因本单停用"才自动恢复，
--      人工停用/其他原因绝不误恢复（需求文档 6.5 的关键业务规则）。
--   2. notification.repair_id   —— 报修通知关联（type=repair_update 时使用；
--      bookingId 是预约专属字段，不混用语义）。
--   3. notification.booking_id 改为可空 —— 报修通知行没有 booking_id，
--      MyBatis-Plus 插入时省略 NULL 列，原 NOT NULL 无默认值会导致整行插入失败
--      （2026-11-11 QA 实测：Field 'booking_id' doesn't have a default value）。
--      两列语义：预约通知 booking_id 有值、repair_id 为 NULL；报修通知反之。
--   4. file.repair_id           —— 报修图片归属（报修单支持多张图；其他上传恒 NULL）。
--
-- 执行：mysql -uroot -p<密码> lab_booking < backend/sql/alter_repair_2026_11.sql
-- 注意：MySQL 8 不支持 ADD COLUMN IF NOT EXISTS——本文件不可盲目重跑
-- （重复执行报"列已存在"）；语句都可空语义、幂等（MODIFY 可重跑），
-- 按句逐个执行失败即停，回滚语句见文末。
ALTER TABLE equipment ADD COLUMN disable_reason BIGINT NULL
    COMMENT '停用原因：报修单ID=因报修停用；NULL=人工停用（设备管理页手动停用）';
ALTER TABLE notification ADD COLUMN repair_id BIGINT NULL
    COMMENT '关联报修单ID（type=repair_update 时使用，外键 → equipment_repair.id）';
ALTER TABLE notification MODIFY booking_id int NULL
    COMMENT '关联预约 ID（type=booking_review 时使用，外键 → booking.id；报修通知该列为 NULL）';
ALTER TABLE `file` ADD COLUMN repair_id BIGINT NULL
    COMMENT '关联报修单ID（报修图片归属；其他上传恒为 NULL）';

-- ㉗ 影响台数（部分停用，2026-11-12）：同一型号 quantity>1 台时只坏其中几台，
-- 受理时管理员填（1..设备库存，默认 1）。预约侧有效库存 = quantity - fault_count，
-- 扣满才整型号不可约。NOT NULL DEFAULT 1 对存量行天然成立（一台报修=一台故障）。
ALTER TABLE equipment_repair ADD COLUMN fault_count INT NOT NULL DEFAULT 1
    COMMENT '影响台数：受理时管理员填（1..设备库存；提交默认 1）；预约侧有效库存 = equipment.quantity - fault_count';

-- ㉗·续 追加报修单（先后发现新故障，2026-11-12）：同一设备已有未结束工单时，
-- 其他学生提交的报修不再被 400 吞掉——转为"待确认追加"单（status=5）挂在
-- 原单下（parent_id），管理员在原单详情采纳（fault_count 合并）或驳回。
-- status=6 已并入（结束态）。uk_open_equip 生成列只有 0/1/2 才占位，
-- 5/6 天然不占"一设备一未结束工单"名额。自引用外键保证 parent 存在。
ALTER TABLE equipment_repair ADD COLUMN parent_id INT NULL
    COMMENT '追加报修单挂靠的原报修单ID（status=5/6 时非空；主单恒 NULL）';
ALTER TABLE equipment_repair ADD CONSTRAINT equipment_repair_ibfk_5
    FOREIGN KEY (parent_id) REFERENCES equipment_repair (id);

-- 回滚：
-- ALTER TABLE equipment DROP COLUMN disable_reason;
-- ALTER TABLE notification DROP COLUMN repair_id;
-- ALTER TABLE notification MODIFY booking_id int NOT NULL;
-- ALTER TABLE `file` DROP COLUMN repair_id;
-- ALTER TABLE equipment_repair DROP FOREIGN KEY equipment_repair_ibfk_5;
-- ALTER TABLE equipment_repair DROP COLUMN parent_id;
-- ALTER TABLE equipment_repair DROP COLUMN fault_count;

package com.lab.booking.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import java.time.LocalDateTime;

/**
 * ㉕ 设备报修单表实体（equipment_repair）。
 *
 * 状态机五态（裸 Integer + javadoc，项目惯例同 Booking 五态）：
 * 0=待受理（学生提交）→ 1=已受理 / 4=已驳回；1=已受理 → 2=维修中；2=维修中 → 3=已完成。
 * 非法流转由 RepairService 逐态拒绝（专属 400 文案），并发防护用条件更新
 * （UPDATE ... WHERE id=? AND status=旧值）。
 *
 * 核心业务不变量（数据库级）：同一设备同时最多一张未结束报修单——见 repair.sql
 * 的生成列 uk_open_equip（未结束状态携带 equipment_id 占位，结束为 NULL 让位）。
 *
 * 设备停用联动：管理员受理勾选"设备需停用"时置 equipment.status=0 并写
 * equipment.disable_reason=本单ID；确认完成勾选"恢复可预约"时按
 * disable_reason=本单ID 条件恢复。报修单状态与设备状态是两个概念：
 * 报修单描述"维修处理进度"，设备状态描述"能不能用/能不能约"。
 *
 * 表里没有 open_equip_key 字段映射：生成列由数据库计算，插入时省略，
 * 唯一键冲突以 DuplicateKeyException 形式抛出（服务层兜底翻译）。
 */
@TableName("equipment_repair")
public class EquipmentRepair {

    @TableId(type = IdType.AUTO)
    private Long id;

    /** 报修设备 ID（外键 → equipment.id） */
    private Long equipmentId;

    /** 报修时设备所属实验室 ID（快照：提交时从 equipment.lab_id 拷来） */
    private Long labId;

    /** 报修学生 ID（外键 → user.id） */
    private Long reporterId;

    /** 故障类型（预设中文值，如"无法启动/功能异常/硬件损坏"） */
    private String faultType;

    /** 故障描述（学生填写） */
    private String description;

    /** 优先级：0=普通，1=紧急（学生可填，管理员受理时可改） */
    private Integer priority;

    /**
     * ㉗ 影响台数（部分停用）：同一设备型号有 quantity>1 台，报修通常只坏其中
     * 几台。受理时管理员填写（缺省 1，上限=equipment.quantity）。可用性数学：
     * 有效库存 = quantity - fault_count，预约侧按有效库存放行；fault_count 达到
     * 库存即等同整型号不可约。提交时默认 1（一台报修=一台故障）。
     */
    private Integer faultCount;

    /** 状态：0=待受理，1=已受理，2=维修中，3=已完成，4=已驳回，
     *  5=待确认追加（追加报修单），6=已并入（追加报修单，结束态） */
    private Integer status;

    /**
     * ㉗·续 追加报修单挂靠的原报修单ID：status=5/6 时非空，主单恒 NULL。
     * 同一设备已有未结束工单时，其他学生提交的报修转为追加单挂到原单下，
     * 管理员在原单详情采纳（fault_count 合并）或驳回——"先后发现同型号
     * 设备 A/B 先后坏"时 B 的报修不再被 400 吞掉（管理员有采纳依据）。
     */
    private Long parentId;

    /** 维修负责人 ID（外键 → user.id，可空=未分配；不建独立维修人员角色） */
    private Long assigneeId;

    /** 受理说明（受理时填写，可空） */
    private String acceptRemark;

    /** 驳回原因（驳回时必填） */
    private String rejectReason;

    /** 最终维修结果（确认完成时必填） */
    private String repairResult;

    /** 受理时间 */
    private LocalDateTime acceptedAt;

    /** 完成时间 */
    private LocalDateTime completedAt;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    @TableField(fill = FieldFill.INSERT_UPDATE)
    private LocalDateTime updateTime;

    public Long getId() {
        return id;
    }

    public void setId(Long id) {
        this.id = id;
    }

    public Long getEquipmentId() {
        return equipmentId;
    }

    public void setEquipmentId(Long equipmentId) {
        this.equipmentId = equipmentId;
    }

    public Long getLabId() {
        return labId;
    }

    public void setLabId(Long labId) {
        this.labId = labId;
    }

    public Long getReporterId() {
        return reporterId;
    }

    public void setReporterId(Long reporterId) {
        this.reporterId = reporterId;
    }

    public String getFaultType() {
        return faultType;
    }

    public void setFaultType(String faultType) {
        this.faultType = faultType;
    }

    public String getDescription() {
        return description;
    }

    public void setDescription(String description) {
        this.description = description;
    }

    public Integer getPriority() {
        return priority;
    }

    public void setPriority(Integer priority) {
        this.priority = priority;
    }

    public Integer getStatus() {
        return status;
    }

    public void setStatus(Integer status) {
        this.status = status;
    }

    public Long getParentId() {
        return parentId;
    }

    public void setParentId(Long parentId) {
        this.parentId = parentId;
    }

    public Integer getFaultCount() {
        return faultCount;
    }

    public void setFaultCount(Integer faultCount) {
        this.faultCount = faultCount;
    }

    public Long getAssigneeId() {
        return assigneeId;
    }

    public void setAssigneeId(Long assigneeId) {
        this.assigneeId = assigneeId;
    }

    public String getAcceptRemark() {
        return acceptRemark;
    }

    public void setAcceptRemark(String acceptRemark) {
        this.acceptRemark = acceptRemark;
    }

    public String getRejectReason() {
        return rejectReason;
    }

    public void setRejectReason(String rejectReason) {
        this.rejectReason = rejectReason;
    }

    public String getRepairResult() {
        return repairResult;
    }

    public void setRepairResult(String repairResult) {
        this.repairResult = repairResult;
    }

    public LocalDateTime getAcceptedAt() {
        return acceptedAt;
    }

    public void setAcceptedAt(LocalDateTime acceptedAt) {
        this.acceptedAt = acceptedAt;
    }

    public LocalDateTime getCompletedAt() {
        return completedAt;
    }

    public void setCompletedAt(LocalDateTime completedAt) {
        this.completedAt = completedAt;
    }

    public LocalDateTime getCreateTime() {
        return createTime;
    }

    public void setCreateTime(LocalDateTime createTime) {
        this.createTime = createTime;
    }

    public LocalDateTime getUpdateTime() {
        return updateTime;
    }

    public void setUpdateTime(LocalDateTime updateTime) {
        this.updateTime = updateTime;
    }
}

package com.lab.booking.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import java.time.LocalDateTime;

/**
 * ㉕ 报修维修日志表实体（repair_log）。
 *
 * 与 audit_log 的分工：本表是**业务时间线**——每次受理/驳回/分配/开始维修/
 * 进度追加/完成确认都 INSERT 一行（append-only，不覆盖），学生端详情页的
 * 时间线和管理员的"历史维修记录"都由它渲染；audit_log 是管理员视角的
 * 操作审计（@AuditOperation 注解异步落库，学生不可见）。两者各管一层，
 * 不互相替代。
 */
@TableName("repair_log")
public class RepairLog {

    @TableId(type = IdType.AUTO)
    private Long id;

    /** 报修单 ID（外键 → equipment_repair.id） */
    private Long repairId;

    /** 操作人 ID（外键 → user.id）：SUBMIT 是报修学生，其余是管理员 */
    private Long operatorId;

    /** 操作类型：SUBMIT/ACCEPT/REJECT/ASSIGN/START/PROGRESS/COMPLETE */
    private String actionType;

    /** 原状态（SUBMIT 为 NULL） */
    private Integer oldStatus;

    /** 新状态（ASSIGN/PROGRESS 不流转状态，为 NULL） */
    private Integer newStatus;

    /** 处理说明/维修进度/驳回原因（按动作类型有不同语义，可空） */
    private String content;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    public Long getId() {
        return id;
    }

    public void setId(Long id) {
        this.id = id;
    }

    public Long getRepairId() {
        return repairId;
    }

    public void setRepairId(Long repairId) {
        this.repairId = repairId;
    }

    public Long getOperatorId() {
        return operatorId;
    }

    public void setOperatorId(Long operatorId) {
        this.operatorId = operatorId;
    }

    public String getActionType() {
        return actionType;
    }

    public void setActionType(String actionType) {
        this.actionType = actionType;
    }

    public Integer getOldStatus() {
        return oldStatus;
    }

    public void setOldStatus(Integer oldStatus) {
        this.oldStatus = oldStatus;
    }

    public Integer getNewStatus() {
        return newStatus;
    }

    public void setNewStatus(Integer newStatus) {
        this.newStatus = newStatus;
    }

    public String getContent() {
        return content;
    }

    public void setContent(String content) {
        this.content = content;
    }

    public LocalDateTime getCreateTime() {
        return createTime;
    }

    public void setCreateTime(LocalDateTime createTime) {
        this.createTime = createTime;
    }
}

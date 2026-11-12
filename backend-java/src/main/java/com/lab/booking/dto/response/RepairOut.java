package com.lab.booking.dto.response;

import java.time.LocalDateTime;

/**
 * ㉕ 报修单信息响应体。学生"我的报修"与管理员"报修管理"共用：
 * 学生列表的 reporter_* / assignee_* / accept_remark / reject_reason /
 * repair_result 字段由 XML 查询不出即为 null（列表接口不需要这些），
 * 详情接口由服务层补全。
 *
 * 用普通 POJO 而不是 record：由 MyBatis 自定义 SQL 的 resultType 直接映射
 * （no-arg 构造 + setter），与 EquipmentOut/BookingOut 同款理由；
 * Jackson 序列化走 getter，全局 SNAKE_CASE 输出 snake_case 字段名。
 */
public class RepairOut {

    private Long id;
    private Long equipmentId;
    private String equipmentName;
    private Long labId;
    private String labName;
    private Long reporterId;
    private String reporterName;
    private String reporterAccount;
    private String faultType;
    private String description;
    private Integer priority;
    private Integer status;
    private Long assigneeId;
    private String assigneeName;
    private String acceptRemark;
    private String rejectReason;
    private String repairResult;
    private LocalDateTime acceptedAt;
    private LocalDateTime completedAt;
    private LocalDateTime createTime;
    private LocalDateTime updateTime;
    /** ㉗·续 追加报修单挂靠的原报修单ID（status=5/6 非空；主单 NULL） */
    private Long parentId;
    /** ㉗·续 该单名下待确认追加（status=5）的追加单数——仅管理员列表返回
     *  （selectPageAdmin 子查询），列表行"N 条追加待确认"徽标的数据源；
     *  主单才有值，追加单为 0 */
    private Integer pendingAppends;

    public RepairOut() {
    }

    /** 服务层手工构造用（submit 接口返回单条时） */
    public RepairOut(Long id, Long equipmentId, String equipmentName, Long labId, String labName,
                     Long reporterId, String reporterName, String reporterAccount, String faultType,
                     String description, Integer priority, Integer status, Long assigneeId,
                     String assigneeName, String acceptRemark, String rejectReason, String repairResult,
                     LocalDateTime acceptedAt, LocalDateTime completedAt,
                     LocalDateTime createTime, LocalDateTime updateTime,
                     Long parentId, Integer pendingAppends) {
        this.id = id;
        this.equipmentId = equipmentId;
        this.equipmentName = equipmentName;
        this.labId = labId;
        this.labName = labName;
        this.reporterId = reporterId;
        this.reporterName = reporterName;
        this.reporterAccount = reporterAccount;
        this.faultType = faultType;
        this.description = description;
        this.priority = priority;
        this.status = status;
        this.assigneeId = assigneeId;
        this.assigneeName = assigneeName;
        this.acceptRemark = acceptRemark;
        this.rejectReason = rejectReason;
        this.repairResult = repairResult;
        this.acceptedAt = acceptedAt;
        this.completedAt = completedAt;
        this.createTime = createTime;
        this.updateTime = updateTime;
        this.parentId = parentId;
        this.pendingAppends = pendingAppends;
    }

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

    public String getEquipmentName() {
        return equipmentName;
    }

    public void setEquipmentName(String equipmentName) {
        this.equipmentName = equipmentName;
    }

    public Long getLabId() {
        return labId;
    }

    public void setLabId(Long labId) {
        this.labId = labId;
    }

    public String getLabName() {
        return labName;
    }

    public void setLabName(String labName) {
        this.labName = labName;
    }

    public Long getReporterId() {
        return reporterId;
    }

    public void setReporterId(Long reporterId) {
        this.reporterId = reporterId;
    }

    public String getReporterName() {
        return reporterName;
    }

    public void setReporterName(String reporterName) {
        this.reporterName = reporterName;
    }

    public String getReporterAccount() {
        return reporterAccount;
    }

    public void setReporterAccount(String reporterAccount) {
        this.reporterAccount = reporterAccount;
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

    public Long getAssigneeId() {
        return assigneeId;
    }

    public void setAssigneeId(Long assigneeId) {
        this.assigneeId = assigneeId;
    }

    public String getAssigneeName() {
        return assigneeName;
    }

    public void setAssigneeName(String assigneeName) {
        this.assigneeName = assigneeName;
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

    public Long getParentId() {
        return parentId;
    }

    public void setParentId(Long parentId) {
        this.parentId = parentId;
    }

    public Integer getPendingAppends() {
        return pendingAppends;
    }

    public void setPendingAppends(Integer pendingAppends) {
        this.pendingAppends = pendingAppends;
    }
}

package com.lab.booking.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import java.time.LocalDateTime;

/**
 * 操作审计日志实体（全栈补强 ③，append-only）：
 * 只有插入没有更新/删除——没有 updateTime 字段，后端也没有对应写接口。
 * user_id 无外键、user_name 是快照：用户被删除后日志必须留存可读。
 * createTime 由切面在请求线程填"操作时间"（MyMetaObjectHandler 的 strictInsertFill
 * 会跳过非 null 值，不会覆盖）；不依赖异步写入时间，分页排序不漂。
 */
@TableName("audit_log")
public class AuditLog {

    @TableId(type = IdType.AUTO)
    private Long id;

    /** 操作人 ID（可空：快照语义，无外键） */
    private Long userId;

    /** 操作人姓名快照（姓名缺省时用账号） */
    private String userName;

    /** 模块中文标签（如 预约审核） */
    private String module;

    /** 动作中文标签（如 通过） */
    private String action;

    /** 操作参数（JSON，密码已脱敏，截断 2000） */
    private String detail;

    /** 1=成功 0=失败 */
    private Integer success;

    /** 失败原因（截断 500，成功时为 null） */
    private String errorMsg;

    /** 来源 IP */
    private String ip;

    /** 操作时间（切面在请求线程填值，DB 无默认值且 NOT NULL） */
    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    public Long getId() {
        return id;
    }

    public void setId(Long id) {
        this.id = id;
    }

    public Long getUserId() {
        return userId;
    }

    public void setUserId(Long userId) {
        this.userId = userId;
    }

    public String getUserName() {
        return userName;
    }

    public void setUserName(String userName) {
        this.userName = userName;
    }

    public String getModule() {
        return module;
    }

    public void setModule(String module) {
        this.module = module;
    }

    public String getAction() {
        return action;
    }

    public void setAction(String action) {
        this.action = action;
    }

    public String getDetail() {
        return detail;
    }

    public void setDetail(String detail) {
        this.detail = detail;
    }

    public Integer getSuccess() {
        return success;
    }

    public void setSuccess(Integer success) {
        this.success = success;
    }

    public String getErrorMsg() {
        return errorMsg;
    }

    public void setErrorMsg(String errorMsg) {
        this.errorMsg = errorMsg;
    }

    public String getIp() {
        return ip;
    }

    public void setIp(String ip) {
        this.ip = ip;
    }

    public LocalDateTime getCreateTime() {
        return createTime;
    }

    public void setCreateTime(LocalDateTime createTime) {
        this.createTime = createTime;
    }
}

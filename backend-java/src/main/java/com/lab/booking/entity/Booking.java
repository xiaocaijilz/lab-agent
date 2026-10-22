package com.lab.booking.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 预约表实体（1:1 对齐 models/booking.py）。
 * equipment_id 为 NULL = 约整间实验室，非 NULL = 约这台设备（lab_id 仍存）。
 * status 五态：0=已取消，1=待审核，2=已通过，3=已拒绝，4=已过期。
 * book_date 用 LocalDate（DATE 列）；start_time/end_time 用 String 存 HH:mm
 * （定长补零，字符串比较即时间先后，冲突判断直接比大小）。
 */
@TableName("booking")
public class Booking {

    @TableId(type = IdType.AUTO)
    private Long id;

    /** 预约人 ID（外键 → user.id） */
    private Long userId;

    /** 预约的实验室 ID（外键 → lab.id） */
    private Long labId;

    /** 预约的设备 ID（外键 → equipment.id）；NULL=预约整间实验室 */
    private Long equipmentId;

    /** 预约日期（只存日期） */
    private LocalDate bookDate;

    /** 开始时间 HH:mm */
    private String startTime;

    /** 结束时间 HH:mm */
    private String endTime;

    /** 备注（可选） */
    private String remark;

    /** 状态：0=已取消，1=待审核，2=已通过，3=已拒绝，4=已过期 */
    private Integer status;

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

    public Long getUserId() {
        return userId;
    }

    public void setUserId(Long userId) {
        this.userId = userId;
    }

    public Long getLabId() {
        return labId;
    }

    public void setLabId(Long labId) {
        this.labId = labId;
    }

    public Long getEquipmentId() {
        return equipmentId;
    }

    public void setEquipmentId(Long equipmentId) {
        this.equipmentId = equipmentId;
    }

    public LocalDate getBookDate() {
        return bookDate;
    }

    public void setBookDate(LocalDate bookDate) {
        this.bookDate = bookDate;
    }

    public String getStartTime() {
        return startTime;
    }

    public void setStartTime(String startTime) {
        this.startTime = startTime;
    }

    public String getEndTime() {
        return endTime;
    }

    public void setEndTime(String endTime) {
        this.endTime = endTime;
    }

    public String getRemark() {
        return remark;
    }

    public void setRemark(String remark) {
        this.remark = remark;
    }

    public Integer getStatus() {
        return status;
    }

    public void setStatus(Integer status) {
        this.status = status;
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

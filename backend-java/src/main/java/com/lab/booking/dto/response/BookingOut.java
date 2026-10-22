package com.lab.booking.dto.response;

import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 预约信息响应体（对齐 BookingOut）。lab_name / lab_location / equipment_name
 * 是 join 查出来的（实验室预约行 equipment_name 由服务层补空串，同 Python "or ''"）。
 * POJO 的理由同 EquipmentOut（MyBatis resultType 直接映射）。
 */
public class BookingOut {

    private Long id;
    private Long labId;
    private String labName;
    private String labLocation;
    private Long equipmentId;
    private String equipmentName;
    private LocalDate bookDate;
    private String startTime;
    private String endTime;
    private String remark;
    private Integer status;
    private LocalDateTime createTime;

    public BookingOut() {
    }

    /** 服务层手工构造用（create 接口返回单条时） */
    public BookingOut(Long id, Long labId, String labName, String labLocation, Long equipmentId,
                      String equipmentName, LocalDate bookDate, String startTime, String endTime,
                      String remark, Integer status, LocalDateTime createTime) {
        this.id = id;
        this.labId = labId;
        this.labName = labName;
        this.labLocation = labLocation;
        this.equipmentId = equipmentId;
        this.equipmentName = equipmentName;
        this.bookDate = bookDate;
        this.startTime = startTime;
        this.endTime = endTime;
        this.remark = remark;
        this.status = status;
        this.createTime = createTime;
    }

    public Long getId() {
        return id;
    }

    public void setId(Long id) {
        this.id = id;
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

    public String getLabLocation() {
        return labLocation;
    }

    public void setLabLocation(String labLocation) {
        this.labLocation = labLocation;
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
}

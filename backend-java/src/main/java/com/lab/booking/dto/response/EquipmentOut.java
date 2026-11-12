package com.lab.booking.dto.response;

import java.time.LocalDateTime;

/**
 * 设备信息响应体（对齐 EquipmentOut）。lab_* 五字段是 join Lab 查出来的
 * （不是 equipment 表的列），学生卡片视图的"图片 + 实验室四件套"全靠它们。
 *
 * 用普通 POJO 而不是 record：本类由 MyBatis 自定义 SQL 的 resultType 直接映射
 * （no-arg 构造 + setter），规避 record 映射风险；Jackson 序列化走 getter，
 * 全局 SNAKE_CASE 策略输出 snake_case 字段名。
 */
public class EquipmentOut {

    private Long id;
    private Long labId;
    private String labName;
    private String labLocation;
    private Integer labCapacity;
    private String labOpenTime;
    private String labCloseTime;
    private String name;
    private String spec;
    private Integer quantity;
    private String description;
    private String img;
    private Integer status;
    /** ㉕ 停用原因：报修单ID=报修停用；NULL=人工停用或未停用（前端"维修中"标签数据源） */
    private Long disableReason;
    /** ㉗·续 维修中台数：该设备未结束工单（已受理/维修中）的 fault_count。
     *  0=无维修中台数。学生/管理两端列表共用：展示"部分停用（X 台维修中）"
     *  徽标 + 预约按钮禁用条件（quantity - repairFaultCount <= 0 才禁）。 */
    private Integer repairFaultCount;
    private LocalDateTime createTime;

    public EquipmentOut() {
    }

    /** 服务层手工构造用（create/update 接口返回单条时） */
    public EquipmentOut(Long id, Long labId, String labName, String labLocation, Integer labCapacity,
                        String labOpenTime, String labCloseTime, String name, String spec, Integer quantity,
                        String description, String img, Integer status, Long disableReason,
                        LocalDateTime createTime) {
        this.id = id;
        this.labId = labId;
        this.labName = labName;
        this.labLocation = labLocation;
        this.labCapacity = labCapacity;
        this.labOpenTime = labOpenTime;
        this.labCloseTime = labCloseTime;
        this.name = name;
        this.spec = spec;
        this.quantity = quantity;
        this.description = description;
        this.img = img;
        this.status = status;
        this.disableReason = disableReason;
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

    public Integer getLabCapacity() {
        return labCapacity;
    }

    public void setLabCapacity(Integer labCapacity) {
        this.labCapacity = labCapacity;
    }

    public String getLabOpenTime() {
        return labOpenTime;
    }

    public void setLabOpenTime(String labOpenTime) {
        this.labOpenTime = labOpenTime;
    }

    public String getLabCloseTime() {
        return labCloseTime;
    }

    public void setLabCloseTime(String labCloseTime) {
        this.labCloseTime = labCloseTime;
    }

    public String getName() {
        return name;
    }

    public void setName(String name) {
        this.name = name;
    }

    public String getSpec() {
        return spec;
    }

    public void setSpec(String spec) {
        this.spec = spec;
    }

    public Integer getQuantity() {
        return quantity;
    }

    public void setQuantity(Integer quantity) {
        this.quantity = quantity;
    }

    public String getDescription() {
        return description;
    }

    public void setDescription(String description) {
        this.description = description;
    }

    public String getImg() {
        return img;
    }

    public void setImg(String img) {
        this.img = img;
    }

    public Integer getStatus() {
        return status;
    }

    public void setStatus(Integer status) {
        this.status = status;
    }

    public Long getDisableReason() {
        return disableReason;
    }

    public void setDisableReason(Long disableReason) {
        this.disableReason = disableReason;
    }

    public Integer getRepairFaultCount() {
        return repairFaultCount;
    }

    public void setRepairFaultCount(Integer repairFaultCount) {
        this.repairFaultCount = repairFaultCount;
    }

    public LocalDateTime getCreateTime() {
        return createTime;
    }

    public void setCreateTime(LocalDateTime createTime) {
        this.createTime = createTime;
    }
}

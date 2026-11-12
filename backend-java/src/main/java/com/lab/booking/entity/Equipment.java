package com.lab.booking.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import java.time.LocalDateTime;

/**
 * 设备表实体（1:1 对齐 models/equipment.py）：一行设备永远属于一间实验室
 * （lab_id 外键 NOT NULL，RESTRICT 不级联删除）。
 */
@TableName("equipment")
public class Equipment {

    @TableId(type = IdType.AUTO)
    private Long id;

    /** 所属实验室 ID（外键 → lab.id） */
    private Long labId;

    /** 设备名称 */
    private String name;

    /** 规格型号 */
    private String spec;

    /** 数量：0=无库存 */
    private Integer quantity;

    /** 设备说明（可空，TEXT） */
    private String description;

    /** 图片：/uploads/xxx 相对路径（可空） */
    private String img;

    /** 状态：0=停用（不可借），1=正常 */
    private Integer status;

    /** ㉕ 停用原因：报修停用=报修单ID（equipment_repair.id）；NULL=人工停用。
     *  受理勾选停用 → status=0 + disable_reason=报修单ID；完成勾选恢复 →
     *  按 disable_reason=报修单ID 条件恢复（谁停的谁负责恢复，人工停用
     *  绝不被报修流程动）。管理员手动改状态时清空（最终裁决）。 */
    private Long disableReason;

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

    public Long getLabId() {
        return labId;
    }

    public void setLabId(Long labId) {
        this.labId = labId;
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

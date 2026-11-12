package com.lab.booking.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import java.time.LocalDateTime;

/**
 * 上传文件表实体（1:1 对齐 models/file.py）。
 * 类名 FileEntity 避开 java.io.File 撞名；表名反引号（file 与引擎关键字易混）。
 */
@TableName("`file`")
public class FileEntity {

    @TableId(type = IdType.AUTO)
    private Long id;

    /** 原始文件名（可含中文；只存库，不用于磁盘路径） */
    private String filename;

    /** 磁盘存储名：32 位随机十六进制串 + 小写扩展名（唯一） */
    private String storedName;

    /** 文件大小（字节） */
    private Integer size;

    /** MIME 类型（客户端自报，仅供参考） */
    private String contentType;

    /** 访问地址：/uploads/<stored_name> 相对路径 */
    private String url;

    /** 上传者用户 ID（外键 → user.id） */
    private Long uploaderId;

    /** ㉕ 归属报修单 ID（equipment_repair.id）：报修图片挂单用；其他上传恒 NULL。
     *  少一张桥接表——一个文件只属于一个业务对象（设备图走 equipment.img 列）。 */
    private Long repairId;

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

    public String getFilename() {
        return filename;
    }

    public void setFilename(String filename) {
        this.filename = filename;
    }

    public String getStoredName() {
        return storedName;
    }

    public void setStoredName(String storedName) {
        this.storedName = storedName;
    }

    public Integer getSize() {
        return size;
    }

    public void setSize(Integer size) {
        this.size = size;
    }

    public String getContentType() {
        return contentType;
    }

    public void setContentType(String contentType) {
        this.contentType = contentType;
    }

    public String getUrl() {
        return url;
    }

    public void setUrl(String url) {
        this.url = url;
    }

    public Long getUploaderId() {
        return uploaderId;
    }

    public void setUploaderId(Long uploaderId) {
        this.uploaderId = uploaderId;
    }

    public Long getRepairId() {
        return repairId;
    }

    public void setRepairId(Long repairId) {
        this.repairId = repairId;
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

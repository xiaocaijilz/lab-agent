package com.lab.booking.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import java.time.LocalDateTime;

/**
 * ㉓ 审核通知表实体（离线补偿）：审核结果持久化，学生登录时拉未读。
 *
 * 为什么 ⑲ 的"纯 WS 推送"不够：推送只送达在线连接——学生离线时审核，
 * 通知直接丢失（推送跳过只打 debug 日志），重新登录后无任何提醒
 * （2026-11-10 用户实测撞上：预约 1646 审核时学生 WS 恰好断线 26s）。
 * 本表是通知的"唯一事实源"：审核落库即 INSERT 一行（read_flag=0），
 * WS 推送降级为"在线秒达"的体验层；学生登录拉未读徽标、进首页/我的预约
 * 时 read-all 标记已读。read_flag=0 的行永远不会丢，离线多久都能补上。
 */
@TableName("notification")
public class Notification {

    @TableId(type = IdType.AUTO)
    private Long id;

    /** 接收人（学生）ID（外键 → user.id） */
    private Long userId;

    /** 消息类型：booking_review=预约审核，repair_update=报修进展 */
    private String type;

    /** 关联预约 ID（外键 → booking.id，booking_review 用） */
    private Long bookingId;

    /** ㉕ 关联报修单 ID（equipment_repair.id，repair_update 用；另一类恒 NULL） */
    private Long repairId;

    /** 标题（预约审核通过 / 预约审核未通过） */
    private String title;

    /** 正文（与 WS 推送的 message 一致，两通道文案不分裂） */
    private String message;

    /** 0=未读 1=已读 */
    private Integer readFlag;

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

    public String getType() {
        return type;
    }

    public void setType(String type) {
        this.type = type;
    }

    public Long getBookingId() {
        return bookingId;
    }

    public void setBookingId(Long bookingId) {
        this.bookingId = bookingId;
    }

    public Long getRepairId() {
        return repairId;
    }

    public void setRepairId(Long repairId) {
        this.repairId = repairId;
    }

    public String getTitle() {
        return title;
    }

    public void setTitle(String title) {
        this.title = title;
    }

    public String getMessage() {
        return message;
    }

    public void setMessage(String message) {
        this.message = message;
    }

    public Integer getReadFlag() {
        return readFlag;
    }

    public void setReadFlag(Integer readFlag) {
        this.readFlag = readFlag;
    }

    public LocalDateTime getCreateTime() {
        return createTime;
    }

    public void setCreateTime(LocalDateTime createTime) {
        this.createTime = createTime;
    }
}

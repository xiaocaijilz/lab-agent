package com.lab.booking.dto.response;

/**
 * 管理员查看的预约信息（对齐 BookingAdminOut）：BookingOut 全字段 + 预约人姓名
 * （user_name 是 join `user` 查出来的）。POJO 的理由同 BookingOut。
 */
public class BookingAdminOut extends BookingOut {

    private String userName;

    public BookingAdminOut() {
    }

    public BookingAdminOut(Long id, Long labId, String labName, String labLocation, Long equipmentId,
                           String equipmentName, java.time.LocalDate bookDate, String startTime, String endTime,
                           String remark, Integer status, java.time.LocalDateTime createTime, String userName) {
        super(id, labId, labName, labLocation, equipmentId, equipmentName, bookDate, startTime, endTime,
                remark, status, createTime);
        this.userName = userName;
    }

    public String getUserName() {
        return userName;
    }

    public void setUserName(String userName) {
        this.userName = userName;
    }
}

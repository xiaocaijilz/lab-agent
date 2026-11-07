package com.lab.booking.dto.response;

/**
 * ⑮ 看板状态分布点：某状态（0~4，同预约五态）的预约数量。
 * 文案映射在前端做（与 bookingadmin.vue 的 STATUS_MAP 同一份）。
 */
public class StatusPointOut {

    private Integer status;
    private long count;

    public StatusPointOut() {
    }

    public StatusPointOut(Integer status, long count) {
        this.status = status;
        this.count = count;
    }

    public Integer getStatus() {
        return status;
    }

    public void setStatus(Integer status) {
        this.status = status;
    }

    public long getCount() {
        return count;
    }

    public void setCount(long count) {
        this.count = count;
    }
}

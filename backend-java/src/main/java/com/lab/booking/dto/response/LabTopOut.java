package com.lab.booking.dto.response;

/**
 * ⑮ 看板实验室热度 TOP：实验室名 + 近 30 天预约量。
 */
public class LabTopOut {

    private String labName;
    private long count;

    public LabTopOut() {
    }

    public LabTopOut(String labName, long count) {
        this.labName = labName;
        this.count = count;
    }

    public String getLabName() {
        return labName;
    }

    public void setLabName(String labName) {
        this.labName = labName;
    }

    public long getCount() {
        return count;
    }

    public void setCount(long count) {
        this.count = count;
    }
}

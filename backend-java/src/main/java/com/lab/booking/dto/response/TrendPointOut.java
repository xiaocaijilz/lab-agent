package com.lab.booking.dto.response;

/**
 * ⑮ 看板趋势点：某一天的预约量（date 是 DATE_FORMAT 出来的字符串
 * "YYYY-MM-DD"，比 LocalDate 少一层 JDBC 类型映射，也方便服务层补零）。
 */
public class TrendPointOut {

    private String date;
    private long count;

    public TrendPointOut() {
    }

    public TrendPointOut(String date, long count) {
        this.date = date;
        this.count = count;
    }

    public String getDate() {
        return date;
    }

    public void setDate(String date) {
        this.date = date;
    }

    public long getCount() {
        return count;
    }

    public void setCount(long count) {
        this.count = count;
    }
}

package com.lab.booking.dto.response;

/**
 * ㉕ 报修管理页顶部四态统计卡（GET /api/repair/admin/summary）。
 * POJO：由 Mapper @Select 子查询直映 resultType（no-arg 构造 + setter）。
 */
public class RepairSummaryOut {

    private long pending;
    private long accepted;
    private long inProgress;
    private long completed;

    public RepairSummaryOut() {
    }

    public RepairSummaryOut(long pending, long accepted, long inProgress, long completed) {
        this.pending = pending;
        this.accepted = accepted;
        this.inProgress = inProgress;
        this.completed = completed;
    }

    public long getPending() {
        return pending;
    }

    public void setPending(long pending) {
        this.pending = pending;
    }

    public long getAccepted() {
        return accepted;
    }

    public void setAccepted(long accepted) {
        this.accepted = accepted;
    }

    public long getInProgress() {
        return inProgress;
    }

    public void setInProgress(long inProgress) {
        this.inProgress = inProgress;
    }

    public long getCompleted() {
        return completed;
    }

    public void setCompleted(long completed) {
        this.completed = completed;
    }
}

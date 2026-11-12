package com.lab.booking.dto.response;

import java.util.List;

/**
 * ㉕ 报修单详情（学生/管理员共用）：报修单全字段 + 按时间正序的维修日志
 * 时间线 + 故障图片地址列表。logs 由服务层拼操作人姓名。
 * ㉖ pendingBookings：该设备未开始的预约数（待审核+已通过，日期未到）——
 * 管理端受理弹窗的提示数据；学生端拿到也无害（不看而已）。
 */
public record RepairDetailOut(
        RepairOut repair,
        List<RepairLogOut> logs,
        List<String> images,
        int pendingBookings) {
}

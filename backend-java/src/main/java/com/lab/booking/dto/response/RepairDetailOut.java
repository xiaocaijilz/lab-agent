package com.lab.booking.dto.response;

import java.util.List;

/**
 * ㉕ 报修单详情（学生/管理员共用）：报修单全字段 + 按时间正序的维修日志
 * 时间线 + 故障图片地址列表。logs 由服务层拼操作人姓名。
 * ㉖ pendingBookings：该设备未开始的预约数（待审核+已通过，日期未到）——
 * 管理端受理弹窗的提示数据；学生端拿到也无害（不看而已）。
 * ㉗ faultCount / equipmentQuantity：影响台数与设备库存——管理端展示
 * "故障 X/库存 Y 台"、受理弹窗 el-input-number 的 max 取 equipmentQuantity。
 * ㉗·续 appends：本单名下的追加报修单列表（status=5 待确认/6 已并入，
 * 管理端详情"追加报修"区用——采纳合并 fault_count 或驳回；学生详情不返回）。
 */
public record RepairDetailOut(
        RepairOut repair,
        List<RepairLogOut> logs,
        List<String> images,
        int pendingBookings,
        int faultCount,
        int equipmentQuantity,
        List<RepairOut> appends) {
}

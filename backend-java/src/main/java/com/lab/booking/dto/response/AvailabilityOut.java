package com.lab.booking.dto.response;

/**
 * ⑤ 可预约性查询结果（GET /api/booking/availability，AI 工具调用用）。
 * 全局 Jackson SNAKE_CASE 自动把 remainingQuantity 等序列化成 snake_case。
 * rule 取值：ok | past_date | outside_hours | user_conflict | lab_booked |
 * equipment_in_lab | equip_full | capacity_full | lab_wholly_booked |
 * lab_disabled | equip_disabled | equip_no_stock。
 * reason 是中文文案，与 createBooking 的冲突提示逐字一致。
 */
public record AvailabilityOut(
        boolean available,
        String rule,
        String reason,
        Integer remainingQuantity, // 设备预约才有；整间为 null
        Integer remainingCapacity, // 设备预约才有；整间为 null
        String labName,
        String equipmentName,      // 整间为 null
        String openTime,
        String closeTime) {
}

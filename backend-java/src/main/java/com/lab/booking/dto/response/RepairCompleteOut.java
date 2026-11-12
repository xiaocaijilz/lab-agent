package com.lab.booking.dto.response;

/**
 * ㉕ 完成确认结果：equipment_hint 只在"勾选了恢复但设备未被本单恢复"时有值
 * （停用原因非本单——人工停用或已被手动处理，需到设备管理确认），
 * 前端按需展示，null=无提示。不是错误：报修单已正常完成。
 */
public record RepairCompleteOut(
        Long repairId,
        String equipmentHint) {
}

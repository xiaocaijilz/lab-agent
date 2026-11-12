package com.lab.booking.dto.response;

/**
 * ㉕ 受理结果：equipment_hint 只在"勾选了停用但设备未被本单停用"时有值
 * （设备本就被人工停着——本单不改变设备状态），前端按需展示，null=无提示。
 * 不是错误：受理本身成功，提示只是设备状态域的信息。
 */
public record RepairAcceptOut(
        Long repairId,
        String equipmentHint) {
}

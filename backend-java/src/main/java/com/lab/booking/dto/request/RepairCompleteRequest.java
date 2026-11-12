package com.lab.booking.dto.request;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/**
 * ㉕ 确认维修完成请求体。
 * repair_result 必填（需求文档 6.5：恢复前必须校验"维修结果已填写"）。
 * restore_equipment 缺省按 true（"设备已恢复，恢复可预约"默认勾选）：
 * 恢复是条件更新 WHERE disable_reason=本单ID——只有"因本单停用"的设备
 * 才会被自动恢复，人工停用/其他原因绝不动（详见 RepairService）。
 */
public record RepairCompleteRequest(
        @NotBlank @Size(max = 2000) String repairResult,
        Boolean restoreEquipment) {
}

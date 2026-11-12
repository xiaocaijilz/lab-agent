package com.lab.booking.dto.request;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

import java.util.List;

/**
 * ㉕ 报修提交请求体。
 *
 * 实验室不从前端收：lab_id 由服务层从 equipment.lab_id 拷快照（防绕过——
 * 前端把"设备属于实验室"的校验做没做，服务端都不信）。
 * 联系方式不从前端收：从登录用户的 phone/email 读（用户表已有，可空）。
 * 故障类型是预设中文值（无法启动/功能异常/硬件损坏/网络连接异常/配件缺失/
 * 其他），前端下拉选择，服务端只做长度校验不做枚举白名单——新类型加进
 * 前端下拉即可，后端不用跟着发版。
 * faultCount：㉗·续 学生提交时发现坏了多少台就填多少（缺省 1，上限=设备
 * 库存，服务层校验）。提交撞上他人未结束工单时本单转为追加报修单，
 * faultCount 是管理员采纳时合并进原单的台数。
 */
public record RepairCreateRequest(
        @NotNull Long equipmentId,
        @NotBlank @Size(max = 32) String faultType,
        @NotBlank @Size(min = 5, max = 1000) String description,
        @Min(0) @Max(1) Integer priority,
        @Min(1) Integer faultCount,
        @Size(max = 3) List<Long> fileIds) {
}

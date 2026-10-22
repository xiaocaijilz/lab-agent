package com.lab.booking.dto.response;

import java.util.List;

/** 分页列表的统一响应数据（对齐 UserListData / LabListData / EquipmentListData / BookingListData） */
public record PageData<T>(long total, List<T> items) {
}

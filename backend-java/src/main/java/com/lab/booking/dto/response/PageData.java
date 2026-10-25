package com.lab.booking.dto.response;

import java.util.List;

/** 分页列表的统一响应数据（对齐 UserListData / LabListData / EquipmentListData / BookingListData） */
public record PageData<T>(long total, List<T> items) {

    /**
     * 内存分页工厂（④ 缓存热路径用）：缓存整表 + Java 侧切片，
     * 与 SQL LIMIT 语义一致——page 超出范围时 items 为空、total 不变。
     */
    public static <T> PageData<T> of(List<T> all, long page, long pageSize) {
        int from = (int) Math.min((page - 1) * pageSize, all.size());
        int to = (int) Math.min(from + pageSize, all.size());
        return new PageData<>(all.size(), all.subList(from, to));
    }
}

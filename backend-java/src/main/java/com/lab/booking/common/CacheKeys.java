package com.lab.booking.common;

/**
 * ④ 缓存 key 常量。key 名需要跨服务共享：改实验室会连带让设备列表缓存里的
 * lab_* 五字段过期（EquipmentOut 内嵌实验室信息），LabService 的写操作要删
 * EQUIP_ALL，所以集中放这里而不是散在两个 Service 里。
 * 前缀 cache: 与预约锁的 booking:、限流的 chat: 区分，一眼看出 key 归属。
 */
public final class CacheKeys {

    /** 实验室全表列表（无 keyword 的 listLabs 热路径） */
    public static final String LAB_ALL = "cache:lab:all";
    /** 实验室下拉选项（listOptions） */
    public static final String LAB_OPTIONS = "cache:lab:options";
    /** 实验室详情 key 前缀，拼 labId：cache:lab:{id} */
    public static final String LAB_PREFIX = "cache:lab:";
    /** 设备全 JOIN 表列表（无 keyword 的 listEquipment 热路径） */
    public static final String EQUIP_ALL = "cache:equip:all";

    private CacheKeys() {
    }
}

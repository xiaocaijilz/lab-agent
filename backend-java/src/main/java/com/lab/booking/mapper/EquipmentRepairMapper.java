package com.lab.booking.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.lab.booking.dto.response.RepairOut;
import com.lab.booking.dto.response.RepairSummaryOut;
import com.lab.booking.entity.EquipmentRepair;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

/**
 * ㉕ 报修单表 Mapper。分页 JOIN 查询见 resources/mapper/EquipmentRepairMapper.xml；
 * 四态统计用 @Select 子查询一次往返（看板/管理页顶部统计卡，量小不值得拆四个接口）。
 * 无 @Mapper 注解——@MapperScan("com.lab.booking.mapper") 统一扫描。
 */
public interface EquipmentRepairMapper extends BaseMapper<EquipmentRepair> {

    /** 学生"我的报修"分页：JOIN equipment + lab 取名称；可选 status 筛选（0~4，不传=全部） */
    IPage<RepairOut> selectPageMy(IPage<?> page, @Param("userId") Long userId,
                                  @Param("status") Integer status);

    /** 管理员报修分页：JOIN equipment + lab + user（报修人）+ LEFT JOIN user（负责人）。
     *  可选筛选：status/priority/lab_id/equipment_id；keyword 匹配报修人姓名/账号/设备名；
     *  dateStart/dateEnd = 创建时间半开区间（管理页日期筛选） */
    IPage<RepairOut> selectPageAdmin(IPage<?> page, @Param("status") Integer status,
                                     @Param("priority") Integer priority,
                                     @Param("labId") Long labId,
                                     @Param("equipmentId") Long equipmentId,
                                     @Param("keyword") String keyword,
                                     @Param("dateStart") String dateStart,
                                     @Param("dateEnd") String dateEnd);

    /** 管理页四态统计：待受理/已受理/维修中/已完成 */
    @Select("SELECT "
            + "(SELECT COUNT(*) FROM equipment_repair WHERE status = 0) AS pending, "
            + "(SELECT COUNT(*) FROM equipment_repair WHERE status = 1) AS accepted, "
            + "(SELECT COUNT(*) FROM equipment_repair WHERE status = 2) AS in_progress, "
            + "(SELECT COUNT(*) FROM equipment_repair WHERE status = 3) AS completed")
    RepairSummaryOut countSummary();
}

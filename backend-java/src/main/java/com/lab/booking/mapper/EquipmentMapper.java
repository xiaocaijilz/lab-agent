package com.lab.booking.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.lab.booking.dto.response.EquipmentOut;
import com.lab.booking.entity.Equipment;
import org.apache.ibatis.annotations.Param;

import java.util.List;

/**
 * 设备表 Mapper。分页列表带实验室信息（lab_* 五字段），JOIN 查询见
 * resources/mapper/EquipmentMapper.xml 的 selectPageWithLab / selectAllWithLab。
 */
public interface EquipmentMapper extends BaseMapper<Equipment> {

    /** 设备分页列表：INNER JOIN lab，可选 lab_id 等值过滤 + keyword 四列 OR LIKE */
    IPage<EquipmentOut> selectPageWithLab(IPage<?> page,
                                          @Param("labId") Long labId,
                                          @Param("kw") String kw);

    /** 设备全量列表（无分页无过滤）：④ 缓存热路径整表缓存用，排序与分页版一致 */
    List<EquipmentOut> selectAllWithLab();
}

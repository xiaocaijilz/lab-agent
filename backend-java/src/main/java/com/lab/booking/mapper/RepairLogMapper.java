package com.lab.booking.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.lab.booking.entity.RepairLog;

/** ㉕ 报修维修日志表 Mapper（纯 BaseMapper：按 repair_id 查询走服务层 LambdaQueryWrapper） */
public interface RepairLogMapper extends BaseMapper<RepairLog> {
}

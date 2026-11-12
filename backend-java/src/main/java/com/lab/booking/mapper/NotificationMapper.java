package com.lab.booking.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.lab.booking.entity.Notification;
import org.apache.ibatis.annotations.Mapper;

/**
 * 审核通知表 Mapper（㉓ 离线补偿）。单表读写，BaseMapper + LambdaQueryWrapper
 * 足够，不需要 XML。
 */
@Mapper
public interface NotificationMapper extends BaseMapper<Notification> {
}

package com.lab.booking.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.lab.booking.entity.User;

/** 用户表 Mapper：简单列表/单行查询用 LambdaQueryWrapper，无需自定义 SQL */
public interface UserMapper extends BaseMapper<User> {
}

package com.lab.booking.mapper;

import org.apache.ibatis.annotations.Select;

/**
 * 数据库连通性测试用（对齐 main.py 的 /api/db-test）：
 * 真的发 SQL 给 MySQL，能返回结果就说明数据源配对了。
 */
public interface CommonMapper {

    @Select("SELECT VERSION()")
    String mysqlVersion();

    @Select("SELECT DATABASE()")
    String currentDatabase();
}

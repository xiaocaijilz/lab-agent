package com.lab.booking.service;

import com.lab.booking.mapper.CommonMapper;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 系统级查询（对齐 main.py 的 /api/db-test）：真的发 SQL 给 MySQL，
 * 能返回结果就说明数据源配对了。
 */
@Service
public class SystemService {

    private final CommonMapper commonMapper;

    public SystemService(CommonMapper commonMapper) {
        this.commonMapper = commonMapper;
    }

    /** 数据库连通性测试结果（无信封，键序与 Python 一致） */
    public Map<String, Object> dbTest() {
        Map<String, Object> map = new LinkedHashMap<>();
        map.put("message", "数据库连接成功");
        map.put("mysql_version", commonMapper.mysqlVersion());
        map.put("current_database", commonMapper.currentDatabase());
        return map;
    }
}

package com.lab.booking.controller;

import com.lab.booking.service.SystemService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;
import io.swagger.v3.oas.annotations.tags.Tag;

/**
 * 系统级接口（对齐 main.py）：三个端点都无信封、无鉴权。
 * /api/health、/api/db-test 在 AuthInterceptor 的排除清单里。
 */
@RestController
@Tag(name = "系统", description = "健康检查/数据库连通性")
public class SystemController {

    private final SystemService systemService;

    public SystemController(SystemService systemService) {
        this.systemService = systemService;
    }

    @GetMapping("/")
    public Map<String, Object> root() {
        return Map.of("message", "智能实验预约系统后端已启动");
    }

    @GetMapping("/api/health")
    public Map<String, Object> health() {
        return Map.of("status", "ok");
    }

    @GetMapping("/api/db-test")
    public Map<String, Object> dbTest() {
        return systemService.dbTest();
    }
}

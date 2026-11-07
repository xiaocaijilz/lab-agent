package com.lab.booking;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

/**
 * 智能实验预约系统后端入口（Spring Boot 3 移植版）。
 *
 * 对应 Python 原版的 backend/app/main.py：接口契约（响应信封、错误文案、
 * 状态码、JWT、数据库、uploads/static 目录）全部 1:1 对齐，前端零改动。
 */
@SpringBootApplication
@EnableScheduling // ⑬ 预约过期定时清理（BookingExpireTask）
public class LabBookingApplication {

    public static void main(String[] args) {
        SpringApplication.run(LabBookingApplication.class, args);
    }
}

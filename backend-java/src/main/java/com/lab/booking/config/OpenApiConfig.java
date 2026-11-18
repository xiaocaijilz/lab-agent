package com.lab.booking.config;

import io.swagger.v3.oas.models.Components;
import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Info;
import io.swagger.v3.oas.models.security.SecurityRequirement;
import io.swagger.v3.oas.models.security.SecurityScheme;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * ⑭ SpringDoc 接口文档：Swagger UI（/swagger-ui.html）+ OpenAPI JSON（/v3/api-docs）。
 *
 * 设计取舍：
 * 1. JWT Bearer 安全方案全局挂——Swagger UI 右上角 Authorize 填
 *    /api/auth/login 拿到的 token 即可直接调受保护接口（不用每次手工粘 header）。
 *    token 存浏览器 localStorage（Swagger UI 官方行为），文档页是开发工具不是
 *    生产面，可接受。
 * 2. 只加这一处配置 + 控制器上的 @Tag/@Operation 注释，不改任何业务逻辑——
 *    文档全量自动生成（路径/参数/校验注解/DTO schema 都从代码来），
 *    注解只补"这一段是干嘛的"。
 * 3. 文档路径不在 /api/** 下，认证拦截器天然放行——但接口本体仍然受
 *    @RequireAdmin/@RequireStudent/JWT 拦截器保护，文档开放 ≠ 接口开放。
 */
@Configuration
public class OpenApiConfig {

    private static final String SCHEME_NAME = "bearerAuth";

    @Bean
    public OpenAPI openAPI() {
        return new OpenAPI()
                .info(new Info()
                        .title("智能实验室预约系统 API")
                        .description("Spring Boot 3.5 业务后端：预约冲突矩阵 / 审核 / 设备报修 / "
                                + "WebSocket 通知 / 看板统计 / AI 会话 trace 下钻。"
                                + "AI 聊天走 /api/chat（SSE 透传 Python 8001）。")
                        .version("1.0.0"))
                .components(new Components().addSecuritySchemes(SCHEME_NAME,
                        new SecurityScheme()
                                .type(SecurityScheme.Type.HTTP)
                                .scheme("bearer")
                                .bearerFormat("JWT")))
                .addSecurityItem(new SecurityRequirement().addList(SCHEME_NAME));
    }
}

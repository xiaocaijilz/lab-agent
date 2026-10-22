package com.lab.booking.config;

import com.lab.booking.handler.AuthInterceptor;
import com.lab.booking.handler.RateLimitInterceptor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.CorsRegistry;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.ResourceHandlerRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

import java.nio.file.Paths;

/**
 * Web 装配，1:1 对齐 main.py：
 *   1. CORS：前端 5173 两个地址白名单 + credentials + 全方法/全头
 *   2. 认证拦截器挂 /api/**，排除四个公开接口（login/register/health/db-test）；
 *      /api/chat 不排除（Python 侧有 get_current_user 鉴权）
 *   3. /uploads/** /static/** 静态映射到 backend 共享目录（无鉴权——<img> 请求
 *      带不上 Authorization 头，和 Python StaticFiles 挂载同一取舍）
 */
@Configuration
public class WebConfig implements WebMvcConfigurer {

    private final AuthInterceptor authInterceptor;
    private final RateLimitInterceptor rateLimitInterceptor;

    @Value("${app.upload-dir}")
    private String uploadDir;

    @Value("${app.static-dir}")
    private String staticDir;

    public WebConfig(AuthInterceptor authInterceptor, RateLimitInterceptor rateLimitInterceptor) {
        this.authInterceptor = authInterceptor;
        this.rateLimitInterceptor = rateLimitInterceptor;
    }

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(authInterceptor)
                .addPathPatterns("/api/**")
                .excludePathPatterns(
                        "/api/auth/login",
                        "/api/auth/register",
                        "/api/health",
                        "/api/db-test");
        // 限流拦截器必须在 auth 之后注册（注册顺序即 preHandle 执行顺序），
        // 保证走到限流检查时 UserContext 已由认证拦截器填好
        registry.addInterceptor(rateLimitInterceptor)
                .addPathPatterns("/api/chat");
    }

    @Override
    public void addCorsMappings(CorsRegistry registry) {
        registry.addMapping("/**")
                .allowedOrigins("http://localhost:5173", "http://127.0.0.1:5173")
                .allowedMethods("*")
                .allowedHeaders("*")
                .allowCredentials(true);
    }

    @Override
    public void addResourceHandlers(ResourceHandlerRegistry registry) {
        // toUri() 生成 file:///D:/.../uploads/（目录存在时自带结尾斜杠）
        registry.addResourceHandler("/uploads/**")
                .addResourceLocations(Paths.get(uploadDir).toUri().toString());
        registry.addResourceHandler("/static/**")
                .addResourceLocations(Paths.get(staticDir).toUri().toString());
    }
}

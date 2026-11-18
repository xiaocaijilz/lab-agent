package com.lab.booking.controller;

import com.lab.booking.common.Result;
import com.lab.booking.dto.request.LoginRequest;
import com.lab.booking.dto.request.RegisterRequest;
import com.lab.booking.dto.response.LoginOut;
import com.lab.booking.dto.response.UserOut;
import com.lab.booking.service.AuthService;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import io.swagger.v3.oas.annotations.tags.Tag;

/**
 * 认证接口（对齐 api/auth.py）：login / register 都在拦截器排除清单里，无需登录。
 */
@RestController
@RequestMapping("/api/auth")
@Tag(name = "认证", description = "登录/注册/退出")
public class AuthController {

    private final AuthService authService;

    public AuthController(AuthService authService) {
        this.authService = authService;
    }

    /** 登录：成功返回 token + 用户信息（注册不签发 token，注册完前端自己再调登录） */
    @PostMapping("/login")
    public Result<LoginOut> login(@Valid @RequestBody LoginRequest data) {
        return authService.login(data);
    }

    /** 学生自助注册：一律 student 角色 */
    @PostMapping("/register")
    public Result<UserOut> register(@Valid @RequestBody RegisterRequest data) {
        return authService.register(data);
    }

    /**
     * 退出登录：把该 token 的 jti 写进 Redis 黑名单（TTL=剩余有效期），
     * 旧 token 即刻失效。在拦截器范围内（需要登录态），拦截器已验证 token，
     * 这里原样把 Authorization 头转给 service 抠 jti。
     */
    @PostMapping("/logout")
    public Result<Void> logout(@RequestHeader(value = "Authorization", required = false) String authorization) {
        return authService.logout(authorization);
    }
}

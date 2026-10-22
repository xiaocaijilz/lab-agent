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
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 认证接口（对齐 api/auth.py）：login / register 都在拦截器排除清单里，无需登录。
 */
@RestController
@RequestMapping("/api/auth")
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
}

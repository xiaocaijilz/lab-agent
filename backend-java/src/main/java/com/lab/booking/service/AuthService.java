package com.lab.booking.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.lab.booking.common.BusinessException;
import com.lab.booking.common.Result;
import com.lab.booking.common.TokenBlacklist;
import com.lab.booking.dto.request.LoginRequest;
import com.lab.booking.dto.request.RegisterRequest;
import com.lab.booking.dto.response.LoginOut;
import com.lab.booking.dto.response.UserOut;
import com.lab.booking.entity.User;
import com.lab.booking.mapper.UserMapper;
import com.lab.booking.util.JwtUtil;
import com.lab.booking.util.PasswordUtil;
import io.jsonwebtoken.Claims;
import org.springframework.stereotype.Service;

/**
 * 认证业务逻辑，1:1 对齐 services/auth.py 的 login/register（错误文案逐字一致）。
 */
@Service
public class AuthService {

    private final UserMapper userMapper;
    private final PasswordUtil passwordUtil;
    private final JwtUtil jwtUtil;
    private final TokenBlacklist tokenBlacklist;

    public AuthService(UserMapper userMapper, PasswordUtil passwordUtil, JwtUtil jwtUtil,
                       TokenBlacklist tokenBlacklist) {
        this.userMapper = userMapper;
        this.passwordUtil = passwordUtil;
        this.jwtUtil = jwtUtil;
        this.tokenBlacklist = tokenBlacklist;
    }

    public Result<LoginOut> login(LoginRequest data) {
        // 1. 按账号查用户。密码不能直接查——库里存的是哈希
        User user = userMapper.selectOne(new LambdaQueryWrapper<User>()
                .eq(User::getAccount, data.account()));

        // 2. 账号不存在、密码不对，返回同一个提示（不区分，防止撞库试探）
        if (user == null || !passwordUtil.matches(data.password(), user.getPassword())) {
            throw new BusinessException(401, "账号或密码错误");
        }

        // 3. 状态检查：被禁用的账号，密码正确也不让登录
        if (user.getStatus() != null && user.getStatus() == 0) {
            throw new BusinessException(403, "账号已被禁用，请联系管理员");
        }

        // 4. 全对上：签发 token + 安全版用户信息
        String token = jwtUtil.createToken(user.getId(), user.getRole());
        return Result.success(new LoginOut(token, toOut(user)));
    }

    public Result<UserOut> register(RegisterRequest data) {
        // 1. 查重：account / email / phone 都有唯一约束，不先查会撞唯一索引变 500
        if (userMapper.selectCount(new LambdaQueryWrapper<User>()
                .eq(User::getAccount, data.account())) > 0) {
            throw new BusinessException(400, "该账号已被注册");
        }
        if (data.email() != null) {
            if (userMapper.selectCount(new LambdaQueryWrapper<User>()
                    .eq(User::getEmail, data.email())) > 0) {
                throw new BusinessException(400, "该邮箱已被其他账号使用");
            }
        }
        if (data.phone() != null) {
            if (userMapper.selectCount(new LambdaQueryWrapper<User>()
                    .eq(User::getPhone, data.phone())) > 0) {
                throw new BusinessException(400, "该手机号已被其他账号使用");
            }
        }

        // 2. 明文密码绝不入库：哈希后再存。role 一律 student（注册不开放 role），
        //    status 走模型默认 1=正常（插入时显式置 1，对齐 User 模型 default=1）
        User user = new User();
        user.setAccount(data.account());
        user.setPassword(passwordUtil.hash(data.password()));
        user.setName(data.name());
        user.setRole("student");
        user.setEmail(data.email());
        user.setPhone(data.phone());
        user.setStatus(1);
        userMapper.insert(user);

        // 3. 返回安全版用户信息（注册不发 token：前端注册成功后自己再调登录接口）
        return Result.success(toOut(user));
    }

    /**
     * 退出登录：把当前 token 的 jti 写进 Redis 黑名单，TTL = 剩余有效期，
     * 之后旧 token 再访问任何接口都会被拦截器 401 挡下（服务端主动吊销）。
     * 黑名单写入失败也返回成功（fail-open，见 TokenBlacklist）——退出动作
     * 本身绝不能因为 Redis 挂了而失败。
     */
    public Result<Void> logout(String authorization) {
        // Authorization 头一定在（拦截器已验过），这里只抠 token 里的 jti 和剩余有效期
        Claims claims = jwtUtil.parse(authorization.substring(7));
        long ttlMillis = claims.getExpiration().getTime() - System.currentTimeMillis();
        tokenBlacklist.add(claims.getId(), ttlMillis);
        return Result.success();
    }

    static UserOut toOut(User user) {
        return new UserOut(user.getId(), user.getAccount(), user.getName(), user.getRole(),
                user.getEmail(), user.getPhone(), user.getAvatar(), user.getStatus(), user.getCreateTime());
    }
}

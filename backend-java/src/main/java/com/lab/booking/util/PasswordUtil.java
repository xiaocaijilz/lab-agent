package com.lab.booking.util;

import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.stereotype.Component;

/**
 * 密码哈希工具，1:1 对齐 Python 的 app/utils/password.py（bcrypt，12 轮）。
 * Spring 的 matches 兼容库里已有的 $2b$12$ 哈希；新哈希是 $2a$12$ 前缀，
 * Python bcrypt 同样验证得过——登录态与密码体系无缝过渡。
 */
@Component
public class PasswordUtil {

    private final BCryptPasswordEncoder encoder = new BCryptPasswordEncoder(12);

    public String hash(String rawPassword) {
        return encoder.encode(rawPassword);
    }

    public boolean matches(String rawPassword, String hashed) {
        return encoder.matches(rawPassword, hashed);
    }
}

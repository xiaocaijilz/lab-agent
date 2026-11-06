package com.lab.booking.util;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import javax.crypto.SecretKey;
import java.nio.charset.StandardCharsets;
import java.util.Date;
import java.util.UUID;

/**
 * JWT 工具，1:1 对齐 Python 的 app/utils/jwt.py（HS256、同一把 SECRET_KEY、
 * sub=字符串 id、role、720 分钟）。与 PyJWT 双向互认：Python 签发的旧 token
 * 在这里验得过，这里签发的新 token 过 8001 端 PyJWT 也验得过。
 */
@Component
public class JwtUtil {

    private final SecretKey key;
    private final long expireMinutes;

    public JwtUtil(@Value("${app.jwt.secret}") String secret,
                   @Value("${app.jwt.expire-minutes}") long expireMinutes) {
        // 64 个 ASCII 字符 = 512 bit，满足 HS256 对密钥 >= 256 bit 的要求
        this.key = Keys.hmacShaKeyFor(secret.getBytes(StandardCharsets.UTF_8));
        this.expireMinutes = expireMinutes;
    }

    /**
     * 签发 token（登录成功时用）。sub 必须是字符串 id（PyJWT 侧 int(payload["sub"]) 可回读）。
     * 附带随机 jti：退出登录时把它写进 Redis 黑名单，实现"即时吊销"（见 TokenBlacklist）。
     * Python 侧 PyJWT 验证时忽略多余 claim，不影响 8001 转发互认。
     */
    public String createToken(Long userId, String role) {
        return Jwts.builder()
                .subject(String.valueOf(userId))
                .claim("role", role)
                .id(UUID.randomUUID().toString())
                .issuedAt(new Date())
                .expiration(new Date(System.currentTimeMillis() + expireMinutes * 60_000))
                // 必须显式 HS256：不写的话 jjwt 会按密钥长度自动选 HS512（64 字节密钥），
                // 而 8001 的 PyJWT 只认 algorithms=["HS256"]，chat 转发会被 401 挡下
                .signWith(key, Jwts.SIG.HS256)
                .compact();
    }

    /**
     * 解析并验签。过期抛 ExpiredJwtException、签名/格式错抛 JwtException/IllegalArgumentException，
     * 由 AuthInterceptor 分流成 401 的三种文案（对齐 dependencies/auth.py）。
     */
    public Claims parse(String token) {
        return Jwts.parser().verifyWith(key).build().parseSignedClaims(token).getPayload();
    }
}

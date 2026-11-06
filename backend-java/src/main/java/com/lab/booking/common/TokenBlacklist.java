package com.lab.booking.common;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;

import java.time.Duration;

/**
 * JWT 黑名单（全栈补强 ②）：退出登录后把该 token 的 jti 写进 Redis
 * {@code auth:blacklist:{jti}}，TTL = token 剩余有效期（token 自然过期时
 * 黑名单条目也同时被 Redis 回收，不堆积垃圾 key）。AuthInterceptor 每个
 * 认证请求多查一次：命中直接 401。
 *
 * 为什么无状态的 JWT 还需要黑名单：JWT 一经签发服务端无法主动吊销，
 * 退出登录只是删了前端 localStorage，token 本身仍有效到自然过期（720 分钟）。
 * 黑名单用"每次认证多查一次 Redis"的小代价，换"退出即时生效"。
 *
 * fail-open 取舍（黑名单是安全增强，绝不能把登录/全站搞挂）：
 *   - 写失败（退出时 Redis 挂）：不写黑名单、退出照常成功——代价只是这条
 *     token 仍有效到自然过期（即改造前的行为），可接受；
 *   - 查失败（请求时 Redis 挂）：按"不在黑名单"放行——宁可放过一条已退出的
 *     token，也不能因为 Redis 故障把全站请求挡在登录页外。
 * 两个方向都走 RedisBreaker：Redis 不可达时连命令都不发，不白付 2s 超时。
 */
@Component
public class TokenBlacklist {

    private static final Logger log = LoggerFactory.getLogger(TokenBlacklist.class);

    private static final String KEY_PREFIX = "auth:blacklist:";

    private final StringRedisTemplate redis;
    private final RedisBreaker breaker;

    public TokenBlacklist(StringRedisTemplate redis, RedisBreaker breaker) {
        this.redis = redis;
        this.breaker = breaker;
    }

    /**
     * 退出登录：把 jti 拉黑，TTL = 剩余有效期（到期条目自动回收）。
     * jti 为空（Python 签发/改造前签发的旧 token 没有 jti）或 ttlMillis <= 0
     * （token 已近过期）时不写——没有可拉的 jti，黑名单无从谈起。
     */
    public void add(String jti, long ttlMillis) {
        if (jti == null || ttlMillis <= 0) {
            return;
        }
        if (!breaker.allow()) {
            log.warn("Redis 熔断中，黑名单未写入（fail-open：该 token 仍有效到自然过期）");
            return;
        }
        try {
            redis.opsForValue().set(KEY_PREFIX + jti, "1", Duration.ofMillis(ttlMillis));
            breaker.recordSuccess();
        } catch (Exception e) {
            breaker.recordFailure();
            log.warn("写黑名单 {} 失败（fail-open：该 token 仍有效到自然过期）：{}",
                    jti, e.getMessage());
        }
    }

    /**
     * 认证时查询：true = 已拉黑（拦截器拒 401）。Redis 不可达按 false 处理
     * （fail-open 放行）；jti 为空（旧 token）直接 false——没有 jti 可查，
     * 兼容改造前签发、仍在有效期内的存量 token，不强制全员重新登录。
     */
    public boolean contains(String jti) {
        if (jti == null || !breaker.allow()) {
            return false;
        }
        try {
            boolean hit = redis.opsForValue().get(KEY_PREFIX + jti) != null;
            breaker.recordSuccess();
            return hit;
        } catch (Exception e) {
            breaker.recordFailure();
            log.warn("查黑名单失败（fail-open，本次放行）：{}", e.getMessage());
            return false;
        }
    }
}

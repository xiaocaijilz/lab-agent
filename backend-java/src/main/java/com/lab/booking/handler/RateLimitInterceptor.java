package com.lab.booking.handler;

import com.lab.booking.entity.User;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.http.HttpMethod;
import org.springframework.stereotype.Component;
import org.springframework.web.method.HandlerMethod;
import org.springframework.web.servlet.HandlerInterceptor;

/**
 * /api/chat 限流拦截器（只挂在 WebConfig 的 /api/chat 路径上）。
 * 注册顺序在 AuthInterceptor 之后：走到这里必然已通过认证（除 OPTIONS 预检），
 * UserContext 里就是刚查库出来的 User（role 以库为准，管理员豁免即时生效）。
 * 超限抛 BusinessException(429)，由 DispatcherServlet 交给 GlobalExceptionHandler
 * 渲染成统一信封——与 AuthInterceptor 的 401/403 同一条异常解析链（其类注释已明示）。
 */
@Component
public class RateLimitInterceptor implements HandlerInterceptor {

    private final ChatRateLimiter rateLimiter;

    public RateLimitInterceptor(ChatRateLimiter rateLimiter) {
        this.rateLimiter = rateLimiter;
    }

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        // CORS 预检：AuthInterceptor 对它直接放行、不设 UserContext，这里同步跳过
        if (HttpMethod.OPTIONS.matches(request.getMethod())) {
            return true;
        }
        // 非控制器请求（静态资源等）不做限流
        if (!(handler instanceof HandlerMethod)) {
            return true;
        }
        User user = UserContext.get();
        // 防御性兜底：正常流（认证先执行）不会为 null，但绝不 NPE
        if (user == null) {
            return true;
        }
        rateLimiter.checkAllow(user.getId(), "admin".equals(user.getRole()));
        return true;
    }
}

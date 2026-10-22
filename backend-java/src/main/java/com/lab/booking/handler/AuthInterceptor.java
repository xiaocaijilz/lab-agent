package com.lab.booking.handler;

import com.lab.booking.common.BusinessException;
import com.lab.booking.entity.User;
import com.lab.booking.mapper.UserMapper;
import com.lab.booking.util.JwtUtil;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.ExpiredJwtException;
import io.jsonwebtoken.JwtException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.http.HttpMethod;
import org.springframework.stereotype.Component;
import org.springframework.web.method.HandlerMethod;
import org.springframework.web.servlet.HandlerInterceptor;

/**
 * 认证拦截器，1:1 对齐 app/dependencies/auth.py 的 get_current_user + require_admin：
 *   抠 Authorization: Bearer <token> → 验签解析 → 按 sub 查库还原用户（每个请求新鲜查库，
 *   role 以库为准）→ 放进 UserContext → @RequireAdmin 检查。
 * 401 三种文案 / 403 文案逐字对齐 Python；BusinessException 由 DispatcherServlet 交给
 * GlobalExceptionHandler 渲染成 envelope（Spring 6 对拦截器异常同样走异常解析链）。
 */
@Component
public class AuthInterceptor implements HandlerInterceptor {

    private final JwtUtil jwtUtil;
    private final UserMapper userMapper;

    public AuthInterceptor(JwtUtil jwtUtil, UserMapper userMapper) {
        this.jwtUtil = jwtUtil;
        this.userMapper = userMapper;
    }

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        // CORS 预检放行（不带 Authorization，且不在拦截范围内处理）
        if (HttpMethod.OPTIONS.matches(request.getMethod())) {
            return true;
        }
        // 静态资源等非控制器请求不做认证
        if (!(handler instanceof HandlerMethod handlerMethod)) {
            return true;
        }

        String auth = request.getHeader("Authorization");
        if (auth == null || !auth.startsWith("Bearer ")) {
            throw new BusinessException(401, "未登录，请先登录");
        }

        Claims claims;
        try {
            claims = jwtUtil.parse(auth.substring(7));
        } catch (ExpiredJwtException e) {
            throw new BusinessException(401, "登录已过期，请重新登录");
        } catch (JwtException | IllegalArgumentException e) {
            throw new BusinessException(401, "登录凭证无效");
        }

        User user = userMapper.selectById(Long.parseLong(claims.getSubject()));
        if (user == null) {
            // token 还有效但用户已被删除
            throw new BusinessException(401, "用户不存在");
        }
        UserContext.set(user);

        if (hasRequireAdmin(handlerMethod) && !"admin".equals(user.getRole())) {
            throw new BusinessException(403, "仅管理员可操作");
        }
        return true;
    }

    @Override
    public void afterCompletion(HttpServletRequest request, HttpServletResponse response,
                                Object handler, Exception ex) {
        // 线程池复用线程，必须清理，否则上一个请求的用户会串到下一个请求
        UserContext.clear();
    }

    /** 方法级注解优先，类级兜底（对应 Python 挂 Depends(require_admin) 的位置） */
    private boolean hasRequireAdmin(HandlerMethod handlerMethod) {
        RequireAdmin onMethod = handlerMethod.getMethodAnnotation(RequireAdmin.class);
        if (onMethod != null) {
            return true;
        }
        return handlerMethod.getBeanType().isAnnotationPresent(RequireAdmin.class);
    }
}

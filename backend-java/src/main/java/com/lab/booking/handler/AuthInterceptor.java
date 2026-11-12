package com.lab.booking.handler;

import com.lab.booking.common.BusinessException;
import com.lab.booking.common.TokenBlacklist;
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
 *   抠 Authorization: Bearer <token> → 验签解析 → 黑名单检查 → 按 sub 查库还原用户
 *   （每个请求新鲜查库，role/status 以库为准）→ 状态检查（禁用账号旧 token 立即
 *   失效，不用等自然过期）→ @RequireAdmin 检查 → 放进 UserContext（含 IP）。
 * 401 三种文案 / 403 文案逐字对齐 Python；BusinessException 由 DispatcherServlet 交给
 * GlobalExceptionHandler 渲染成 envelope（Spring 6 对拦截器异常同样走异常解析链）。
 * UserContext.set 必须在所有 401/403 抛出点之后：preHandle 抛异常时 afterCompletion
 * 不执行，提前 set 会把 ThreadLocal 泄漏给线程池复用的下一个请求。
 */
@Component
public class AuthInterceptor implements HandlerInterceptor {

    private final JwtUtil jwtUtil;
    private final UserMapper userMapper;
    private final TokenBlacklist tokenBlacklist;

    public AuthInterceptor(JwtUtil jwtUtil, UserMapper userMapper, TokenBlacklist tokenBlacklist) {
        this.jwtUtil = jwtUtil;
        this.userMapper = userMapper;
        this.tokenBlacklist = tokenBlacklist;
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

        // 黑名单检查：退出登录时 jti 被拉黑，旧 token 即刻失效（含被窃 token 的
        // 主动吊销场景）。Redis 不可用时 fail-open 放行（见 TokenBlacklist 注释）
        if (tokenBlacklist.contains(claims.getId())) {
            throw new BusinessException(401, "登录已失效，请重新登录");
        }

        User user = userMapper.selectById(Long.parseLong(claims.getSubject()));
        if (user == null) {
            // token 还有效但用户已被删除
            throw new BusinessException(401, "用户不存在");
        }

        // 状态检查：管理员禁用账号后，旧 token 立即失效（文案和登录接口一致）。
        // 每个请求新鲜查库，禁用即时生效，不用等 token 自然过期
        if (user.getStatus() != null && user.getStatus() == 0) {
            throw new BusinessException(403, "账号已被禁用，请联系管理员");
        }

        if (hasRequireAdmin(handlerMethod) && !"admin".equals(user.getRole())) {
            throw new BusinessException(403, "仅管理员可操作");
        }

        // ㉓ 学生专属接口（通知信箱）：管理员没有订阅语义，403 直接划清边界
        if (hasRequireStudent(handlerMethod) && !"student".equals(user.getRole())) {
            throw new BusinessException(403, "仅学生可操作");
        }

        // 上面的 401/403 都发生在 set 之前：抛异常时 afterCompletion 不执行，
        // 不会把上一个请求的用户/IP 泄漏给线程池复用的下一个请求
        UserContext.set(user);
        // 部署在反向代理后需改读 X-Forwarded-For；当前本地直连，remoteAddr 够用
        UserContext.setIp(request.getRemoteAddr());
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

    /** ㉓ 学生专属接口判定，规则与 hasRequireAdmin 一致（方法级优先、类级兜底） */
    private boolean hasRequireStudent(HandlerMethod handlerMethod) {
        RequireStudent onMethod = handlerMethod.getMethodAnnotation(RequireStudent.class);
        if (onMethod != null) {
            return true;
        }
        return handlerMethod.getBeanType().isAnnotationPresent(RequireStudent.class);
    }
}

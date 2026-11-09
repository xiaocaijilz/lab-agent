package com.lab.booking.ws;

import com.lab.booking.common.TokenBlacklist;
import com.lab.booking.entity.User;
import com.lab.booking.mapper.UserMapper;
import com.lab.booking.util.JwtUtil;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.ExpiredJwtException;
import io.jsonwebtoken.JwtException;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.server.ServerHttpRequest;
import org.springframework.http.server.ServerHttpResponse;
import org.springframework.http.server.ServletServerHttpResponse;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.WebSocketHandler;
import org.springframework.web.socket.server.HandshakeInterceptor;
import org.springframework.web.util.UriComponentsBuilder;

import java.util.Map;

/**
 * ⑲ WebSocket 握手认证（token 校验）。
 *
 * 为什么认证不在 AuthInterceptor 里做：MVC 拦截器只挂 /api/**，WS 握手不走
 * DispatcherServlet 的 HandlerMapping 链（它注册在 WebSocketHandlerRegistry，
 * 有自己的 handshake 链），所以 /ws/** 必须自带认证——这里就是 WS 自己的
 * "get_current_user"。
 *
 * 为什么 token 走 query 参数而不是 Authorization 头：浏览器的 WebSocket API
 * 不允许自定义请求头（new WebSocket(url) 只能带子协议），token 只能放 URL。
 * 取舍：token 会出现在 nginx access log 里——生产上更稳的姿势是握手后首帧
 * 带 token、服务端先匿名挂起再验，或 subprotocol 传 token；教学项目接受
 * query 参数方案，并在前端用完即连、退出即断控制暴露面。
 *
 * 校验链路与 AuthInterceptor 1:1 对齐：验签解析 → 黑名单检查（退出登录后
 * 旧 token 即时失效，连不上新连接）→ 按 sub 新鲜查库（用户被删/被禁用即时
 * 生效）→ 通过则把 userId/userName 塞进 session attributes，供 handler 建映射。
 * 任何一步失败：HTTP 401 拒绝握手（浏览器表现为连接建立失败 → 前端走重连
 * 退避，token 失效时重连几次后放弃，不会死循环）。
 */
@Component
public class WsHandshakeInterceptor implements HandshakeInterceptor {

    private static final Logger log = LoggerFactory.getLogger(WsHandshakeInterceptor.class);

    private final JwtUtil jwtUtil;
    private final UserMapper userMapper;
    private final TokenBlacklist tokenBlacklist;

    public WsHandshakeInterceptor(JwtUtil jwtUtil, UserMapper userMapper, TokenBlacklist tokenBlacklist) {
        this.jwtUtil = jwtUtil;
        this.userMapper = userMapper;
        this.tokenBlacklist = tokenBlacklist;
    }

    @Override
    public boolean beforeHandshake(ServerHttpRequest request, ServerHttpResponse response,
                                   WebSocketHandler wsHandler, Map<String, Object> attributes) {
        // 握手是 GET /ws/notify?token=xxx：从 query 里抠 token
        String token = UriComponentsBuilder.fromUri(request.getURI())
                .build().getQueryParams().getFirst("token");
        if (token == null || token.isBlank()) {
            log.warn("WS 握手拒绝: 未携带 token ({} {})", request.getMethod(), request.getURI().getPath());
            return reject(response);
        }

        Claims claims;
        try {
            claims = jwtUtil.parse(token);
        } catch (ExpiredJwtException e) {
            log.warn("WS 握手拒绝: token 已过期");
            return reject(response);
        } catch (JwtException | IllegalArgumentException e) {
            log.warn("WS 握手拒绝: token 无效");
            return reject(response);
        }

        if (tokenBlacklist.contains(claims.getId())) {
            log.warn("WS 握手拒绝: token 已登出（黑名单命中）");
            return reject(response);
        }

        User user = userMapper.selectById(Long.parseLong(claims.getSubject()));
        if (user == null) {
            log.warn("WS 握手拒绝: 用户不存在 (sub={})", claims.getSubject());
            return reject(response);
        }
        if (user.getStatus() != null && user.getStatus() == 0) {
            log.warn("WS 握手拒绝: 账号已被禁用 (userId={})", user.getId());
            return reject(response);
        }

        attributes.put(NotifyWebSocketHandler.ATTR_USER_ID, user.getId());
        attributes.put(NotifyWebSocketHandler.ATTR_USER_NAME, user.getName());
        return true;
    }

    @Override
    public void afterHandshake(ServerHttpRequest request, ServerHttpResponse response,
                               WebSocketHandler wsHandler, Exception exception) {
        // 无后置动作
    }

    /** 拒绝握手：401 + false。前端表现为连接秒断，重连退避逻辑据此收敛。
     *  注意 Servlet 容器下 ServerHttpResponse 是 ServletServerHttpResponse——
     *  它不是 HttpServletResponse（只是包一层），要 getServletResponse() 拿
     *  到被包的那个才能真正写状态码（直接 instanceof HttpServletResponse
     *  永远不成立，401 写不出去，响应会静默 200）。 */
    private boolean reject(ServerHttpResponse response) {
        if (response instanceof ServletServerHttpResponse servletResponse) {
            servletResponse.getServletResponse().setStatus(HttpServletResponse.SC_UNAUTHORIZED);
        }
        return false;
    }
}

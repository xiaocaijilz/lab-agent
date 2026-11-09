package com.lab.booking.ws;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.socket.config.annotation.EnableWebSocket;
import org.springframework.web.socket.config.annotation.WebSocketConfigurer;
import org.springframework.web.socket.config.annotation.WebSocketHandlerRegistry;
import org.springframework.web.socket.server.standard.ServletServerContainerFactoryBean;

/**
 * ⑲ WebSocket 装配：/ws/notify = 审核通知推送通道（学生登录即连）。
 *
 * 不引入 STOMP 的取舍见 NotifyWebSocketHandler 类注释；路径刻意独立于 /api/**
 * ——WS 握手不走 MVC 拦截器链，认证在 WsHandshakeInterceptor 里做。
 *
 * 跨域白名单与 WebConfig 的 CORS 一致（前端 5173 两个地址）：开发期浏览器
 * 连 ws://localhost:5173/ws/notify，由 vite 代理转发到 8000——从 Spring 视角
 * 握手请求的 Origin 是 5173，默认"同源才放行"的 WS 策略会直接拒掉，必须
 * 显式声明 allowedOrigins（changeOrigin 只改 Host 不改 Origin）。
 */
@Configuration
@EnableWebSocket
public class WebSocketConfig implements WebSocketConfigurer {

    private final NotifyWebSocketHandler handler;
    private final WsHandshakeInterceptor handshakeInterceptor;

    public WebSocketConfig(NotifyWebSocketHandler handler, WsHandshakeInterceptor handshakeInterceptor) {
        this.handler = handler;
        this.handshakeInterceptor = handshakeInterceptor;
    }

    @Override
    public void registerWebSocketHandlers(WebSocketHandlerRegistry registry) {
        registry.addHandler(handler, "/ws/notify")
                .addInterceptors(handshakeInterceptor)
                .setAllowedOrigins("http://localhost:5173", "http://127.0.0.1:5173");
    }

    /**
     * 服务端空闲超时 70s：客户端每 25s 心跳，正常连接永远够不到这个阈值；
     * 客户端崩溃/断网（发不出 close 帧）时，映射表里的死连接 70s 内被容器
     * 回收（触发 close 回调清理映射）。浏览器协议层 ping/pong 帧算不算
     * "活动"由容器实现决定（Tomcat 默认不算），所以保活必须靠应用层文本
     * 心跳——这也是前端 ws.js 每 25s 发 ping 的原因。
     */
    @Bean
    public ServletServerContainerFactoryBean webSocketContainer() {
        ServletServerContainerFactoryBean container = new ServletServerContainerFactoryBean();
        container.setMaxSessionIdleTimeout(70_000L);
        return container;
    }
}

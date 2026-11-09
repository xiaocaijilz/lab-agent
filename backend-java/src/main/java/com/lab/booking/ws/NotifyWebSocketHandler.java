package com.lab.booking.ws;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketSession;
import org.springframework.web.socket.handler.TextWebSocketHandler;

import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

/**
 * ⑲ WebSocket 审核通知处理器（Spring 原生 WebSocket，不上 STOMP）。
 *
 * 选型理由（对应计划文档 ⑲ 节的"选型对比是本题的精华"）：
 *   看板用轮询（简单低频、天然聚合）、chat 用 SSE（单向流式打字机）、
 *   通知用 WS（双向、<1s 到达）。本场景是"服务端主动定向推给一个人"，
 *   用 userId → Session 映射表（ConcurrentHashMap）就能直接送达，不需要
 *   STOMP 的 topic/queue 订阅语义——单用户定向推送硬套消息队列协议反而是
 *   过度设计。映射表同时是"多端同时在线"（同一学生多个标签页）的天然支持：
 *   一个 userId 挂一个 Set，推送时逐条遍历。
 *
 * 心跳：客户端每 25s 发 {"type":"ping"}，这里回 {"type":"pong"}。协议层
 * ping/pong 帧被浏览器自动应答、JS 拿不到，所以保活必须走应用层文本消息——
 * 没有流量的话中间代理（nginx 等）默认 60s 左右就会掐掉空闲连接。
 * 配合 WebSocketConfig 里 ServletServerContainerFactoryBean 的
 * maxSessionIdleTimeout：服务端 70s 收不到任何消息就当死连接回收，客户端
 * 崩溃（发不出 close 帧）也不会在映射表里永久泄漏。
 *
 * 线程安全：映射表 ConcurrentHashMap + newKeySet；sendMessage 不是线程安全的
 * （并发推送会帧交错），统一 synchronized(session) 串行化——注册表存的是
 * 容器回调传进来的原始 session 对象，生命周期回调（closed/transportError）
 * 与推送拿到的是同一个引用，按引用删除才删得掉（包装成 decorator 会因
 * 引用不同导致 close 清理失效、映射表泄漏）。
 * 单条发送失败（连接刚断还没走到 close 回调）try/catch 兜住并主动关闭，
 * 绝不让一条坏连接拖垮对其他连接的推送，也不让异常冒泡到调用方
 * （调用方是审核接口的落库后置逻辑，推送失败不能影响审核结果）。
 */
@Component
public class NotifyWebSocketHandler extends TextWebSocketHandler {

    private static final Logger log = LoggerFactory.getLogger(NotifyWebSocketHandler.class);

    /** 握手时由 WsHandshakeInterceptor 塞进 session attributes 的键 */
    public static final String ATTR_USER_ID = "userId";
    public static final String ATTR_USER_NAME = "userName";

    /** 连接映射：userId → 该用户的所有存活连接（多标签页 = 多个 session） */
    private final Map<Long, Set<WebSocketSession>> sessions = new ConcurrentHashMap<>();

    private final ObjectMapper objectMapper = new ObjectMapper();

    @Override
    public void afterConnectionEstablished(WebSocketSession session) throws Exception {
        Long userId = (Long) session.getAttributes().get(ATTR_USER_ID);
        String userName = (String) session.getAttributes().get(ATTR_USER_NAME);
        // 握手拦截器保证 userId 一定在（没通过认证的连接到不了这里），防御性判空
        if (userId == null) {
            session.close(CloseStatus.POLICY_VIOLATION);
            return;
        }
        sessions.computeIfAbsent(userId, k -> ConcurrentHashMap.newKeySet()).add(session);
        log.info("WebSocket 连接建立: userId={}({}), 当前连接数={}", userId, userName, sessions.size());
        // 连接确认帧：客户端用它区分"握手成功"和"建连后立刻被拒"（重连退避的判定依据）
        sendJson(session, Map.of("type", "connected", "message", "连接成功，审核结果将实时推送"));
    }

    @Override
    protected void handleTextMessage(WebSocketSession session, TextMessage message) throws Exception {
        // 只处理心跳 ping；其余消息类型记日志忽略（本通道是单向推送通道）
        try {
            JsonNode node = objectMapper.readTree(message.getPayload());
            if ("ping".equals(node.path("type").asText())) {
                sendJson(session, Map.of("type", "pong"));
            } else {
                log.debug("忽略未知 WS 消息: {}", message.getPayload());
            }
        } catch (Exception e) {
            log.debug("忽略无法解析的 WS 消息: {}", message.getPayload());
        }
    }

    @Override
    public void afterConnectionClosed(WebSocketSession session, CloseStatus status) {
        removeSession(session);
        log.info("WebSocket 连接关闭: code={}({}), 当前连接数={}", status.getCode(), status.getReason(), sessions.size());
    }

    @Override
    public void handleTransportError(WebSocketSession session, Throwable exception) {
        // 网络异常（客户端突然断网等）：同样走清理，防止映射表残留半死连接
        removeSession(session);
        log.warn("WebSocket 传输异常，连接已移除: {}", exception.getMessage());
    }

    private void removeSession(WebSocketSession session) {
        Long userId = (Long) session.getAttributes().get(ATTR_USER_ID);
        if (userId == null) {
            return;
        }
        Set<WebSocketSession> set = sessions.get(userId);
        if (set == null) {
            return;
        }
        set.remove(session);
        // 空集合顺手清掉，防止"登录/退出反复横跳"的 userId 在表里堆积
        if (set.isEmpty()) {
            sessions.remove(userId, set);
        }
    }

    /**
     * 定向推送：查映射表，给该用户的每条存活连接各发一份 JSON。
     * 逐条 try/catch——某一条连接刚断（close 回调还没走到）不影响其余连接。
     *
     * @return 实际送达的连接数（供日志/观测用；0 表示学生当前不在线，属正常情况）
     */
    public int pushToUser(Long userId, Map<String, Object> payload) {
        Set<WebSocketSession> set = sessions.get(userId);
        if (set == null || set.isEmpty()) {
            log.debug("推送跳过: userId={} 当前无在线连接", userId);
            return 0;
        }
        String json;
        try {
            json = objectMapper.writeValueAsString(payload);
        } catch (Exception e) {
            log.error("推送消息序列化失败: {}", e.getMessage());
            return 0;
        }
        int delivered = 0;
        for (WebSocketSession session : set) {
            try {
                if (session.isOpen()) {
                    synchronized (session) {
                        session.sendMessage(new TextMessage(json));
                    }
                    delivered++;
                }
            } catch (Exception e) {
                // 发送失败 = 连接实际已死，主动关掉等 close 回调清理
                log.warn("推送失败，关闭半死连接: {}", e.getMessage());
                try {
                    session.close(CloseStatus.SESSION_NOT_RELIABLE);
                } catch (Exception ignored) {
                }
            }
        }
        if (delivered > 0) {
            log.info("审核通知已推送: userId={}, 送达 {} 条连接, 内容: {}", userId, delivered, json);
        }
        return delivered;
    }

    /** 当前在线连接总数（观测用） */
    public int connectedCount() {
        return sessions.values().stream().mapToInt(Set::size).sum();
    }

    private void sendJson(WebSocketSession session, Map<String, Object> payload) throws Exception {
        synchronized (session) {
            session.sendMessage(new TextMessage(objectMapper.writeValueAsString(payload)));
        }
    }
}

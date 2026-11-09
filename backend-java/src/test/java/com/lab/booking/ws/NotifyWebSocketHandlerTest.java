package com.lab.booking.ws;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketSession;

import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * ⑲ 通知通道白盒单测：纯 Mockito 打桩 WebSocketSession，不起 Spring 容器。
 *
 * 测四件事：
 *   1. 建连/断连的映射表登记与清理（含"容器回调传原始 session、按引用删得掉"）；
 *   2. 心跳 ping → pong；
 *   3. 定向推送：只送目标 userId、送达数统计、坏连接不拖垮好连接、异常不外抛；
 *   4. 推送失败（sendMessage 抛异常）时主动关闭半死连接，且不向上抛。
 */
class NotifyWebSocketHandlerTest {

    private static final ObjectMapper MAPPER = new ObjectMapper();
    private static final long USER_ID = 7L;

    private NotifyWebSocketHandler handler;

    /** 造一个已认证的 session mock：attributes 带 userId/userName（握手拦截器塞的） */
    private static WebSocketSession sessionMock() {
        WebSocketSession session = mock(WebSocketSession.class);
        Map<String, Object> attributes = new HashMap<>();
        attributes.put(NotifyWebSocketHandler.ATTR_USER_ID, USER_ID);
        attributes.put(NotifyWebSocketHandler.ATTR_USER_NAME, "测试学生");
        when(session.getAttributes()).thenReturn(attributes);
        lenient().when(session.isOpen()).thenReturn(true);
        return session;
    }

    @BeforeEach
    void setUp() {
        handler = new NotifyWebSocketHandler();
    }

    @Test
    @DisplayName("建连：登记进映射表 + 回 connected 确认帧")
    void establishRegistersAndSendsAck() throws Exception {
        WebSocketSession session = sessionMock();
        handler.afterConnectionEstablished(session);
        assertThat(handler.connectedCount()).isEqualTo(1);
        ArgumentCaptor<TextMessage> captor = ArgumentCaptor.forClass(TextMessage.class);
        verify(session).sendMessage(captor.capture());
        JsonNode ack = MAPPER.readTree(captor.getValue().getPayload());
        assertThat(ack.path("type").asText()).isEqualTo("connected");
    }

    @Test
    @DisplayName("断连：按容器传回的原始 session 引用清理，映射表归零")
    void closeUnregistersBySameReference() throws Exception {
        WebSocketSession session = sessionMock();
        handler.afterConnectionEstablished(session);
        // 容器生命周期回调传的是同一个 session 对象——引用语义删得掉
        handler.afterConnectionClosed(session, CloseStatus.NORMAL);
        assertThat(handler.connectedCount()).isEqualTo(0);
        assertThat(handler.pushToUser(USER_ID, Map.of("type", "x"))).isEqualTo(0);
    }

    @Test
    @DisplayName("心跳：ping → pong")
    void pingRepliesPong() throws Exception {
        WebSocketSession session = sessionMock();
        handler.afterConnectionEstablished(session);
        handler.handleTextMessage(session, new TextMessage("{\"type\":\"ping\"}"));
        ArgumentCaptor<TextMessage> captor = ArgumentCaptor.forClass(TextMessage.class);
        verify(session, times(2)).sendMessage(captor.capture()); // connected + pong
        JsonNode pong = MAPPER.readTree(captor.getAllValues().get(1).getPayload());
        assertThat(pong.path("type").asText()).isEqualTo("pong");
    }

    @Test
    @DisplayName("定向推送：只送达目标 userId 的连接，返回送达数")
    void pushDeliversOnlyToTargetUser() throws Exception {
        WebSocketSession session = sessionMock();
        handler.afterConnectionEstablished(session);
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("type", "booking_review");
        payload.put("booking_id", 42L);
        payload.put("status", 2);
        assertThat(handler.pushToUser(USER_ID, payload)).isEqualTo(1);
        // 别的 userId 不在线 → 0 送达
        assertThat(handler.pushToUser(999L, payload)).isEqualTo(0);
        ArgumentCaptor<TextMessage> captor = ArgumentCaptor.forClass(TextMessage.class);
        verify(session, times(2)).sendMessage(captor.capture());
        JsonNode pushed = MAPPER.readTree(captor.getAllValues().get(1).getPayload());
        assertThat(pushed.path("booking_id").asLong()).isEqualTo(42L);
        assertThat(pushed.path("status").asInt()).isEqualTo(2);
    }

    @Test
    @DisplayName("多标签页：同一 userId 两个连接都收到推送")
    void pushDeliversToAllSessionsOfUser() throws Exception {
        WebSocketSession s1 = sessionMock();
        WebSocketSession s2 = sessionMock();
        handler.afterConnectionEstablished(s1);
        handler.afterConnectionEstablished(s2);
        assertThat(handler.connectedCount()).isEqualTo(2);
        assertThat(handler.pushToUser(USER_ID, Map.of("type", "booking_review"))).isEqualTo(2);
        verify(s1, times(2)).sendMessage(any(TextMessage.class));
        verify(s2, times(2)).sendMessage(any(TextMessage.class));
    }

    @Test
    @DisplayName("降级：一条连接发送失败不影响另一条，异常不外抛")
    void pushFailureIsolatedPerSession() throws Exception {
        WebSocketSession bad = sessionMock();
        WebSocketSession good = sessionMock();
        // 先正常建连（connected 确认帧要发得出去），再让坏连接只对推送失败
        handler.afterConnectionEstablished(bad);
        handler.afterConnectionEstablished(good);
        doThrow(new IllegalStateException("连接已断")).when(bad).sendMessage(any(TextMessage.class));
        // 不抛异常（降级原则：推送失败绝不能冒泡到审核接口）
        assertThatCode(() -> handler.pushToUser(USER_ID, Map.of("type", "booking_review")))
                .doesNotThrowAnyException();
        // 好连接仍收到推送、坏连接被主动关闭等 close 回调清理
        verify(good, times(2)).sendMessage(any(TextMessage.class));
        verify(bad).close(CloseStatus.SESSION_NOT_RELIABLE);
    }

    @Test
    @DisplayName("半死连接：isOpen=false 的连接跳过不送，送达数为 0")
    void closedSessionIsSkipped() throws Exception {
        WebSocketSession session = sessionMock();
        when(session.isOpen()).thenReturn(false);
        handler.afterConnectionEstablished(session);
        assertThat(handler.pushToUser(USER_ID, Map.of("type", "booking_review"))).isEqualTo(0);
    }
}

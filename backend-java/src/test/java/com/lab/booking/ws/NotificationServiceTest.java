package com.lab.booking.ws;

import com.lab.booking.entity.Booking;
import com.lab.booking.entity.Equipment;
import com.lab.booking.entity.Lab;
import com.lab.booking.mapper.EquipmentMapper;
import com.lab.booking.mapper.LabMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.LocalDate;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * ⑲ 审核通知组装白盒单测：payload 字段/文案 + 降级（整条链路异常不外抛）。
 *
 * 降级原则是本题的关键验收点：审核的"事实"在 MySQL，WS 只是通知体验层——
 * 名称查询失败、推送异常都只记日志，管理员点"通过"绝不能因为通知挂了报错。
 */
@ExtendWith(MockitoExtension.class)
class NotificationServiceTest {

    @Mock
    private NotifyWebSocketHandler handler;
    @Mock
    private LabMapper labMapper;
    @Mock
    private EquipmentMapper equipmentMapper;

    private NotificationService service;

    private static Booking booking() {
        Booking b = new Booking();
        b.setId(42L);
        b.setUserId(7L);
        b.setLabId(1L);
        b.setEquipmentId(null);
        b.setBookDate(LocalDate.now().plusDays(1));
        b.setStartTime("09:00");
        b.setEndTime("10:00");
        b.setStatus(1);
        return b;
    }

    private static Lab lab() {
        Lab lab = new Lab();
        lab.setId(1L);
        lab.setName("测试实验室");
        lab.setLocation("A栋101");
        return lab;
    }

    @BeforeEach
    void setUp() {
        service = new NotificationService(handler, labMapper, equipmentMapper);
    }

    @Test
    @DisplayName("通过通知：payload 含 type/booking_id/status=2 与实验室文案")
    void approvePayloadContainsLabText() {
        when(labMapper.selectById(1L)).thenReturn(lab());
        service.notifyReviewResult(booking(), 2);
        ArgumentCaptor<Map<String, Object>> captor = ArgumentCaptor.forClass(Map.class);
        verify(handler).pushToUser(eq(7L), captor.capture());
        Map<String, Object> payload = captor.getValue();
        assertThat(payload).containsEntry("type", "booking_review");
        assertThat(payload).containsEntry("booking_id", 42L);
        assertThat(payload).containsEntry("status", 2);
        assertThat(payload.get("message").toString())
                .contains("已通过", "测试实验室", "A栋101", "09:00-10:00");
        assertThat(payload).containsEntry("lab_name", "测试实验室");
        assertThat(payload).containsEntry("equipment_name", "");
    }

    @Test
    @DisplayName("拒绝通知：status=3 + 拒绝文案（时段释放提示）")
    void rejectPayloadContainsRejectText() {
        when(labMapper.selectById(1L)).thenReturn(lab());
        service.notifyReviewResult(booking(), 3);
        ArgumentCaptor<Map<String, Object>> captor = ArgumentCaptor.forClass(Map.class);
        verify(handler).pushToUser(eq(7L), captor.capture());
        Map<String, Object> payload = captor.getValue();
        assertThat(payload).containsEntry("status", 3);
        assertThat(payload.get("message").toString()).contains("已拒绝", "该时段已释放");
    }

    @Test
    @DisplayName("设备预约通知：文案带设备名")
    void equipmentPayloadContainsEquipmentName() {
        when(labMapper.selectById(1L)).thenReturn(lab());
        Equipment equipment = new Equipment();
        equipment.setId(5L);
        equipment.setName("示波器");
        when(equipmentMapper.selectById(5L)).thenReturn(equipment);
        Booking b = booking();
        b.setEquipmentId(5L);
        service.notifyReviewResult(b, 2);
        ArgumentCaptor<Map<String, Object>> captor = ArgumentCaptor.forClass(Map.class);
        verify(handler).pushToUser(eq(7L), captor.capture());
        assertThat(captor.getValue().get("message").toString()).contains("示波器");
        assertThat(captor.getValue()).containsEntry("equipment_name", "示波器");
    }

    @Test
    @DisplayName("降级：实验室查不到（数据异常）→ 空名兜底，不抛异常")
    void missingLabDegradesToEmptyName() {
        when(labMapper.selectById(1L)).thenReturn(null);
        assertThatCode(() -> service.notifyReviewResult(booking(), 2))
                .doesNotThrowAnyException();
        ArgumentCaptor<Map<String, Object>> captor = ArgumentCaptor.forClass(Map.class);
        verify(handler).pushToUser(eq(7L), captor.capture());
        assertThat(captor.getValue()).containsEntry("lab_name", "");
    }

    @Test
    @DisplayName("降级：推送层抛异常 → 吞掉不外抛（审核接口不受影响）")
    void pushExceptionIsSwallowed() {
        when(labMapper.selectById(1L)).thenReturn(lab());
        when(handler.pushToUser(eq(7L), anyMap())).thenThrow(new RuntimeException("ws 挂了"));
        assertThatCode(() -> service.notifyReviewResult(booking(), 2))
                .doesNotThrowAnyException();
    }
}

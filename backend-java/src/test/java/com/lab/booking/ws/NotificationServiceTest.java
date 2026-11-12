package com.lab.booking.ws;

import com.baomidou.mybatisplus.core.MybatisConfiguration;
import com.baomidou.mybatisplus.core.conditions.AbstractWrapper;
import com.baomidou.mybatisplus.core.conditions.Wrapper;
import com.baomidou.mybatisplus.core.metadata.TableInfoHelper;
import com.lab.booking.dto.response.UnreadNotificationsOut;
import com.lab.booking.entity.Booking;
import com.lab.booking.entity.Equipment;
import com.lab.booking.entity.Lab;
import com.lab.booking.entity.Notification;
import com.lab.booking.mapper.EquipmentMapper;
import com.lab.booking.mapper.LabMapper;
import com.lab.booking.mapper.NotificationMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.apache.ibatis.builder.MapperBuilderAssistant;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * ⑲ 审核通知组装白盒单测：payload 字段/文案 + 降级（整条链路异常不外抛）。
 * ㉓ 离线补偿：notification 表持久化字段/已读标记/未读查询。
 *
 * 降级原则是本题的关键验收点：审核的"事实"在 MySQL，通知只是体验层——
 * 名称查询失败、持久化失败、推送异常都只记日志，管理员点"通过"绝不能报错。
 */
@ExtendWith(MockitoExtension.class)
class NotificationServiceTest {

    @Mock
    private NotifyWebSocketHandler handler;
    @Mock
    private NotificationMapper notificationMapper;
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

    private static Notification row(long id, String title, String message, int readFlag) {
        Notification n = new Notification();
        n.setId(id);
        n.setUserId(7L);
        n.setType("booking_review");
        n.setBookingId(42L);
        n.setTitle(title);
        n.setMessage(message);
        n.setReadFlag(readFlag);
        n.setCreateTime(LocalDateTime.of(2026, 11, 10, 10, 0));
        return n;
    }

    @BeforeEach
    void setUp() {
        // 单测没有 Spring 上下文，MyBatis-Plus 的 TableInfo/lambda 列名缓存没人初始化；
        // LambdaUpdateWrapper.set() 会急切解析列名（3.5.9+），这里手动注册一次
        // Notification 的表信息，否则 markAllRead 抛 "can not find lambda cache"。
        TableInfoHelper.initTableInfo(
                new MapperBuilderAssistant(new MybatisConfiguration(), ""), Notification.class);
        service = new NotificationService(handler, notificationMapper, labMapper, equipmentMapper);
    }

    // ==================== ⑲ 推送链路（原有验收点回归） ====================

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

    // ==================== ㉓ 离线补偿（持久化 + 未读查询 + 已读标记） ====================

    @Test
    @DisplayName("持久化：审核结果 INSERT notification 行（read_flag=0、文案与 WS 一致）")
    void persistRowOnApprove() {
        when(labMapper.selectById(1L)).thenReturn(lab());
        service.notifyReviewResult(booking(), 2);
        ArgumentCaptor<Notification> captor = ArgumentCaptor.forClass(Notification.class);
        verify(notificationMapper).insert(captor.capture());
        Notification row = captor.getValue();
        assertThat(row.getUserId()).isEqualTo(7L);
        assertThat(row.getBookingId()).isEqualTo(42L);
        assertThat(row.getType()).isEqualTo("booking_review");
        assertThat(row.getTitle()).isEqualTo("预约审核通过");
        assertThat(row.getMessage()).contains("已通过", "测试实验室");
        assertThat(row.getReadFlag()).isZero();
    }

    @Test
    @DisplayName("持久化：拒绝时标题为预约审核未通过")
    void persistRejectTitle() {
        when(labMapper.selectById(1L)).thenReturn(lab());
        service.notifyReviewResult(booking(), 3);
        ArgumentCaptor<Notification> captor = ArgumentCaptor.forClass(Notification.class);
        verify(notificationMapper).insert(captor.capture());
        assertThat(captor.getValue().getTitle()).isEqualTo("预约审核未通过");
    }

    @Test
    @DisplayName("降级：持久化失败 → 记日志不外抛，WS 推送照常（两通道互相隔离）")
    void persistExceptionDoesNotBlockPush() {
        when(labMapper.selectById(1L)).thenReturn(lab());
        when(notificationMapper.insert(any(Notification.class)))
                .thenThrow(new RuntimeException("db 挂了"));
        assertThatCode(() -> service.notifyReviewResult(booking(), 2))
                .doesNotThrowAnyException();
        verify(handler).pushToUser(eq(7L), anyMap());
    }

    @Test
    @DisplayName("降级：持久化失败且推送也失败 → 仍然不外抛（审核结果不受任何影响）")
    void bothChannelsDownStillNoThrow() {
        when(labMapper.selectById(1L)).thenReturn(lab());
        when(notificationMapper.insert(any(Notification.class)))
                .thenThrow(new RuntimeException("db 挂了"));
        when(handler.pushToUser(eq(7L), anyMap())).thenThrow(new RuntimeException("ws 挂了"));
        assertThatCode(() -> service.notifyReviewResult(booking(), 2))
                .doesNotThrowAnyException();
    }

    @Test
    @DisplayName("未读查询：count=全量、bookingCount/repairCount 按 type 分流，items=最新5条倒序")
    void unreadForCountAndLatest() {
        // 三条 count 用参数值区分（type 是占位符参数，不在 SQL 片段里）。
        // 注意：mock 路径不会执行 SQL，而 MP 的 eq 参数是 SQL 渲染时才合并进
        // paramNameValuePairs 的——断言前先手动 getSqlSegment() 触发一次渲染。
        // 无 type=全量 7；booking_review 5；repair_update 2
        when(notificationMapper.selectCount(any(Wrapper.class))).thenAnswer(inv -> {
            AbstractWrapper<?, ?, ?> w = (AbstractWrapper<?, ?, ?>) inv.getArgument(0);
            w.getSqlSegment();
            Map<String, Object> params = w.getParamNameValuePairs();
            if (params.containsValue("booking_review")) return 5L;
            if (params.containsValue("repair_update")) return 2L;
            return 7L;
        });
        when(notificationMapper.selectList(any(Wrapper.class))).thenReturn(List.of(
                row(103L, "预约审核通过", "最新", 0),
                row(102L, "预约审核未通过", "次新", 0),
                row(101L, "预约审核通过", "更早", 0)));
        UnreadNotificationsOut out = service.unreadFor(7L);
        assertThat(out.count()).isEqualTo(7);
        assertThat(out.bookingCount()).isEqualTo(5);
        assertThat(out.repairCount()).isEqualTo(2);
        assertThat(out.items()).hasSize(3);
        assertThat(out.items().get(0)).isEqualTo(
                new com.lab.booking.dto.response.NoticeItem(
                        103L, "booking_review", 42L, null, "预约审核通过", "最新",
                        LocalDateTime.of(2026, 11, 10, 10, 0)));
    }

    @Test
    @DisplayName("未读查询：没有未读 → 三个计数全 0、items 空列表（不是 null）")
    void unreadForEmpty() {
        when(notificationMapper.selectCount(any(Wrapper.class))).thenReturn(0L);
        when(notificationMapper.selectList(any(Wrapper.class))).thenReturn(List.of());
        UnreadNotificationsOut out = service.unreadFor(7L);
        assertThat(out.count()).isZero();
        assertThat(out.bookingCount()).isZero();
        assertThat(out.repairCount()).isZero();
        assertThat(out.items()).isEmpty();
    }

    @Test
    @DisplayName("标记已读：type 缺省 = 全部（wrapper 参数里没有 type 值，部分更新 null 实体合法）")
    void markAllReadCallsUpdateWithNullEntity() {
        service.markAllRead(7L, null);
        ArgumentCaptor<Wrapper> captor = ArgumentCaptor.forClass(Wrapper.class);
        verify(notificationMapper).update(eq(null), captor.capture());
        AbstractWrapper<?, ?, ?> noTypeWrapper = (AbstractWrapper<?, ?, ?>) captor.getValue();
        noTypeWrapper.getSqlSegment(); // 渲染后 eq 参数才进 map（见 unreadForCountAndLatest 注释）
        Map<String, Object> noTypeParams = noTypeWrapper.getParamNameValuePairs();
        assertThat(noTypeParams).doesNotContainValue("repair_update");
        assertThat(noTypeParams).doesNotContainValue("booking_review");
    }

    @Test
    @DisplayName("㉖ 标记已读：type=repair_update 只清报修通知（参数带 type 值；空白视同全部）")
    void markAllReadByTypeFiltersSql() {
        service.markAllRead(7L, "repair_update");
        ArgumentCaptor<Wrapper> captor = ArgumentCaptor.forClass(Wrapper.class);
        verify(notificationMapper).update(eq(null), captor.capture());
        AbstractWrapper<?, ?, ?> repairWrapper = (AbstractWrapper<?, ?, ?>) captor.getValue();
        repairWrapper.getSqlSegment();
        assertThat(repairWrapper.getParamNameValuePairs())
                .containsValue("repair_update");
        // 空白 type 视同全部（前端传参容错）
        service.markAllRead(7L, "  ");
        verify(notificationMapper, times(2)).update(eq(null), any(Wrapper.class));
    }
}

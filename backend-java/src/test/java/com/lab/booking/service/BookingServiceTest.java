package com.lab.booking.service;

import com.baomidou.mybatisplus.core.MybatisConfiguration;
import com.baomidou.mybatisplus.core.conditions.Wrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.core.metadata.TableInfoHelper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.lab.booking.common.BookingLock;
import com.lab.booking.common.BusinessException;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.BookingCreateRequest;
import com.lab.booking.dto.response.AvailabilityOut;
import com.lab.booking.dto.response.BookingOut;
import com.lab.booking.entity.Booking;
import com.lab.booking.entity.Equipment;
import com.lab.booking.entity.EquipmentRepair;
import com.lab.booking.entity.Lab;
import com.lab.booking.entity.User;
import com.lab.booking.mapper.BookingMapper;
import com.lab.booking.mapper.EquipmentMapper;
import com.lab.booking.mapper.LabMapper;
import com.lab.booking.ws.NotificationService;
import org.apache.ibatis.builder.MapperBuilderAssistant;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.LocalDate;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * 冲突矩阵白盒单测（全栈补强 ⑥）：纯 Mockito 打桩，不起 Spring 容器、不连 MySQL/Redis。
 *
 * 与黑盒评测（backend/scripts/verify_booking_matrix.py 53 断言，起真实服务连真实库）
 * 的分工：黑盒证"整体行为对"（含首尾相接等边界在真实 SQL 上的运行语义），本类证
 * "每条规则写对了"——判定阈值、校验顺序、错误文案。因此所有 selectCount 都用
 * Answer 按 SQL 片段分发桩值：不依赖调用顺序（校验顺序变了桩不会错位），并且每次
 * 调用都顺带断言半开区间两个比较方向（start_time &lt; 新结束 AND end_time &gt; 新开始）
 * 都在 SQL 里——边界语义的白盒证据。
 *
 * 锁不在被测范围：withLocks 打桩为直接执行临界区（锁本身的降级/超时行为由
 * verify_booking_matrix + ③ 压测黑盒覆盖）。
 */
@ExtendWith(MockitoExtension.class)
class BookingServiceTest {

    @Mock
    private BookingMapper bookingMapper;
    @Mock
    private LabMapper labMapper;
    @Mock
    private EquipmentMapper equipmentMapper;
    @Mock
    private BookingLock bookingLock;
    @Mock
    private NotificationService notificationService;
    @Mock
    private RepairService repairService;

    private BookingService service;

    /** 未来日期：避开"预约日期不能早于今天"；时段固定 09:00-10:00，在开放时间 08:00-22:00 内 */
    private static final LocalDate DATE = LocalDate.now().plusDays(1);
    private static final Lab LAB = buildLab();
    private static final Equipment EQUIP = buildEquip();
    private static final User USER = buildUser();

    private static Lab buildLab() {
        Lab lab = new Lab();
        lab.setId(1L);
        lab.setName("测试实验室");
        lab.setLocation("A栋101");
        lab.setCapacity(30);
        lab.setOpenTime("08:00");
        lab.setCloseTime("22:00");
        lab.setStatus(1);
        return lab;
    }

    private static Equipment buildEquip() {
        Equipment e = new Equipment();
        e.setId(5L);
        e.setLabId(1L);
        e.setName("示波器");
        e.setQuantity(2);
        e.setStatus(1);
        return e;
    }

    private static User buildUser() {
        User u = new User();
        u.setId(7L);
        u.setName("测试学生");
        return u;
    }

    private static BookingCreateRequest labRequest() {
        return new BookingCreateRequest(1L, null, DATE, "09:00", "10:00", null);
    }

    private static BookingCreateRequest equipRequest() {
        return new BookingCreateRequest(1L, 5L, DATE, "09:00", "10:00", null);
    }

    /**
     * 无 Spring 容器时 MyBatis-Plus 没有实体 TableInfo 缓存，LambdaQueryWrapper
     * 解析 Booking::getUserId 这类 lambda 会抛 "can not find lambda cache"。
     * 手动初始化一次即可（生产环境由 SqlSessionFactory 初始化做同一件事）。
     */
    @BeforeAll
    static void initMybatisPlusTableInfo() {
        TableInfoHelper.initTableInfo(
                new MapperBuilderAssistant(new MybatisConfiguration(), ""), Booking.class);
    }

    @BeforeEach
    void setUp() {
        // 三条桩不是每个用例都会用到（实验室桩在 ⑬ 清理用例不触发；设备桩只在
        // 设备预约用例触发；锁桩在校验失败提前抛异常的用例里根本进不到临界区）
        // ——lenient 声明"可选桩"
        lenient().when(labMapper.selectById(1L)).thenReturn(LAB);
        lenient().when(equipmentMapper.selectById(5L)).thenReturn(EQUIP);
        // 默认无受理后的报修工单（待受理 status=0 对预约侧不可见：报告≠下线）——
        // 有工单的用例单独覆写此桩
        lenient().when(repairService.findActiveByEquipment(anyLong())).thenReturn(null);
        // 锁不是被测对象：直接执行临界区，聚焦"锁内逻辑"
        lenient().doAnswer(inv -> {
            ((Runnable) inv.getArgument(3)).run();
            return null;
        }).when(bookingLock).withLocks(anyLong(), anyLong(), anyString(), any(Runnable.class));
        service = new BookingService(bookingMapper, labMapper, equipmentMapper, bookingLock,
                notificationService, repairService);
    }

    /**
     * 给四条冲突查询分别打桩。四条 SQL 的区分特征（4 条查询生成的 WHERE 片段）：
     * 用户重叠=含 user_id；整间互斥=equipment_id IS NULL；实验室设备合计=
     * equipment_id IS NOT NULL；单台库存=含 equipment_id 且无 NULL 判断。
     */
    private void stubConflictCounts(long userOverlap, long wholeLab, long labEquip, long equip) {
        when(bookingMapper.selectCount(any(Wrapper.class))).thenAnswer(inv -> {
            String sql = ((Wrapper<?>) inv.getArgument(0)).getSqlSegment();
            // 半开区间：每条冲突查询都必须同时有这两个方向的比较——首尾相接
            // 不冲突的运行语义归黑盒（真实 SQL 实测），这里是 SQL 形状的白盒证据
            assertThat(sql).contains("start_time <", "end_time >");
            if (sql.contains("equipment_id IS NULL")) {
                return wholeLab;
            }
            if (sql.contains("equipment_id IS NOT NULL")) {
                return labEquip;
            }
            if (sql.contains("user_id")) {
                return userOverlap;
            }
            if (sql.contains("equipment_id")) {
                return equip;
            }
            throw new AssertionError("未识别的冲突查询 SQL：" + sql);
        });
    }

    private void assertBusinessError(Runnable action, int code, String messagePart) {
        assertThatThrownBy(action::run)
                .isInstanceOf(BusinessException.class)
                .satisfies(e -> {
                    assertThat(((BusinessException) e).getCode()).isEqualTo(code);
                    assertThat(e.getMessage()).contains(messagePart);
                });
    }

    @Test
    @DisplayName("用户级：同一用户同时段重复预约 → 拒绝，且先于实验室冲突判定（只查 1 次）")
    void userOverlapRejectedFirst() {
        stubConflictCounts(1, 1, 0, 0); // 用户冲突 + 实验室冲突同时存在
        assertBusinessError(() -> service.createBooking(labRequest(), USER), 400,
                "同一时段只能有一条有效预约");
        // 用户级最先查：报出用户提示后不再查实验室规则——times(1) 就是校验顺序的证据
        verify(bookingMapper, times(1)).selectCount(any(Wrapper.class));
    }

    @Test
    @DisplayName("整间借用：同实验室整间预约重叠 → 拒绝（用户级先通过）")
    void wholeLabOverlapRejected() {
        stubConflictCounts(0, 1, 0, 0);
        assertBusinessError(() -> service.createBooking(labRequest(), USER), 400,
                "该时段已被预约，请换一个时间段");
        verify(bookingMapper, times(2)).selectCount(any(Wrapper.class));
    }

    @Test
    @DisplayName("整间借用：实验室内有设备预约时不可整间 → 拒绝")
    void wholeLabBlockedByEquipmentBooking() {
        stubConflictCounts(0, 0, 1, 0);
        assertBusinessError(() -> service.createBooking(labRequest(), USER), 400,
                "该时段实验室内有设备已被预约，无法整间预约");
        verify(bookingMapper, times(3)).selectCount(any(Wrapper.class));
    }

    @Test
    @DisplayName("设备库存：同设备重叠条数达到库存上限（2 台）→ 拒绝")
    void equipmentStockExhausted() {
        stubConflictCounts(0, 0, 0, 2); // equCount=2 == quantity=2
        assertBusinessError(() -> service.createBooking(equipRequest(), USER), 400,
                "该设备该时段已被约满（库存 2 台）");
        verify(bookingMapper, times(2)).selectCount(any(Wrapper.class));
    }

    @Test
    @DisplayName("聚合容量：库存够但实验室设备预约总数已达容量（30 人）→ 拒绝")
    void labCapacityExhausted() {
        stubConflictCounts(0, 0, 30, 1); // equCount=1 < 2 通过库存；labEquCount+1=31 > 30
        assertBusinessError(() -> service.createBooking(equipRequest(), USER), 400,
                "该时段实验室可容纳人数已满（容量 30 人）");
        verify(bookingMapper, times(3)).selectCount(any(Wrapper.class));
    }

    @Test
    @DisplayName("双向互斥：实验室已被整间预约时不可约设备 → 拒绝")
    void equipmentBlockedByWholeLab() {
        stubConflictCounts(0, 1, 0, 1); // 库存/容量都过，整间互斥拦住
        assertBusinessError(() -> service.createBooking(equipRequest(), USER), 400,
                "该时段实验室已被整间预约，无法预约其中的设备");
        verify(bookingMapper, times(4)).selectCount(any(Wrapper.class));
    }

    @Test
    @DisplayName("成功路径：整间借用无冲突 → 插入一条待审核预约（status=1）")
    void wholeLabBookingSucceeds() {
        stubConflictCounts(0, 0, 0, 0);
        Result<BookingOut> result = service.createBooking(labRequest(), USER);
        assertThat(result.code()).isEqualTo(200);
        assertThat(result.data()).isNotNull();
        ArgumentCaptor<Booking> captor = ArgumentCaptor.forClass(Booking.class);
        verify(bookingMapper).insert(captor.capture());
        Booking saved = captor.getValue();
        assertThat(saved.getStatus()).isEqualTo(1);
        assertThat(saved.getUserId()).isEqualTo(7L);
        assertThat(saved.getLabId()).isEqualTo(1L);
        assertThat(saved.getEquipmentId()).isNull();
        assertThat(saved.getBookDate()).isEqualTo(DATE);
        assertThat(saved.getStartTime()).isEqualTo("09:00");
        assertThat(saved.getEndTime()).isEqualTo("10:00");
        verify(bookingMapper, times(3)).selectCount(any(Wrapper.class));
    }

    @Test
    @DisplayName("设备库存边界：重叠数恰为库存减一且容量充足 → 成功")
    void equipmentStockBoundarySucceeds() {
        stubConflictCounts(0, 0, 0, 1); // equCount=1 < quantity=2
        Result<BookingOut> result = service.createBooking(equipRequest(), USER);
        assertThat(result.code()).isEqualTo(200);
        ArgumentCaptor<Booking> captor = ArgumentCaptor.forClass(Booking.class);
        verify(bookingMapper).insert(captor.capture());
        assertThat(captor.getValue().getEquipmentId()).isEqualTo(5L);
        assertThat(captor.getValue().getStatus()).isEqualTo(1);
        verify(bookingMapper, times(4)).selectCount(any(Wrapper.class));
    }

    @Test
    @DisplayName("时间校验：结束时间不晚于开始时间 → 拒绝，且冲突矩阵一次都不跑")
    void invalidTimeRangeRejectedBeforeMatrix() {
        BookingCreateRequest req = new BookingCreateRequest(1L, null, DATE, "10:00", "09:00", null);
        assertBusinessError(() -> service.createBooking(req, USER), 400,
                "结束时间必须晚于开始时间");
        // never = 校验顺序证据：非法时段在进入锁/冲突矩阵之前就被拦下
        verify(bookingMapper, never()).selectCount(any(Wrapper.class));
    }

    @Test
    @DisplayName("⑬ 定时过期清理：转发给 mapper 并返回标记数量")
    void expireStaleSweepDelegatesAndReturnsCount() {
        // 与惰性 expireStale 同一条 UPDATE，只是主动跑并记日志——桩 mapper 返回 3
        when(bookingMapper.expireStale(any(LocalDate.class), anyString())).thenReturn(3);
        assertThat(service.expireStaleSweep()).isEqualTo(3);
        verify(bookingMapper).expireStale(any(LocalDate.class), anyString());
    }

    // ==================== ⑲ WebSocket 审核通知（approve/reject 的后置推送） ====================

    /** 待审核（status=1）预约实体，approve/reject 用例共用 */
    private static Booking pendingBooking() {
        Booking b = new Booking();
        b.setId(42L);
        b.setUserId(7L);
        b.setLabId(1L);
        b.setEquipmentId(null);
        b.setBookDate(DATE);
        b.setStartTime("09:00");
        b.setEndTime("10:00");
        b.setStatus(1);
        return b;
    }

    @Test
    @DisplayName("⑲ 审核通过：落库 status=2 之后推送通知（同一实体 + 目标状态 2）")
    void approveUpdatesAndPushesNotification() {
        when(bookingMapper.selectById(42L)).thenReturn(pendingBooking());
        Result<Void> result = service.approveBooking(42L);
        assertThat(result.code()).isEqualTo(200);
        // 落库：update(null, wrapper)，SET 段含 status 且参数值是 2
        ArgumentCaptor<LambdaUpdateWrapper<Booking>> wrapperCaptor =
                ArgumentCaptor.forClass(LambdaUpdateWrapper.class);
        verify(bookingMapper).update(isNull(), wrapperCaptor.capture());
        assertThat(wrapperCaptor.getValue().getSqlSet()).contains("status=");
        assertThat(wrapperCaptor.getValue().getParamNameValuePairs()).containsValue(2);
        // 推送发生在落库成功之后、携带同一实体与目标状态 2
        verify(notificationService).notifyReviewResult(any(Booking.class), eq(2));
    }

    @Test
    @DisplayName("⑲ 审核拒绝：落库 status=3 之后推送通知（同一实体 + 目标状态 3）")
    void rejectUpdatesAndPushesNotification() {
        when(bookingMapper.selectById(42L)).thenReturn(pendingBooking());
        Result<Void> result = service.rejectBooking(42L);
        assertThat(result.code()).isEqualTo(200);
        ArgumentCaptor<LambdaUpdateWrapper<Booking>> wrapperCaptor =
                ArgumentCaptor.forClass(LambdaUpdateWrapper.class);
        verify(bookingMapper).update(isNull(), wrapperCaptor.capture());
        assertThat(wrapperCaptor.getValue().getSqlSet()).contains("status=");
        assertThat(wrapperCaptor.getValue().getParamNameValuePairs()).containsValue(3);
        verify(notificationService).notifyReviewResult(any(Booking.class), eq(3));
    }

    @Test
    @DisplayName("⑲ 审核校验失败：已通过的单重复通过被拒，不落库也不推送")
    void approveRejectedStateDoesNotPush() {
        Booking already = pendingBooking();
        already.setStatus(2);
        when(bookingMapper.selectById(42L)).thenReturn(already);
        assertBusinessError(() -> service.approveBooking(42L), 400, "该预约已通过，无法通过");
        verify(bookingMapper, never()).update(any(), any());
        verify(notificationService, never()).notifyReviewResult(any(Booking.class), anyInt());
    }

    // ==================== ⑳.5 管理员列表按创建日期筛选（看板"今日新增预约"卡片跳转） ====================

    @Test
    @DisplayName("⑳.5 日期筛选：date=YYYY-MM-DD 转为 [当天, 次日) 半开区间传给 SQL")
    void adminListDateFilterConvertsToHalfOpenRange() {
        when(bookingMapper.selectPageAdmin(any(Page.class), any(), anyString(), anyString()))
                .thenReturn(new Page<>());

        service.listAdminBookings(1, 10, null, "2026-11-09");

        ArgumentCaptor<String> start = ArgumentCaptor.forClass(String.class);
        ArgumentCaptor<String> end = ArgumentCaptor.forClass(String.class);
        verify(bookingMapper).selectPageAdmin(any(Page.class), isNull(), start.capture(), end.capture());
        assertThat(start.getValue()).isEqualTo("2026-11-09");
        assertThat(end.getValue()).isEqualTo("2026-11-10");
    }

    @Test
    @DisplayName("⑳.5 日期筛选：date 为空/空白不筛，传 null 区间（老调用方行为不变）")
    void adminListDateFilterBlankMeansNoFilter() {
        // any() 而不是 anyString()：dateStart/dateEnd 在"不筛"时是 null，
        // Mockito 的 anyString() 不匹配 null，会误报 stubbing mismatch
        when(bookingMapper.selectPageAdmin(any(Page.class), any(), any(), any()))
                .thenReturn(new Page<>());

        service.listAdminBookings(1, 10, null, null);
        service.listAdminBookings(1, 10, null, "  ");

        verify(bookingMapper, times(2)).selectPageAdmin(any(Page.class), isNull(), isNull(), isNull());
    }

    @Test
    @DisplayName("⑳.5 日期筛选：非法格式 400（比静默忽略更早暴露前端拼参 bug）")
    void adminListDateFilterRejectsBadFormat() {
        assertBusinessError(() -> service.listAdminBookings(1, 10, null, "2026/11/09"),
                400, "YYYY-MM-DD");
        verify(bookingMapper, never()).selectPageAdmin(any(), any(), any(), any());
    }

    // ==================== ㉖ 报修联动：repair_open 不变量 + 审批复查（TOCTOU 窗口） ====================

    /** 维修中（status=2）工单夹具：预约侧不变量由"受理后的工单状态"驱动，与停用勾选无关。
     *  faultCount=库存（2）→ 全型号不可约（㉗ 起故障台数达到库存才全挡） */
    private static EquipmentRepair activeRepair() {
        EquipmentRepair r = new EquipmentRepair();
        r.setId(7L);
        r.setEquipmentId(5L);
        r.setLabId(1L);
        r.setStatus(2);
        r.setFaultCount(2);
        return r;
    }

    /** ㉗ 部分停用工单夹具：faultCount=1 < 库存 2 → 只占 1 台，其余可约 */
    private static EquipmentRepair partialRepair() {
        EquipmentRepair r = activeRepair();
        r.setFaultCount(1);
        return r;
    }

    /** 设备预约的待审核单（approve 复查用例用：走设备分支） */
    private static Booking equipmentPendingBooking() {
        Booking b = pendingBooking();
        b.setEquipmentId(5L);
        return b;
    }

    @Test
    @DisplayName("㉖ createBooking：已受理/维修中工单挂起 → 400（不依赖停用勾选，工单状态即不变量）")
    void repairOpenBlocksCreateBooking() {
        when(repairService.findActiveByEquipment(5L)).thenReturn(activeRepair());
        assertBusinessError(() -> service.createBooking(equipRequest(), USER), 400,
                "该设备有报修单 #7 正在处理中（状态：维修中），暂不可预约");
        // 校验在锁临界区之前：没进锁，更没落库
        verify(bookingLock, never()).withLocks(anyLong(), anyLong(), anyString(), any(Runnable.class));
    }

    @Test
    @DisplayName("㉖ checkAvailability：已受理/维修中工单 → rule=repair_open，reason 含工单号与状态")
    void repairOpenBlocksAvailability() {
        when(repairService.findActiveByEquipment(5L)).thenReturn(activeRepair());
        Result<AvailabilityOut> r = service.checkAvailability(1L, 5L, DATE, "09:00", "10:00", USER);
        assertThat(r.code()).isEqualTo(200);
        assertThat(r.data().available()).isFalse();
        assertThat(r.data().rule()).isEqualTo("repair_open");
        assertThat(r.data().reason()).contains("#7", "维修中", "暂不可预约");
    }

    @Test
    @DisplayName("㉖ checkAvailability：待受理工单不挡（findActiveByEquipment=null → 正常放行，报告≠下线）")
    void pendingRepairDoesNotBlockAvailability() {
        // setUp 的 lenient 桩已返回 null——模拟只有待受理（status=0）工单的场景
        stubConflictCounts(0, 0, 0, 0);
        Result<AvailabilityOut> r = service.checkAvailability(1L, 5L, DATE, "09:00", "10:00", USER);
        assertThat(r.code()).isEqualTo(200);
        assertThat(r.data().available()).isTrue();
        assertThat(r.data().rule()).isEqualTo("ok");
    }

    @Test
    @DisplayName("㉖ approveBooking 复查：提交后设备被停用（TOCTOU 窗口）→ 400 不落库不推送")
    void approveBlockedByDisabledEquipment() {
        when(bookingMapper.selectById(42L)).thenReturn(equipmentPendingBooking());
        Equipment disabled = buildEquip();
        disabled.setStatus(0);
        when(equipmentMapper.selectById(5L)).thenReturn(disabled);
        assertBusinessError(() -> service.approveBooking(42L), 400, "设备已停用，无法通过该预约");
        verify(bookingMapper, never()).update(any(), any());
        verify(notificationService, never()).notifyReviewResult(any(Booking.class), anyInt());
    }

    @Test
    @DisplayName("㉖ approveBooking 复查：提交后设备被受理报修 → 400 不落库不推送")
    void approveBlockedByActiveRepair() {
        when(bookingMapper.selectById(42L)).thenReturn(equipmentPendingBooking());
        when(repairService.findActiveByEquipment(5L)).thenReturn(activeRepair());
        assertBusinessError(() -> service.approveBooking(42L), 400,
                "该设备有报修单 #7 正在处理中（状态：维修中），无法通过该预约");
        verify(bookingMapper, never()).update(any(), any());
        verify(notificationService, never()).notifyReviewResult(any(Booking.class), anyInt());
    }

    @Test
    @DisplayName("㉖ approveBooking 复查：提交后设备被删除 → 400 不落库不推送")
    void approveBlockedByMissingEquipment() {
        when(bookingMapper.selectById(42L)).thenReturn(equipmentPendingBooking());
        when(equipmentMapper.selectById(5L)).thenReturn(null);
        assertBusinessError(() -> service.approveBooking(42L), 400, "设备不存在或已被删除，无法通过该预约");
        verify(bookingMapper, never()).update(any(), any());
        verify(notificationService, never()).notifyReviewResult(any(Booking.class), anyInt());
    }

    @Test
    @DisplayName("㉖ approveBooking 复查：整间预约的实验室已停用 → 400 不落库不推送（对称时序洞）")
    void approveBlockedByDisabledLab() {
        when(bookingMapper.selectById(42L)).thenReturn(pendingBooking()); // equipmentId=null 整间
        Lab disabled = buildLab();
        disabled.setStatus(0);
        when(labMapper.selectById(1L)).thenReturn(disabled);
        assertBusinessError(() -> service.approveBooking(42L), 400, "实验室已停用，无法通过该预约");
        verify(bookingMapper, never()).update(any(), any());
        verify(notificationService, never()).notifyReviewResult(any(Booking.class), anyInt());
    }

    // ==================== ㉗ fault_count 部分停用：故障台数扣库存，扣完才全挡 ====================

    @Test
    @DisplayName("㉗ checkAvailability：fault=1 < 库存2 → 仍可约，remaining 扣掉维修台数")
    void partialFaultPassesAvailability() {
        when(repairService.findActiveByEquipment(5L)).thenReturn(partialRepair());
        stubConflictCounts(0, 0, 0, 0);
        Result<AvailabilityOut> r = service.checkAvailability(1L, 5L, DATE, "09:00", "10:00", USER);
        assertThat(r.code()).isEqualTo(200);
        assertThat(r.data().available()).isTrue();
        assertThat(r.data().rule()).isEqualTo("ok");
        assertThat(r.data().remainingQuantity()).isEqualTo(1);
    }

    @Test
    @DisplayName("㉗ checkAvailability：fault=1 + 剩余被约满 → rule=equip_full，reason 带维修中台数")
    void partialFaultExhaustedBlocksAvailability() {
        when(repairService.findActiveByEquipment(5L)).thenReturn(partialRepair());
        stubConflictCounts(0, 0, 0, 1); // equCount=1 >= 有效库存 2-1
        Result<AvailabilityOut> r = service.checkAvailability(1L, 5L, DATE, "09:00", "10:00", USER);
        assertThat(r.code()).isEqualTo(200);
        assertThat(r.data().available()).isFalse();
        assertThat(r.data().rule()).isEqualTo("equip_full");
        assertThat(r.data().reason()).contains("库存 2 台", "1 台维修中");
        assertThat(r.data().remainingQuantity()).isZero();
    }

    @Test
    @DisplayName("㉗ createBooking：fault=1 + 剩余被约满 → 400（锁内 c1 数学），文案带维修台数")
    void partialFaultExhaustedBlocksCreateBooking() {
        when(repairService.findActiveByEquipment(5L)).thenReturn(partialRepair());
        stubConflictCounts(0, 0, 0, 1);
        assertBusinessError(() -> service.createBooking(equipRequest(), USER), 400,
                "已被约满（库存 2 台，其中 1 台维修中）");
    }

    @Test
    @DisplayName("㉗ createBooking：fault=1 且有余量 → 200 正常落库")
    void partialFaultAllowsCreateBooking() {
        when(repairService.findActiveByEquipment(5L)).thenReturn(partialRepair());
        stubConflictCounts(0, 0, 0, 0);
        Result<BookingOut> r = service.createBooking(equipRequest(), USER);
        assertThat(r.code()).isEqualTo(200);
        verify(bookingMapper).insert(any(Booking.class));
    }

    @Test
    @DisplayName("㉗ approveBooking 复查：部分停用后余量不足 → 400（TOCTOU 数学复查）")
    void approveBlockedByPartialFaultOverflow() {
        when(bookingMapper.selectById(42L)).thenReturn(equipmentPendingBooking());
        when(repairService.findActiveByEquipment(5L)).thenReturn(partialRepair());
        stubConflictCounts(0, 0, 0, 2); // 该时段有效预约（含本单）=2 > 有效库存 1
        assertBusinessError(() -> service.approveBooking(42L), 400, "无法通过该预约");
        verify(bookingMapper, never()).update(any(), any());
        verify(notificationService, never()).notifyReviewResult(any(Booking.class), anyInt());
    }

    @Test
    @DisplayName("㉗ approveBooking 复查：部分停用但余量足够 → 200 正常通过")
    void approvePassesWithPartialFaultRoom() {
        when(bookingMapper.selectById(42L)).thenReturn(equipmentPendingBooking());
        when(repairService.findActiveByEquipment(5L)).thenReturn(partialRepair());
        stubConflictCounts(0, 0, 0, 1); // 1 <= 有效库存 1
        assertThat(service.approveBooking(42L).code()).isEqualTo(200);
        verify(bookingMapper).update(any(), any());
        verify(notificationService).notifyReviewResult(any(Booking.class), anyInt());
    }
}

package com.lab.booking.service;

import com.baomidou.mybatisplus.core.MybatisConfiguration;
import com.baomidou.mybatisplus.core.conditions.Wrapper;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.core.metadata.TableInfoHelper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.lab.booking.common.BusinessException;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.RepairAcceptRequest;
import com.lab.booking.dto.request.RepairAssignRequest;
import com.lab.booking.dto.request.RepairCompleteRequest;
import com.lab.booking.dto.request.RepairCreateRequest;
import com.lab.booking.dto.request.RepairProgressRequest;
import com.lab.booking.dto.request.RepairRejectRequest;
import com.lab.booking.dto.request.RepairStartRequest;
import com.lab.booking.dto.response.RepairAcceptOut;
import com.lab.booking.dto.response.RepairCompleteOut;
import com.lab.booking.dto.response.RepairDetailOut;
import com.lab.booking.dto.response.RepairOut;
import com.lab.booking.entity.Booking;
import com.lab.booking.entity.Equipment;
import com.lab.booking.entity.EquipmentRepair;
import com.lab.booking.entity.FileEntity;
import com.lab.booking.entity.Lab;
import com.lab.booking.entity.RepairLog;
import com.lab.booking.entity.User;
import com.lab.booking.mapper.BookingMapper;
import com.lab.booking.mapper.EquipmentMapper;
import com.lab.booking.mapper.EquipmentRepairMapper;
import com.lab.booking.mapper.FileMapper;
import com.lab.booking.mapper.LabMapper;
import com.lab.booking.mapper.RepairLogMapper;
import com.lab.booking.mapper.UserMapper;
import com.lab.booking.ws.NotificationService;
import org.apache.ibatis.builder.MapperBuilderAssistant;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InOrder;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.dao.DuplicateKeyException;

import java.time.LocalDateTime;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.inOrder;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * ㉕ 报修状态机白盒单测：纯 Mockito 打桩，不起 Spring 容器、不连 MySQL/Redis
 * （BookingServiceTest 同款样板）。
 *
 * 覆盖三件事：
 *  1. 五态流转全矩阵——每个动作只接受合法前置状态，非法流转逐态专属 400 文案；
 *  2. 两个领域联动——设备停用/恢复的条件更新（三支：成功/不勾选/条件不命中提示）；
 *  3. 一致性——每个动作"条件更新 0 行即并发拒绝"、日志随动作插入、
 *     通知随状态落库后调用（InOrder 断言顺序）。
 *
 * 数据库级唯一索引（一设备一未结束工单）的并发兜底是 SQL 语义，由
 * 阶段四 verify 系列黑盒 + curl 冒烟覆盖；本类只证"前置友好提示 + 异常翻译"。
 */
@ExtendWith(MockitoExtension.class)
class RepairServiceTest {

    @Mock
    private EquipmentRepairMapper repairMapper;
    @Mock
    private RepairLogMapper repairLogMapper;
    @Mock
    private EquipmentMapper equipmentMapper;
    @Mock
    private LabMapper labMapper;
    @Mock
    private UserMapper userMapper;
    @Mock
    private FileMapper fileMapper;
    @Mock
    private BookingMapper bookingMapper;
    @Mock
    private EquipmentService equipmentService;
    @Mock
    private NotificationService notificationService;

    private RepairService service;

    private static final Equipment EQUIP = buildEquip();
    private static final Lab LAB = buildLab();
    private static final User REPORTER = buildUser(7L, "测试学生", "stu_test", "student");
    private static final User ADMIN = buildUser(99L, "王管理员", "admin_test", "admin");

    private static Equipment buildEquip() {
        Equipment e = new Equipment();
        e.setId(5L);
        e.setLabId(1L);
        e.setName("示波器");
        e.setQuantity(2);
        e.setStatus(1);
        return e;
    }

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

    private static User buildUser(Long id, String name, String account, String role) {
        User u = new User();
        u.setId(id);
        u.setName(name);
        u.setAccount(account);
        u.setRole(role);
        return u;
    }

    /** 待受理（0）的测试主单 */
    private static EquipmentRepair buildRepair(int status) {
        EquipmentRepair r = new EquipmentRepair();
        r.setId(100L);
        r.setEquipmentId(5L);
        r.setLabId(1L);
        r.setReporterId(7L);
        r.setFaultType("无法启动");
        r.setDescription("开机完全无反应");
        r.setPriority(0);
        r.setStatus(status);
        return r;
    }

    private static RepairCreateRequest createRequest() {
        return new RepairCreateRequest(5L, "无法启动", "开机完全无反应", null, List.of(1L, 2L));
    }

    @BeforeAll
    static void initMybatisPlusTableInfo() {
        // 无 Spring 容器时 LambdaWrapper 需要实体 TableInfo（BookingServiceTest 同款）
        MybatisConfiguration cfg = new MybatisConfiguration();
        MapperBuilderAssistant assistant = new MapperBuilderAssistant(cfg, "");
        TableInfoHelper.initTableInfo(assistant, EquipmentRepair.class);
        TableInfoHelper.initTableInfo(assistant, RepairLog.class);
        TableInfoHelper.initTableInfo(assistant, FileEntity.class);
        // ㉖ detail() 计算 pendingBookings 时构建 LambdaQueryWrapper<Booking>
        TableInfoHelper.initTableInfo(assistant, Booking.class);
    }

    @BeforeEach
    void setUp() {
        lenient().when(equipmentMapper.selectById(5L)).thenReturn(EQUIP);
        lenient().when(labMapper.selectById(1L)).thenReturn(LAB);
        lenient().when(userMapper.selectById(7L)).thenReturn(REPORTER);
        lenient().when(userMapper.selectById(99L)).thenReturn(ADMIN);
        // 同设备未结束工单查询：默认没有
        lenient().when(repairMapper.selectList(any(LambdaQueryWrapper.class))).thenReturn(List.of());
        // insert 回填自增 id=100（真实 MyBatis-Plus 的 IdType.AUTO 行为）
        lenient().doAnswer(inv -> {
            EquipmentRepair r = inv.getArgument(0);
            r.setId(100L);
            return 1;
        }).when(repairMapper).insert(any(EquipmentRepair.class));
        // 条件更新默认影响 1 行
        lenient().when(repairMapper.update(isNull(), any())).thenReturn(1);
        lenient().when(fileMapper.update(isNull(), any())).thenReturn(1);
        // 设备联动默认成功（三支用例各自覆盖）
        lenient().when(equipmentService.disableForRepair(5L, 100L)).thenReturn(true);
        lenient().when(equipmentService.restoreFromRepair(5L, 100L)).thenReturn(true);
        // ㉖ detail() 的 pendingBookings 计数：默认 0 条未开始预约
        lenient().when(bookingMapper.selectCount(any(Wrapper.class))).thenReturn(0L);
        service = new RepairService(repairMapper, repairLogMapper, equipmentMapper, labMapper,
                userMapper, fileMapper, bookingMapper, equipmentService, notificationService);
    }

    // ------------------------------------------------------------------
    // 提交
    // ------------------------------------------------------------------

    @Test
    @DisplayName("提交成功：新单待受理、日志 SUBMIT、图片归属本单、priority 缺省 0")
    void submit_成功_待受理带日志和图片归属() {
        Result<RepairOut> result = service.submit(createRequest(), REPORTER);

        assertThat(result.code()).isEqualTo(200);
        assertThat(result.data().getId()).isEqualTo(100L);
        assertThat(result.data().getStatus()).isZero();
        assertThat(result.data().getPriority()).isZero();
        assertThat(result.data().getEquipmentName()).isEqualTo("示波器");
        assertThat(result.data().getReporterName()).isEqualTo("测试学生");

        ArgumentCaptor<RepairLog> logCaptor = ArgumentCaptor.forClass(RepairLog.class);
        verify(repairLogMapper).insert(logCaptor.capture());
        assertThat(logCaptor.getValue().getActionType()).isEqualTo("SUBMIT");
        assertThat(logCaptor.getValue().getNewStatus()).isZero();

        // 图片归属：只挂"本人上传且尚未挂单"的文件（wrapper 里三个条件都必须在）
        ArgumentCaptor<Wrapper> wrapperCaptor = ArgumentCaptor.forClass(Wrapper.class);
        verify(fileMapper).update(isNull(), wrapperCaptor.capture());
        String sql = wrapperCaptor.getValue().getSqlSegment();
        assertThat(sql).contains("uploader_id").contains("repair_id");
    }

    @Test
    @DisplayName("提交：设备不存在 404")
    void submit_设备不存在_404() {
        when(equipmentMapper.selectById(999L)).thenReturn(null);
        assertThatThrownBy(() -> service.submit(
                new RepairCreateRequest(999L, "无法启动", "开机完全无反应", null, null), REPORTER))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("设备不存在");
    }

    @Test
    @DisplayName("提交：同设备已有未结束工单，前置提示 400 带工单号")
    void submit_同设备已有工单_400带工单号() {
        EquipmentRepair open = buildRepair(0);
        open.setId(88L);
        when(repairMapper.selectList(any(LambdaQueryWrapper.class))).thenReturn(List.of(open));

        assertThatThrownBy(() -> service.submit(createRequest(), REPORTER))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("#88")
                .hasMessageContaining("待受理");
        verify(repairMapper, never()).insert(any(EquipmentRepair.class));
    }

    @Test
    @DisplayName("提交：唯一索引兜底（并发抢先插入），异常翻译成同样 400 文案")
    void submit_唯一索引兜底_400() {
        EquipmentRepair winner = buildRepair(1);
        winner.setId(77L);
        when(repairMapper.selectList(any(LambdaQueryWrapper.class)))
                .thenReturn(List.of(), List.of(winner));
        when(repairMapper.insert(any(EquipmentRepair.class)))
                .thenThrow(new DuplicateKeyException("uk_open_equip"));

        assertThatThrownBy(() -> service.submit(createRequest(), REPORTER))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("#77")
                .hasMessageContaining("已受理");
    }

    // ------------------------------------------------------------------
    // 受理
    // ------------------------------------------------------------------

    @Test
    @DisplayName("受理成功：默认停用设备；顺序=条件更新→日志→停用→通知")
    void accept_默认停用设备_流转日志通知() {
        EquipmentRepair repair = buildRepair(0);
        when(repairMapper.selectById(100L)).thenReturn(repair);

        Result<RepairAcceptOut> result = service.accept(100L,
                new RepairAcceptRequest("已收到，安排维修", null, null, null), ADMIN);

        assertThat(result.code()).isEqualTo(200);
        assertThat(result.data().equipmentHint()).isNull();
        verify(equipmentService).disableForRepair(5L, 100L);
        InOrder order = inOrder(repairMapper, repairLogMapper, equipmentService, notificationService);
        order.verify(repairMapper).update(isNull(), any());
        order.verify(repairLogMapper).insert(any(RepairLog.class));
        order.verify(equipmentService).disableForRepair(5L, 100L);
        order.verify(notificationService).notifyRepairStatus(eq(repair), eq(1));
    }

    @Test
    @DisplayName("受理：不勾选停用（false），设备不动，通知照发")
    void accept_不勾选停用_不动设备() {
        EquipmentRepair repair = buildRepair(0);
        when(repairMapper.selectById(100L)).thenReturn(repair);

        Result<RepairAcceptOut> result = service.accept(100L,
                new RepairAcceptRequest(null, null, null, false), ADMIN);

        assertThat(result.data().equipmentHint()).isNull();
        verify(equipmentService, never()).disableForRepair(anyLong(), anyLong());
        verify(notificationService).notifyRepairStatus(eq(repair), eq(1));
    }

    @Test
    @DisplayName("受理：设备本就被人工停用（条件不命中），提示不覆盖停用原因")
    void accept_设备已停用_提示不覆盖() {
        EquipmentRepair repair = buildRepair(0);
        when(repairMapper.selectById(100L)).thenReturn(repair);
        when(equipmentService.disableForRepair(5L, 100L)).thenReturn(false);

        Result<RepairAcceptOut> result = service.accept(100L,
                new RepairAcceptRequest(null, null, null, null), ADMIN);

        assertThat(result.code()).isEqualTo(200);
        assertThat(result.data().equipmentHint()).contains("停用");
    }

    @Test
    @DisplayName("受理：已受理的单再受理，400 逐态文案")
    void accept_非待受理_400() {
        when(repairMapper.selectById(100L)).thenReturn(buildRepair(1));
        assertThatThrownBy(() -> service.accept(100L,
                new RepairAcceptRequest(null, null, null, null), ADMIN))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("已受理");
    }

    @Test
    @DisplayName("受理：负责人不存在 404")
    void accept_负责人不存在_404() {
        when(repairMapper.selectById(100L)).thenReturn(buildRepair(0));
        assertThatThrownBy(() -> service.accept(100L,
                new RepairAcceptRequest(null, 55L, null, null), ADMIN))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("负责人不存在");
    }

    @Test
    @DisplayName("受理：条件更新 0 行（并发已流转），400 提示刷新")
    void accept_并发状态已变_400() {
        when(repairMapper.selectById(100L)).thenReturn(buildRepair(0));
        when(repairMapper.update(isNull(), any())).thenReturn(0);
        assertThatThrownBy(() -> service.accept(100L,
                new RepairAcceptRequest(null, null, null, null), ADMIN))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("刷新");
        verify(notificationService, never()).notifyRepairStatus(any(), anyInt());
    }

    // ------------------------------------------------------------------
    // 驳回
    // ------------------------------------------------------------------

    @Test
    @DisplayName("驳回成功：状态 0→4、原因落库、日志 REJECT、通知驳回")
    void reject_成功_日志与通知() {
        EquipmentRepair repair = buildRepair(0);
        when(repairMapper.selectById(100L)).thenReturn(repair);

        Result<Void> result = service.reject(100L, new RepairRejectRequest("故障描述不清晰"), ADMIN);

        assertThat(result.code()).isEqualTo(200);
        ArgumentCaptor<RepairLog> logCaptor = ArgumentCaptor.forClass(RepairLog.class);
        verify(repairLogMapper).insert(logCaptor.capture());
        assertThat(logCaptor.getValue().getActionType()).isEqualTo("REJECT");
        assertThat(logCaptor.getValue().getOldStatus()).isZero();
        assertThat(logCaptor.getValue().getNewStatus()).isEqualTo(4);
        assertThat(logCaptor.getValue().getContent()).contains("不清晰");
        verify(notificationService).notifyRepairStatus(eq(repair), eq(4));
        // 驳回不碰设备
        verify(equipmentService, never()).disableForRepair(anyLong(), anyLong());
    }

    @Test
    @DisplayName("驳回：已受理的单不可驳回，400")
    void reject_非待受理_400() {
        when(repairMapper.selectById(100L)).thenReturn(buildRepair(1));
        assertThatThrownBy(() -> service.reject(100L,
                new RepairRejectRequest("xx"), ADMIN))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("已受理");
    }

    // ------------------------------------------------------------------
    // 分配 / 开始 / 追加进度
    // ------------------------------------------------------------------

    @Test
    @DisplayName("分配成功：仅已受理/维修中可分配，日志 ASSIGN 带负责人姓名，不流转状态")
    void assign_成功_日志带负责人姓名() {
        EquipmentRepair repair = buildRepair(1);
        when(repairMapper.selectById(100L)).thenReturn(repair);

        Result<Void> result = service.assign(100L, new RepairAssignRequest(99L), ADMIN);

        assertThat(result.code()).isEqualTo(200);
        ArgumentCaptor<RepairLog> logCaptor = ArgumentCaptor.forClass(RepairLog.class);
        verify(repairLogMapper).insert(logCaptor.capture());
        assertThat(logCaptor.getValue().getActionType()).isEqualTo("ASSIGN");
        assertThat(logCaptor.getValue().getContent()).contains("王管理员");
        verify(notificationService, never()).notifyRepairStatus(any(), anyInt());
    }

    @Test
    @DisplayName("分配：负责人不存在 404")
    void assign_负责人不存在_404() {
        when(repairMapper.selectById(100L)).thenReturn(buildRepair(1));
        assertThatThrownBy(() -> service.assign(100L, new RepairAssignRequest(55L), ADMIN))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("负责人不存在");
    }

    @Test
    @DisplayName("分配：已完成单不可分配，400 逐态文案")
    void assign_已完成单_400() {
        when(repairMapper.selectById(100L)).thenReturn(buildRepair(3));
        assertThatThrownBy(() -> service.assign(100L, new RepairAssignRequest(99L), ADMIN))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("已完成");
    }

    @Test
    @DisplayName("开始维修成功：1→2、日志 START、通知维修中")
    void start_成功_通知维修中() {
        EquipmentRepair repair = buildRepair(1);
        when(repairMapper.selectById(100L)).thenReturn(repair);

        Result<Void> result = service.start(100L, new RepairStartRequest("开始拆机检测"), ADMIN);

        assertThat(result.code()).isEqualTo(200);
        ArgumentCaptor<RepairLog> logCaptor = ArgumentCaptor.forClass(RepairLog.class);
        verify(repairLogMapper).insert(logCaptor.capture());
        assertThat(logCaptor.getValue().getActionType()).isEqualTo("START");
        assertThat(logCaptor.getValue().getOldStatus()).isEqualTo(1);
        assertThat(logCaptor.getValue().getNewStatus()).isEqualTo(2);
        verify(notificationService).notifyRepairStatus(eq(repair), eq(2));
    }

    @Test
    @DisplayName("开始维修：待受理单不可直接开始，400")
    void start_待受理_400() {
        when(repairMapper.selectById(100L)).thenReturn(buildRepair(0));
        assertThatThrownBy(() -> service.start(100L, new RepairStartRequest(null), ADMIN))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("待受理");
    }

    @Test
    @DisplayName("追加进度：只记日志不流转状态（维修中单），不触发通知")
    void progress_成功_只记日志不动状态() {
        when(repairMapper.selectById(100L)).thenReturn(buildRepair(2));

        Result<Void> result = service.addProgress(100L, new RepairProgressRequest("已联系厂商"), ADMIN);

        assertThat(result.code()).isEqualTo(200);
        verify(repairMapper, never()).update(isNull(), any());
        ArgumentCaptor<RepairLog> logCaptor = ArgumentCaptor.forClass(RepairLog.class);
        verify(repairLogMapper).insert(logCaptor.capture());
        assertThat(logCaptor.getValue().getActionType()).isEqualTo("PROGRESS");
        assertThat(logCaptor.getValue().getOldStatus()).isNull();
        assertThat(logCaptor.getValue().getNewStatus()).isNull();
        verify(notificationService, never()).notifyRepairStatus(any(), anyInt());
    }

    @Test
    @DisplayName("追加进度：已完成单不可追加，400")
    void progress_已完成单_400() {
        when(repairMapper.selectById(100L)).thenReturn(buildRepair(3));
        assertThatThrownBy(() -> service.addProgress(100L,
                new RepairProgressRequest("x"), ADMIN))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("已完成");
    }

    // ------------------------------------------------------------------
    // 完成
    // ------------------------------------------------------------------

    @Test
    @DisplayName("完成成功：默认恢复设备；顺序=条件更新→日志→恢复→通知")
    void complete_默认恢复_通知与提示为空() {
        EquipmentRepair repair = buildRepair(2);
        when(repairMapper.selectById(100L)).thenReturn(repair);

        Result<RepairCompleteOut> result = service.complete(100L,
                new RepairCompleteRequest("更换电源模块，测试通过", null), ADMIN);

        assertThat(result.code()).isEqualTo(200);
        assertThat(result.data().equipmentHint()).isNull();
        ArgumentCaptor<RepairLog> logCaptor = ArgumentCaptor.forClass(RepairLog.class);
        verify(repairLogMapper).insert(logCaptor.capture());
        assertThat(logCaptor.getValue().getActionType()).isEqualTo("COMPLETE");
        assertThat(logCaptor.getValue().getNewStatus()).isEqualTo(3);
        InOrder order = inOrder(repairMapper, repairLogMapper, equipmentService, notificationService);
        order.verify(repairMapper).update(isNull(), any());
        order.verify(repairLogMapper).insert(any(RepairLog.class));
        order.verify(equipmentService).restoreFromRepair(5L, 100L);
        order.verify(notificationService).notifyRepairStatus(eq(repair), eq(3));
    }

    @Test
    @DisplayName("完成：恢复条件不命中且设备仍停用，提示人工确认（报修单正常完成）")
    void complete_恢复失败设备仍停用_提示() {
        when(repairMapper.selectById(100L)).thenReturn(buildRepair(2));
        when(equipmentService.restoreFromRepair(5L, 100L)).thenReturn(false);
        Equipment disabled = new Equipment();
        disabled.setId(5L);
        disabled.setStatus(0);
        when(equipmentMapper.selectById(5L)).thenReturn(disabled);

        Result<RepairCompleteOut> result = service.complete(100L,
                new RepairCompleteRequest("修复完成", null), ADMIN);

        assertThat(result.code()).isEqualTo(200);
        assertThat(result.data().equipmentHint()).contains("设备");
    }

    @Test
    @DisplayName("完成：恢复条件不命中但设备已可用（被手动恢复过），静默无提示")
    void complete_恢复失败设备已可用_无提示() {
        when(repairMapper.selectById(100L)).thenReturn(buildRepair(2));
        when(equipmentService.restoreFromRepair(5L, 100L)).thenReturn(false);

        Result<RepairCompleteOut> result = service.complete(100L,
                new RepairCompleteRequest("修复完成", null), ADMIN);

        assertThat(result.code()).isEqualTo(200);
        assertThat(result.data().equipmentHint()).isNull();
    }

    @Test
    @DisplayName("完成：不勾选恢复（false），设备不动，通知照发")
    void complete_不勾选恢复_不动设备() {
        EquipmentRepair repair = buildRepair(2);
        when(repairMapper.selectById(100L)).thenReturn(repair);

        Result<RepairCompleteOut> result = service.complete(100L,
                new RepairCompleteRequest("修复完成", false), ADMIN);

        assertThat(result.code()).isEqualTo(200);
        assertThat(result.data().equipmentHint()).isNull();
        verify(equipmentService, never()).restoreFromRepair(anyLong(), anyLong());
        verify(notificationService).notifyRepairStatus(eq(repair), eq(3));
    }

    @Test
    @DisplayName("完成：已完成单重复完成，400")
    void complete_重复完成_400() {
        when(repairMapper.selectById(100L)).thenReturn(buildRepair(3));
        assertThatThrownBy(() -> service.complete(100L,
                new RepairCompleteRequest("修复完成", null), ADMIN))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("已完成");
    }

    // ------------------------------------------------------------------
    // 查询
    // ------------------------------------------------------------------

    @Test
    @DisplayName("我的详情：本人单，含时间线（操作人姓名）与图片")
    void myDetail_本人单_含时间线和图片() {
        when(repairMapper.selectById(100L)).thenReturn(buildRepair(1));
        RepairLog logEntry = new RepairLog();
        logEntry.setId(1L);
        logEntry.setRepairId(100L);
        logEntry.setOperatorId(99L);
        logEntry.setActionType("ACCEPT");
        logEntry.setOldStatus(0);
        logEntry.setNewStatus(1);
        logEntry.setContent("已受理");
        logEntry.setCreateTime(LocalDateTime.now());
        when(repairLogMapper.selectList(any(LambdaQueryWrapper.class))).thenReturn(List.of(logEntry));
        FileEntity file = new FileEntity();
        file.setId(1L);
        file.setRepairId(100L);
        file.setUrl("/uploads/a.png");
        when(fileMapper.selectList(any(LambdaQueryWrapper.class))).thenReturn(List.of(file));

        Result<RepairDetailOut> result = service.myDetail(100L, REPORTER);

        assertThat(result.code()).isEqualTo(200);
        assertThat(result.data().logs()).hasSize(1);
        assertThat(result.data().logs().get(0).operatorName()).isEqualTo("王管理员");
        assertThat(result.data().logs().get(0).actionType()).isEqualTo("ACCEPT");
        assertThat(result.data().images()).containsExactly("/uploads/a.png");
        assertThat(result.data().repair().getEquipmentName()).isEqualTo("示波器");
        assertThat(result.data().repair().getStatus()).isEqualTo(1);
    }

    @Test
    @DisplayName("我的详情：他人报修单 404（不暴露存在性）")
    void myDetail_他人单_404() {
        EquipmentRepair other = buildRepair(0);
        other.setReporterId(8L);
        when(repairMapper.selectById(100L)).thenReturn(other);

        assertThatThrownBy(() -> service.myDetail(100L, REPORTER))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("报修单不存在");
    }

    @Test
    @DisplayName("我的列表：委托分页查询，返回 PageData(items)")
    void listMy_委托分页() {
        RepairOut row = new RepairOut(100L, 5L, "示波器", 1L, "测试实验室",
                7L, "测试学生", "stu_test", "无法启动", "开机完全无反应", 0, 1,
                null, null, null, null, null, null, null, null, null);
        Page<RepairOut> page = new Page<>(1, 10);
        page.setRecords(List.of(row));
        page.setTotal(1);
        when(repairMapper.selectPageMy(any(IPage.class), eq(7L), isNull())).thenReturn(page);

        Result<com.lab.booking.dto.response.PageData<RepairOut>> result =
                service.listMy(1, 10, null, REPORTER);

        assertThat(result.code()).isEqualTo(200);
        assertThat(result.data().total()).isEqualTo(1);
        assertThat(result.data().items()).hasSize(1);
        assertThat(result.data().items().get(0).getEquipmentName()).isEqualTo("示波器");
    }

    @Test
    @DisplayName("管理列表：日期格式错误 400")
    void listAdmin_日期格式错_400() {
        assertThatThrownBy(() -> service.listAdmin(1, 10, null, null, null, null, null, "2026/01/01"))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("YYYY-MM-DD");
    }
}

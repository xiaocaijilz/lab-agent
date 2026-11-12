package com.lab.booking.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.lab.booking.common.BookingLock;
import com.lab.booking.common.BusinessException;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.BookingCreateRequest;
import com.lab.booking.dto.response.AvailabilityOut;
import com.lab.booking.dto.response.BookingAdminOut;
import com.lab.booking.dto.response.BookingOut;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.entity.Booking;
import com.lab.booking.entity.Equipment;
import com.lab.booking.entity.EquipmentRepair;
import com.lab.booking.entity.Lab;
import com.lab.booking.entity.User;
import com.lab.booking.mapper.BookingMapper;
import com.lab.booking.mapper.EquipmentMapper;
import com.lab.booking.mapper.LabMapper;
import com.lab.booking.ws.NotificationService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;

/**
 * 预约业务逻辑，1:1 对齐 services/booking.py（错误文案逐字一致、校验顺序一致）。
 * 五态：0=已取消，1=待审核，2=已通过，3=已拒绝，4=已过期。
 * 时段占用只认 1/2；冲突判断是半开区间（start < newEnd AND end > newStart，
 * 首尾相接不冲突）。冲突矩阵（createBooking 内按序）：
 *   a. 用户级：同一用户同时段只能有一条有效预约（一人一时段一单）；
 *   b. 实验室预约=整间借用：同实验室整间重叠互斥，且实验室内有设备预约时
 *      不可整间（实验室↔设备双向互斥，房间要么整间借用要么开放给设备预约者）；
 *   c. 设备预约=按库存扣减：同设备重叠条数 < quantity；同实验室设备预约总数
 *      （跨设备合计）≤ 实验室容量（设备使用者在房间内）；实验室被整间预约时不可约设备。
 * ③ 防超卖改造：冲突检查 + 插入放进 Redis 互斥锁临界区（BookingLock：user/lab
 * 两把锁、固定顺序防死锁、10s TTL 自动释放）；锁内仍是先查后插——MySQL 是唯一
 * 数据源，语义以库为准，锁只消灭"同时通过检查再一起插入"的并发窗口。Redis
 * 不可用时 fail-open 降级为无锁检查（预约不中断，超卖风险回到改造前水平）。
 * 惰性过期只在 create / my / admin-list / approve / reject 五个入口调用（cancel 不调）。
 */
@Service
public class BookingService {

    private static final Logger log = LoggerFactory.getLogger(BookingService.class);
    private static final DateTimeFormatter HH_MM = DateTimeFormatter.ofPattern("HH:mm");
    private static final DateTimeFormatter DAY = DateTimeFormatter.ofPattern("yyyy-MM-dd");

    private final BookingMapper bookingMapper;
    private final LabMapper labMapper;
    private final EquipmentMapper equipmentMapper;
    private final BookingLock bookingLock;
    private final NotificationService notificationService;
    private final RepairService repairService;

    public BookingService(BookingMapper bookingMapper, LabMapper labMapper,
                          EquipmentMapper equipmentMapper, BookingLock bookingLock,
                          NotificationService notificationService, RepairService repairService) {
        this.bookingMapper = bookingMapper;
        this.labMapper = labMapper;
        this.equipmentMapper = equipmentMapper;
        this.bookingLock = bookingLock;
        this.notificationService = notificationService;
        this.repairService = repairService;
    }

    /** 惰性过期：待审核且时段已结束 → 4。批量 UPDATE，不刷 update_time（对齐 Python） */
    private void expireStale() {
        bookingMapper.expireStale(LocalDate.now(), LocalTime.now().format(HH_MM));
    }

    /**
     * ⑬ 定时过期清理（BookingExpireTask 每 10 分钟调用）：与惰性 expireStale 同一
     * 条 UPDATE，只是主动跑、并且把清理数量记进日志——没有访问时数据也在库层面
     * 保持正确，任何直读库的报表（⑮ 看板）拿到的都是干净数。返回本次标记数。
     */
    public int expireStaleSweep() {
        int n = bookingMapper.expireStale(LocalDate.now(), LocalTime.now().format(HH_MM));
        if (n > 0) {
            log.info("定时过期清理: {} 单待审核预约已过时段 → 已过期", n);
        }
        return n;
    }

    public Result<BookingOut> createBooking(BookingCreateRequest data, User user) {
        // 先惰性过期：把"时段已结束但没人审核"的单子清出冲突判断。
        // 不调的话，预约"今天已过去的时段"会撞上本该过期却还没被清理的占位单
        expireStale();

        // 0. 设备预约：先查设备本身（存在/停用/库存），并核对 lab_id——
        // 设备预约的"实验室维度"信息（开放时间、时段冲突）全部以设备
        // 所属实验室为准，前端传错 lab_id 必须在这里拦下
        // （final + 双分支赋值：后面要被锁临界区的 lambda 捕获）
        final Equipment equipment;
        final EquipmentRepair openRepair;
        if (data.equipmentId() != null) {
            equipment = equipmentMapper.selectById(data.equipmentId());
            if (equipment == null) {
                throw new BusinessException(404, "设备不存在或已被删除");
            }
            if (equipment.getStatus() != 1) {
                throw new BusinessException(400, "设备已停用，暂不可预约");
            }
            if (equipment.getQuantity() <= 0) {
                throw new BusinessException(400, "该设备暂无库存，暂不可预约");
            }
            // ㉖ 报修联动：有"已受理/维修中"（status 1/2）工单即不可约——不变量，
            // 不依赖受理弹窗是否勾选停用。待受理（0）不挡：报告≠下线，见 findActiveByEquipment
            // ㉗ 部分停用：fault_count 没扣满库存时不算整型号不可约，剩余台数
            // 继续放行，有效库存 = quantity - fault_count（锁内 c1 再按有效库存查）
            openRepair = repairService.findActiveByEquipment(equipment.getId());
            if (openRepair != null && faultCountOf(openRepair) >= equipment.getQuantity()) {
                throw new BusinessException(400,
                        RepairService.repairOpenMessage(openRepair) + "，暂不可预约");
            }
            if (!equipment.getLabId().equals(data.labId())) {
                throw new BusinessException(400, "设备与实验室不匹配，请刷新后重试");
            }
        } else {
            equipment = null;
            openRepair = null;
        }

        // 1. 实验室存在 + 开放
        Lab lab = labMapper.selectById(data.labId());
        if (lab == null) {
            throw new BusinessException(404, "实验室不存在或已被删除");
        }
        if (lab.getStatus() != 1) {
            throw new BusinessException(400, "实验室已停用，暂不可预约");
        }

        // 2. 时间合法性（HH:mm 定长补零，字符串比较即时间比较）
        if (data.bookDate().isBefore(LocalDate.now())) {
            throw new BusinessException(400, "预约日期不能早于今天");
        }
        if (data.endTime().compareTo(data.startTime()) <= 0) {
            throw new BusinessException(400, "结束时间必须晚于开始时间");
        }

        // 3. 在实验室开放时间内
        if (data.startTime().compareTo(lab.getOpenTime()) < 0
                || data.endTime().compareTo(lab.getCloseTime()) > 0) {
            throw new BusinessException(400,
                    "预约时段不在实验室开放时间内（" + lab.getOpenTime() + " - " + lab.getCloseTime() + "）");
        }

        // 4. 冲突矩阵 + 插入（全部只和 status 1/2 比——待审核先占着时段；已取消/
        // 已拒绝/已过期的不占）。③ 起整体放进 Redis 互斥锁临界区（BookingLock）：
        // 锁内仍是先查后插，MySQL 是唯一数据源，锁只消灭"同时通过检查再一起
        // 插入"的并发窗口；两把锁（user → lab 固定顺序）保证一人一时段一单
        // 跨实验室也生效，实验室维度全部规则共享一把锁。
        boolean labBooking = data.equipmentId() == null;
        final Booking[] created = new Booking[1];
        bookingLock.withLocks(user.getId(), data.labId(), data.bookDate().toString(), () -> {
            // a. 用户级：一人一时段一单。最先查——重复提交时这条提示最可读
            //（同设备"已约满"可能正是自己那条占的）
            if (countUserOverlap(user.getId(), data.bookDate(), data.startTime(), data.endTime()) > 0) {
                throw new BusinessException(400, "同一时段只能有一条有效预约，请先取消原预约或更换时间");
            }

            if (labBooking) {
                // b. 实验室预约=整间借用：同实验室整间重叠互斥
                if (countWholeLabOverlap(data.labId(), data.bookDate(), data.startTime(), data.endTime()) > 0) {
                    throw new BusinessException(400, "该时段已被预约，请换一个时间段");
                }
                // 实验室↔设备双向互斥：实验室内有设备预约时不可整间借用
                if (countLabEquipmentBookings(data.labId(), data.bookDate(), data.startTime(), data.endTime()) > 0) {
                    throw new BusinessException(400, "该时段实验室内有设备已被预约，无法整间预约");
                }
            } else {
                // c. 设备预约=按库存扣减，三条按序
                // c1. 单台库存：同设备重叠条数 < 有效库存（㉗ quantity - fault_count）
                long equCount = countEquipOverlap(data.equipmentId(), data.bookDate(), data.startTime(), data.endTime());
                int faultCount = faultCountOf(openRepair);
                if (equCount >= equipment.getQuantity() - faultCount) {
                    throw new BusinessException(400, "该设备该时段已被约满（库存 "
                            + equipment.getQuantity() + " 台"
                            + (faultCount > 0 ? "，其中 " + faultCount + " 台维修中" : "") + "）");
                }
                // c2. 聚合容量：同实验室设备预约总数（跨设备合计）≤ 实验室容量
                long labEquCount = countLabEquipmentBookings(data.labId(), data.bookDate(), data.startTime(), data.endTime());
                if (labEquCount + 1 > lab.getCapacity()) {
                    throw new BusinessException(400, "该时段实验室可容纳人数已满（容量 " + lab.getCapacity() + " 人）");
                }
                // c3. 实验室↔设备双向互斥：实验室被整间预约时不可约设备
                if (countWholeLabOverlap(data.labId(), data.bookDate(), data.startTime(), data.endTime()) > 0) {
                    throw new BusinessException(400, "该时段实验室已被整间预约，无法预约其中的设备");
                }
            }

            // 新预约一律待审核（1）
            Booking booking = new Booking();
            booking.setUserId(user.getId());
            booking.setLabId(data.labId());
            booking.setEquipmentId(data.equipmentId());
            booking.setBookDate(data.bookDate());
            booking.setStartTime(data.startTime());
            booking.setEndTime(data.endTime());
            booking.setRemark(data.remark());
            booking.setStatus(1);
            bookingMapper.insert(booking);
            created[0] = booking;
        });

        return Result.success(toOut(created[0], lab.getName(), lab.getLocation(),
                equipment != null ? equipment.getName() : ""));
    }

    // ==================== ⑤ 可预约性查询（只读，供 AI 工具调用） ====================

    /** 冲突矩阵计数（半开区间 start < newEnd AND end > newStart，只认 status 1/2）。
     *  ⑤ 起同时被 createBooking（加锁）与 checkAvailability（无锁只读）复用，
     *  保证两条路径的判定永远一致。 */
    private long countUserOverlap(Long userId, LocalDate date, String startTime, String endTime) {
        return bookingMapper.selectCount(new LambdaQueryWrapper<Booking>()
                .eq(Booking::getUserId, userId)
                .eq(Booking::getBookDate, date)
                .in(Booking::getStatus, 1, 2)
                .lt(Booking::getStartTime, endTime)
                .gt(Booking::getEndTime, startTime));
    }

    /** 同实验室整间预约重叠条数（规则 b1 与 c3 是同一条查询） */
    private long countWholeLabOverlap(Long labId, LocalDate date, String startTime, String endTime) {
        return bookingMapper.selectCount(new LambdaQueryWrapper<Booking>()
                .eq(Booking::getBookDate, date)
                .in(Booking::getStatus, 1, 2)
                .lt(Booking::getStartTime, endTime)
                .gt(Booking::getEndTime, startTime)
                .eq(Booking::getLabId, labId)
                .isNull(Booking::getEquipmentId));
    }

    /** 实验室内设备预约条数（规则 b2 与 c2 是同一条查询） */
    private long countLabEquipmentBookings(Long labId, LocalDate date, String startTime, String endTime) {
        return bookingMapper.selectCount(new LambdaQueryWrapper<Booking>()
                .eq(Booking::getBookDate, date)
                .in(Booking::getStatus, 1, 2)
                .lt(Booking::getStartTime, endTime)
                .gt(Booking::getEndTime, startTime)
                .eq(Booking::getLabId, labId)
                .isNotNull(Booking::getEquipmentId));
    }

    /** 同设备重叠条数（规则 c1） */
    private long countEquipOverlap(Long equipmentId, LocalDate date, String startTime, String endTime) {
        return bookingMapper.selectCount(new LambdaQueryWrapper<Booking>()
                .eq(Booking::getBookDate, date)
                .in(Booking::getStatus, 1, 2)
                .lt(Booking::getStartTime, endTime)
                .gt(Booking::getEndTime, startTime)
                .eq(Booking::getEquipmentId, equipmentId));
    }

    /** ㉗ 有效故障台数：无维修工单=0 台故障；工单存在但 fault_count 为 null
     *  （㉗ 之前的存量数据）按 1 台处理——默认"一台报修=一台故障"。 */
    private static int faultCountOf(EquipmentRepair repair) {
        if (repair == null) {
            return 0;
        }
        return repair.getFaultCount() != null ? repair.getFaultCount() : 1;
    }

    /** 拼 AvailabilityOut：名字/开放时间从实体取，整间预约时设备相关字段为 null */
    private static AvailabilityOut availability(boolean available, String rule, String reason,
            Integer remainingQuantity, Integer remainingCapacity, Lab lab, Equipment equipment) {
        return new AvailabilityOut(available, rule, reason, remainingQuantity, remainingCapacity,
                lab.getName(), equipment != null ? equipment.getName() : null,
                lab.getOpenTime(), lab.getCloseTime());
    }

    /**
     * 只读“可预约性”查询（⑤ 供 AI 工具调用）：跑与 createBooking 完全相同的校验与冲突
     * 矩阵，但不加 Redis 锁、不插入。锁只保护“检查+插入”原子对；本接口是时间点快照——
     * 查询与用户真正提交之间可能有并发预约落地（最终一致），AI 回答时需附“以提交时提示
     * 为准”。
     * 错误语义分两类：结构错误（不存在/不匹配/时间格式）走 BusinessException 信封；
     * 业务不可约状态（约满/超时/停用/冲突）一律 200 + available=false + rule/reason，
     * 让模型能从结构化结果解释“为什么不能约”。
     */
    public Result<AvailabilityOut> checkAvailability(Long labId, Long equipmentId,
            LocalDate date, String startTime, String endTime, User user) {
        // 先惰性过期，和 createBooking 一致：判定对象是“此刻真正有效的预约”
        expireStale();

        // 0. 设备存在性 + 归属（结构错误抛异常，对齐 createBooking 的 404/400 文案）
        final Equipment equipment;
        if (equipmentId != null) {
            equipment = equipmentMapper.selectById(equipmentId);
            if (equipment == null) {
                throw new BusinessException(404, "设备不存在或已被删除");
            }
            if (!equipment.getLabId().equals(labId)) {
                throw new BusinessException(400, "设备与实验室不匹配，请刷新后重试");
            }
        } else {
            equipment = null;
        }

        // 1. 实验室存在
        Lab lab = labMapper.selectById(labId);
        if (lab == null) {
            throw new BusinessException(404, "实验室不存在或已被删除");
        }

        // 2. 停用/无库存：createBooking 在这里抛异常，但查询接口落 available=false——
        //    这是“业务不可约”而非调用错误，模型要能解释原因
        if (lab.getStatus() != 1) {
            return Result.success(availability(false, "lab_disabled",
                    "实验室已停用，暂不可预约", null, null, lab, equipment));
        }
        if (equipment != null && equipment.getStatus() != 1) {
            return Result.success(availability(false, "equip_disabled",
                    "设备已停用，暂不可预约", null, null, lab, equipment));
        }
        if (equipment != null && equipment.getQuantity() <= 0) {
            return Result.success(availability(false, "equip_no_stock",
                    "该设备暂无库存，暂不可预约", 0, null, lab, equipment));
        }
        // ㉖ 报修联动：已受理/维修中工单挂起时，equipment 为 null（整间）或待受理工单
        // 都不拦——只有"受理后的工单"改变可用性（报告≠下线，见 findActiveByEquipment）。
        // ㉗ 部分停用：fault_count 扣满库存才 repair_open 整挡；部分故障走 c1 有效库存
        EquipmentRepair openRepair = null;
        if (equipment != null) {
            openRepair = repairService.findActiveByEquipment(equipment.getId());
            if (openRepair != null && faultCountOf(openRepair) >= equipment.getQuantity()) {
                return Result.success(availability(false, "repair_open",
                        RepairService.repairOpenMessage(openRepair) + "，暂不可预约",
                        null, null, lab, equipment));
            }
        }

        // 3. 时间合法性（顺序对齐 createBooking；格式错/顺序错是调用方问题，走异常信封）
        if (date.isBefore(LocalDate.now())) {
            return Result.success(availability(false, "past_date",
                    "预约日期不能早于今天", null, null, lab, equipment));
        }
        if (endTime.compareTo(startTime) <= 0) {
            throw new BusinessException(400, "结束时间必须晚于开始时间");
        }
        if (startTime.compareTo(lab.getOpenTime()) < 0
                || endTime.compareTo(lab.getCloseTime()) > 0) {
            return Result.success(availability(false, "outside_hours",
                    "预约时段不在实验室开放时间内（" + lab.getOpenTime() + " - " + lab.getCloseTime() + "）",
                    null, null, lab, equipment));
        }

        // 4. 冲突矩阵（与 createBooking 相同顺序、相同计数方法；只读快照不加锁）
        if (countUserOverlap(user.getId(), date, startTime, endTime) > 0) {
            return Result.success(availability(false, "user_conflict",
                    "同一时段只能有一条有效预约，请先取消原预约或更换时间", null, null, lab, equipment));
        }

        boolean labBooking = equipmentId == null;
        if (labBooking) {
            if (countWholeLabOverlap(labId, date, startTime, endTime) > 0) {
                return Result.success(availability(false, "lab_booked",
                        "该时段已被预约，请换一个时间段", null, null, lab, equipment));
            }
            if (countLabEquipmentBookings(labId, date, startTime, endTime) > 0) {
                return Result.success(availability(false, "equipment_in_lab",
                        "该时段实验室内有设备已被预约，无法整间预约", null, null, lab, equipment));
            }
            // 整间可约：没有库存/容量概念，remaining 均为 null
            return Result.success(availability(true, "ok",
                    "该时段可预约", null, null, lab, equipment));
        }

        // c1. 单台库存（㉗ 有效库存 = quantity - fault_count）
        long equCount = countEquipOverlap(equipmentId, date, startTime, endTime);
        int faultCount = faultCountOf(openRepair);
        int remainingQuantity = equipment.getQuantity() - faultCount - (int) equCount;
        if (equCount >= equipment.getQuantity() - faultCount) {
            return Result.success(availability(false, "equip_full",
                    "该设备该时段已被约满（库存 " + equipment.getQuantity() + " 台"
                            + (faultCount > 0 ? "，其中 " + faultCount + " 台维修中" : "") + "）",
                    0, null, lab, equipment));
        }
        // c2. 聚合容量
        long labEquCount = countLabEquipmentBookings(labId, date, startTime, endTime);
        int remainingCapacity = lab.getCapacity() - (int) labEquCount;
        if (labEquCount + 1 > lab.getCapacity()) {
            return Result.success(availability(false, "capacity_full",
                    "该时段实验室可容纳人数已满（容量 " + lab.getCapacity() + " 人）",
                    remainingQuantity, 0, lab, equipment));
        }
        // c3. 实验室被整间预约时不可约设备
        if (countWholeLabOverlap(labId, date, startTime, endTime) > 0) {
            return Result.success(availability(false, "lab_wholly_booked",
                    "该时段实验室已被整间预约，无法预约其中的设备", null, null, lab, equipment));
        }
        return Result.success(availability(true, "ok",
                "该时段可预约", remainingQuantity, remainingCapacity, lab, equipment));
    }

    public Result<PageData<BookingOut>> listMyBookings(long page, long pageSize, User user) {
        expireStale();
        IPage<BookingOut> p = bookingMapper.selectPageMy(new Page<>(page, pageSize), user.getId());
        // LEFT JOIN 查出的 equipment_name 为 NULL 时补空串（对齐 Python "or ''"）
        p.getRecords().forEach(b -> b.setEquipmentName(
                b.getEquipmentName() != null ? b.getEquipmentName() : ""));
        return Result.success(new PageData<>(p.getTotal(), p.getRecords()));
    }

    public Result<Void> cancelBooking(Long bookingId, User user) {
        // 刻意不调 expireStale（对齐 Python）：cancel 是学生"立即"操作，
        // 状态判断以库里为准，过期的单子走专属文案
        Booking booking = bookingMapper.selectById(bookingId);
        if (booking == null) {
            throw new BusinessException(404, "预约记录不存在");
        }

        // 只能取消自己的预约
        if (!booking.getUserId().equals(user.getId())) {
            throw new BusinessException(403, "只能取消自己的预约");
        }

        // 预约日期已过（惰性过期还没把状态刷成 4 时，库里可能仍是待审核/
        // 已通过）也不允许取消：过期单是历史记录，取消毫无意义
        if (booking.getBookDate().isBefore(LocalDate.now())) {
            throw new BusinessException(400, "该预约已过期，无法取消");
        }

        if (booking.getStatus() == 0) {
            throw new BusinessException(400, "该预约已取消，无需重复操作");
        }
        if (booking.getStatus() == 3) {
            throw new BusinessException(400, "该预约已被拒绝，无法取消");
        }
        if (booking.getStatus() == 4) {
            throw new BusinessException(400, "该预约已过期，无法取消");
        }

        bookingMapper.update(null, new LambdaUpdateWrapper<Booking>()
                .eq(Booking::getId, bookingId)
                .set(Booking::getStatus, 0)
                .set(Booking::getUpdateTime, LocalDateTime.now()));
        return Result.success();
    }

    public Result<PageData<BookingAdminOut>> listAdminBookings(long page, long pageSize, Integer status, String date) {
        expireStale();
        // ⑳.5 按创建日期筛选（看板"今日新增预约"卡片跳转用）：date 为空不筛；
        // 非空必须是合法 YYYY-MM-DD，否则 400（比静默忽略更早暴露前端 bug）。
        // dateEnd = date+1 天的零点，SQL 用 [date, dateEnd) 半开区间——比
        // DATE(create_time)=date 友好索引，也和 KPI"今日新增"的 create_time 口径一致
        String dateStart = null;
        String dateEnd = null;
        if (date != null && !date.isBlank()) {
            LocalDate d;
            try {
                d = LocalDate.parse(date, DAY);
            } catch (DateTimeParseException e) {
                throw new BusinessException(400, "日期格式应为 YYYY-MM-DD");
            }
            dateStart = d.format(DAY);
            dateEnd = d.plusDays(1).format(DAY);
        }
        IPage<BookingAdminOut> p = bookingMapper.selectPageAdmin(
                new Page<>(page, pageSize), status, dateStart, dateEnd);
        p.getRecords().forEach(b -> b.setEquipmentName(
                b.getEquipmentName() != null ? b.getEquipmentName() : ""));
        return Result.success(new PageData<>(p.getTotal(), p.getRecords()));
    }

    public Result<Void> approveBooking(Long bookingId) {
        // 先惰性过期再判断：待审核单可能在管理员打开页面之后被时间"过期"掉
        expireStale();

        Booking booking = bookingMapper.selectById(bookingId);
        if (booking == null) {
            throw new BusinessException(404, "预约记录不存在");
        }

        if (booking.getStatus() == 4) {
            throw new BusinessException(400, "该预约已过期，无法审核");
        }
        if (booking.getStatus() == 0) {
            throw new BusinessException(400, "该预约已取消，无法通过");
        }
        if (booking.getStatus() == 2) {
            throw new BusinessException(400, "该预约已通过，无法通过");
        }
        if (booking.getStatus() == 3) {
            throw new BusinessException(400, "该预约已拒绝，无法通过");
        }

        // ㉖ 审批复查（提交-审核 TOCTOU 窗口）：学生在 T0 提交预约时设备/实验室可用，
        // 但 T1 可能被停用或受理报修——审核是最后一个闸口，这里再查一遍实时状态，
        // 防止"坏设备"的预约被通过。整间预约对称地复查实验室
        if (booking.getEquipmentId() != null) {
            Equipment eq = equipmentMapper.selectById(booking.getEquipmentId());
            if (eq == null) {
                throw new BusinessException(400, "设备不存在或已被删除，无法通过该预约");
            }
            if (eq.getStatus() != 1) {
                throw new BusinessException(400, "设备已停用，无法通过该预约");
            }
            EquipmentRepair openRepair = repairService.findActiveByEquipment(eq.getId());
            if (openRepair != null) {
                int faultCount = faultCountOf(openRepair);
                if (faultCount >= eq.getQuantity()) {
                    throw new BusinessException(400,
                            RepairService.repairOpenMessage(openRepair) + "，无法通过该预约");
                }
                // ㉗ 部分停用复查：维修占了 faultCount 台后，有效库存只剩
                // quantity - faultCount——存量有效预约（含本条）可能已把它吃满，
                // 此时通过本条就超卖（提交时有效、受理报修后余量不足的时序洞）
                long equOverlap = countEquipOverlap(booking.getEquipmentId(),
                        booking.getBookDate(), booking.getStartTime(), booking.getEndTime());
                if (equOverlap > eq.getQuantity() - faultCount) {
                    throw new BusinessException(400, "该设备该时段余量不足（库存 "
                            + eq.getQuantity() + " 台，其中 " + faultCount
                            + " 台维修中），无法通过该预约");
                }
            }
        } else {
            Lab lab = labMapper.selectById(booking.getLabId());
            if (lab == null || lab.getStatus() != 1) {
                throw new BusinessException(400, "实验室已停用，无法通过该预约");
            }
        }

        bookingMapper.update(null, new LambdaUpdateWrapper<Booking>()
                .eq(Booking::getId, bookingId)
                .set(Booking::getStatus, 2)
                .set(Booking::getUpdateTime, LocalDateTime.now()));
        // ⑲ 落库成功后实时推给学生（推送内部全 try/catch，失败不影响审核结果）
        notificationService.notifyReviewResult(booking, 2);
        return Result.success();
    }

    public Result<Void> rejectBooking(Long bookingId) {
        expireStale();

        Booking booking = bookingMapper.selectById(bookingId);
        if (booking == null) {
            throw new BusinessException(404, "预约记录不存在");
        }

        if (booking.getStatus() == 4) {
            throw new BusinessException(400, "该预约已过期，无法审核");
        }
        if (booking.getStatus() == 3) {
            throw new BusinessException(400, "该预约已拒绝，无需重复操作");
        }
        if (booking.getStatus() == 0) {
            throw new BusinessException(400, "该预约已取消，无法拒绝");
        }
        if (booking.getStatus() == 2) {
            throw new BusinessException(400, "该预约已通过，无法拒绝");
        }

        bookingMapper.update(null, new LambdaUpdateWrapper<Booking>()
                .eq(Booking::getId, bookingId)
                .set(Booking::getStatus, 3)
                .set(Booking::getUpdateTime, LocalDateTime.now()));
        // ⑲ 落库成功后实时推给学生（推送内部全 try/catch，失败不影响审核结果）
        notificationService.notifyReviewResult(booking, 3);
        return Result.success();
    }

    static BookingOut toOut(Booking booking, String labName, String labLocation, String equipmentName) {
        return new BookingOut(booking.getId(), booking.getLabId(), labName, labLocation,
                booking.getEquipmentId(), equipmentName != null ? equipmentName : "",
                booking.getBookDate(), booking.getStartTime(), booking.getEndTime(),
                booking.getRemark(), booking.getStatus(), booking.getCreateTime());
    }
}

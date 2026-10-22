package com.lab.booking.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.lab.booking.common.BusinessException;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.BookingCreateRequest;
import com.lab.booking.dto.response.BookingAdminOut;
import com.lab.booking.dto.response.BookingOut;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.entity.Booking;
import com.lab.booking.entity.Equipment;
import com.lab.booking.entity.Lab;
import com.lab.booking.entity.User;
import com.lab.booking.mapper.BookingMapper;
import com.lab.booking.mapper.EquipmentMapper;
import com.lab.booking.mapper.LabMapper;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.time.format.DateTimeFormatter;

/**
 * 预约业务逻辑，1:1 对齐 services/booking.py（错误文案逐字一致、校验顺序一致）。
 * 五态：0=已取消，1=待审核，2=已通过，3=已拒绝，4=已过期。
 * 时段占用只认 1/2；冲突判断是半开区间（start < newEnd AND end > newStart，
 * 首尾相接不冲突）；实验室预约只和同实验室的实验室预约比，设备预约只和
 * 同设备的预约比——两个维度互不冲突。
 * 惰性过期只在 create / my / admin-list / approve / reject 五个入口调用（cancel 不调）。
 */
@Service
public class BookingService {

    private static final DateTimeFormatter HH_MM = DateTimeFormatter.ofPattern("HH:mm");

    private final BookingMapper bookingMapper;
    private final LabMapper labMapper;
    private final EquipmentMapper equipmentMapper;

    public BookingService(BookingMapper bookingMapper, LabMapper labMapper, EquipmentMapper equipmentMapper) {
        this.bookingMapper = bookingMapper;
        this.labMapper = labMapper;
        this.equipmentMapper = equipmentMapper;
    }

    /** 惰性过期：待审核且时段已结束 → 4。批量 UPDATE，不刷 update_time（对齐 Python） */
    private void expireStale() {
        bookingMapper.expireStale(LocalDate.now(), LocalTime.now().format(HH_MM));
    }

    public Result<BookingOut> createBooking(BookingCreateRequest data, User user) {
        // 先惰性过期：把"时段已结束但没人审核"的单子清出冲突判断。
        // 不调的话，预约"今天已过去的时段"会撞上本该过期却还没被清理的占位单
        expireStale();

        // 0. 设备预约：先查设备本身（存在/停用/库存），并核对 lab_id——
        // 设备预约的"实验室维度"信息（开放时间、时段冲突）全部以设备
        // 所属实验室为准，前端传错 lab_id 必须在这里拦下
        Equipment equipment = null;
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
            if (!equipment.getLabId().equals(data.labId())) {
                throw new BusinessException(400, "设备与实验室不匹配，请刷新后重试");
            }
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

        // 4. 同维度时段冲突：只和 status 1/2（待审核/已通过）比——待审核先占着
        // 时段防止被约两次；已取消/已拒绝/已过期的不占。
        // 实验室预约（equipment_id IS NULL）只和同实验室的实验室预约比；
        // 设备预约只和同设备的预约比（设备只属一间实验室，无需再比 lab_id）
        boolean labBooking = data.equipmentId() == null;
        LambdaQueryWrapper<Booking> cw = new LambdaQueryWrapper<Booking>()
                .eq(Booking::getBookDate, data.bookDate())
                .in(Booking::getStatus, 1, 2)
                .lt(Booking::getStartTime, data.endTime())
                .gt(Booking::getEndTime, data.startTime())
                .eq(labBooking, Booking::getLabId, data.labId())
                .isNull(labBooking, Booking::getEquipmentId)
                .eq(!labBooking, Booking::getEquipmentId, data.equipmentId());
        if (bookingMapper.selectCount(cw) > 0) {
            throw new BusinessException(400, "该时段已被预约，请换一个时间段");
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

        return Result.success(toOut(booking, lab.getName(), lab.getLocation(),
                equipment != null ? equipment.getName() : ""));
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

    public Result<PageData<BookingAdminOut>> listAdminBookings(long page, long pageSize, Integer status) {
        expireStale();
        IPage<BookingAdminOut> p = bookingMapper.selectPageAdmin(new Page<>(page, pageSize), status);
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

        bookingMapper.update(null, new LambdaUpdateWrapper<Booking>()
                .eq(Booking::getId, bookingId)
                .set(Booking::getStatus, 2)
                .set(Booking::getUpdateTime, LocalDateTime.now()));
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
        return Result.success();
    }

    static BookingOut toOut(Booking booking, String labName, String labLocation, String equipmentName) {
        return new BookingOut(booking.getId(), booking.getLabId(), labName, labLocation,
                booking.getEquipmentId(), equipmentName != null ? equipmentName : "",
                booking.getBookDate(), booking.getStartTime(), booking.getEndTime(),
                booking.getRemark(), booking.getStatus(), booking.getCreateTime());
    }
}

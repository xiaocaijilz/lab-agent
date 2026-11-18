package com.lab.booking.controller;

import com.lab.booking.audit.AuditOperation;
import com.lab.booking.common.Result;
import com.lab.booking.dto.request.BookingCreateRequest;
import com.lab.booking.dto.response.AvailabilityOut;
import com.lab.booking.dto.response.BookingAdminOut;
import com.lab.booking.dto.response.BookingOut;
import com.lab.booking.dto.response.PageData;
import com.lab.booking.entity.User;
import com.lab.booking.handler.RequireAdmin;
import com.lab.booking.handler.UserContext;
import com.lab.booking.service.BookingService;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.time.LocalDate;
import io.swagger.v3.oas.annotations.tags.Tag;

/**
 * 预约接口（对齐 api/booking.py）：学生三个接口（POST ""、GET /my、cancel）
 * 登录即可；管理员三个接口（admin/list、approve、reject）用 @RequireAdmin。
 */
@Validated
@RestController
@RequestMapping("/api/booking")
@Tag(name = "预约", description = "预约创建/取消/审核/列表（冲突矩阵）")
public class BookingController {

    private final BookingService bookingService;

    public BookingController(BookingService bookingService) {
        this.bookingService = bookingService;
    }

    /** 预约实验室/设备：新预约一律待审核（1） */
    @PostMapping("")
    public Result<BookingOut> createBooking(@Valid @RequestBody BookingCreateRequest data) {
        return bookingService.createBooking(data, UserContext.get());
    }

    /** 我的预约列表 */
    @GetMapping("/my")
    public Result<PageData<BookingOut>> myBookings(
            @RequestParam(value = "page", defaultValue = "1") @Min(1) long page,
            @RequestParam(value = "page_size", defaultValue = "10") @Min(1) @Max(100) long pageSize) {
        return bookingService.listMyBookings(page, pageSize, UserContext.get());
    }

    /** 取消预约：只能取消自己的 */
    @PostMapping("/{booking_id}/cancel")
    public Result<Void> cancelBooking(@PathVariable("booking_id") Long bookingId) {
        User user = UserContext.get();
        return bookingService.cancelBooking(bookingId, user);
    }

    /** ⑤ 只读可预约性查询（AI 工具调用用）：登录即可。equipment_id 缺省 = 查整间实验室 */
    @GetMapping("/availability")
    public Result<AvailabilityOut> checkAvailability(
            @RequestParam("lab_id") @NotNull @Min(1) Long labId,
            @RequestParam(value = "equipment_id", required = false) @Min(1) Long equipmentId,
            @RequestParam("date") @NotNull @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate date,
            @RequestParam("start_time") @NotNull @Pattern(regexp = "^([01]\\d|2[0-3]):[0-5]\\d$") String startTime,
            @RequestParam("end_time") @NotNull @Pattern(regexp = "^([01]\\d|2[0-3]):[0-5]\\d$") String endTime) {
        return bookingService.checkAvailability(labId, equipmentId, date, startTime, endTime, UserContext.get());
    }

    /** 管理员的全部预约列表（可按状态筛选 + 按创建日期筛选）。
     *  date = YYYY-MM-DD（看板"今日新增预约"卡片跳转带今天，格式错误 400） */
    @RequireAdmin
    @GetMapping("/admin/list")
    public Result<PageData<BookingAdminOut>> adminListBookings(
            @RequestParam(value = "page", defaultValue = "1") @Min(1) long page,
            @RequestParam(value = "page_size", defaultValue = "10") @Min(1) @Max(100) long pageSize,
            @RequestParam(value = "status", required = false) @Min(0) @Max(4) Integer status,
            @RequestParam(value = "date", required = false) String date) {
        return bookingService.listAdminBookings(page, pageSize, status, date);
    }

    /** 审核通过：待审核（1）→ 已通过（2） */
    @RequireAdmin
    @AuditOperation(module = "预约审核", action = "通过")
    @PostMapping("/{booking_id}/approve")
    public Result<Void> approveBooking(@PathVariable("booking_id") Long bookingId) {
        return bookingService.approveBooking(bookingId);
    }

    /** 审核拒绝：待审核（1）→ 已拒绝（3） */
    @RequireAdmin
    @AuditOperation(module = "预约审核", action = "拒绝")
    @PostMapping("/{booking_id}/reject")
    public Result<Void> rejectBooking(@PathVariable("booking_id") Long bookingId) {
        return bookingService.rejectBooking(bookingId);
    }
}

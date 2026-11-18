package com.lab.booking.controller;

import com.lab.booking.common.Result;
import com.lab.booking.dto.response.UnreadNotificationsOut;
import com.lab.booking.handler.RequireStudent;
import com.lab.booking.handler.UserContext;
import com.lab.booking.ws.NotificationService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import io.swagger.v3.oas.annotations.tags.Tag;

/**
 * ㉓ 审核通知信箱（学生专属）：离线补偿的拉取侧。
 *
 * WS 只管"在线秒达"，学生离线时审核通过/拒绝的通知落在 notification 表里，
 * 这里两个接口把它补上：
 *   GET  /api/notifications/unread   → 登录时拉未读（徽标计数 + 最新 5 条弹窗）
 *   POST /api/notifications/read-all → 进首页/我的预约后标记全部已读
 * 全类 @RequireStudent：管理员没有"被审核"的订阅语义，403 划清边界
 * （前端 studentOnly 守卫 + 后端本注解双层拦截）。
 */
@RestController
@RequestMapping("/api/notifications")
@RequireStudent
@Tag(name = "通知", description = "未读拉取/已读/未读数")
public class NotificationController {

    private final NotificationService notificationService;

    public NotificationController(NotificationService notificationService) {
        this.notificationService = notificationService;
    }

    @GetMapping("/unread")
    public Result<UnreadNotificationsOut> unread() {
        return Result.success(notificationService.unreadFor(UserContext.get().getId()));
    }

    /**
     * 标记已读：type 可选（booking_review / repair_update），缺省 = 全部。
     * ㉖ 徽标分流：进我的预约只清审核通知、进我的报修只清报修通知，
     * 另一类徽标不受影响；进首页（总入口）清全部。
     */
    @PostMapping("/read-all")
    public Result<Void> readAll(@RequestParam(required = false) String type) {
        notificationService.markAllRead(UserContext.get().getId(), type);
        return Result.success();
    }
}

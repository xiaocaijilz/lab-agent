package com.lab.booking.controller;

import com.lab.booking.common.Result;
import com.lab.booking.dto.response.UnreadNotificationsOut;
import com.lab.booking.handler.RequireStudent;
import com.lab.booking.handler.UserContext;
import com.lab.booking.ws.NotificationService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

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
public class NotificationController {

    private final NotificationService notificationService;

    public NotificationController(NotificationService notificationService) {
        this.notificationService = notificationService;
    }

    @GetMapping("/unread")
    public Result<UnreadNotificationsOut> unread() {
        return Result.success(notificationService.unreadFor(UserContext.get().getId()));
    }

    @PostMapping("/read-all")
    public Result<Void> readAll() {
        notificationService.markAllRead(UserContext.get().getId());
        return Result.success();
    }
}

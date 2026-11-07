package com.lab.booking.task;

import com.lab.booking.service.BookingService;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/**
 * ⑬ 预约过期定时清理：每 10 分钟把"时段已结束的待审核单"批量标记为已过期。
 *
 * 为什么是定时任务而不是只靠惰性清理：expireStale 是访问时自愈（只有
 * create / availability / my / admin-list / approve / reject 六个入口会顺手调），
 * 没有访问时库里过期单永远挂在"待审核"——管理员列表、统计报表、⑮ 看板
 * 直读库都会拿到脏数。定时任务让状态迁移 1→4 不依赖碰巧有人访问。
 *
 * 为什么 fixedDelay 而不是 cron/fixedRate：单条批量 UPDATE、毫秒级完成，
 * fixedDelay（上次跑完再等 10 分钟）天然不会重入，也不需要精确到某时某刻。
 * 间隔可配（booking.expire-sweep-ms，默认 600000），QA/演示可临时调小验证。
 *
 * 为什么不用 ShedLock/分布式锁：单实例部署，Spring 自带的调度器足够；
 * 加分布式定时锁反而是过度设计（面试点：按体量选组件）。
 */
@Component
public class BookingExpireTask {

    private final BookingService bookingService;

    public BookingExpireTask(BookingService bookingService) {
        this.bookingService = bookingService;
    }

    @Scheduled(
            fixedDelayString = "${booking.expire-sweep-ms:600000}",
            initialDelayString = "${booking.expire-sweep-ms:600000}"
    )
    public void sweepExpired() {
        bookingService.expireStaleSweep();
    }
}

package com.lab.booking.task;

import com.lab.booking.service.BookingService;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import static org.mockito.Mockito.verify;

/**
 * ⑬ 定时任务白盒单测：只证任务委托给 service 的清理方法（清理本身的语义
 * 由 BookingServiceTest.expireStaleSweepDelegatesAndReturnsCount 覆盖；
 * @Scheduled 的调度时机是 Spring 框架职责，由真实进程 e2e 验证）。
 */
@ExtendWith(MockitoExtension.class)
class BookingExpireTaskTest {

    @Mock
    private BookingService bookingService;

    @Test
    @DisplayName("⑬ 每轮调度：委托 BookingService.expireStaleSweep")
    void sweepDelegatesToService() {
        new BookingExpireTask(bookingService).sweepExpired();
        verify(bookingService).expireStaleSweep();
    }
}

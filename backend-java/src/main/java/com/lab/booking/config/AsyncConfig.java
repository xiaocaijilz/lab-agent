package com.lab.booking.config;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableAsync;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;

/**
 * 异步设施（全栈补强 ③）：审计日志专用线程池——写日志绝不能阻塞/拖垮业务线程。
 *
 * 拒绝策略选"丢弃 + 告警"而不是 AbortPolicy：@Async 的 void 方法在调用点同步
 * submit，AbortPolicy 队列满时会在请求线程上抛 TaskRejectedException、穿透切面的
 * finally 污染业务结果；丢弃则任何异常都到不了业务路径。日志可丢，业务不能等。
 *
 * 优雅停机：等队列排空（最多 5s）再退出，进程关闭时少丢日志。
 */
@Configuration
@EnableAsync
public class AsyncConfig {

    private static final Logger log = LoggerFactory.getLogger(AsyncConfig.class);

    @Bean("auditExecutor")
    public ThreadPoolTaskExecutor auditExecutor() {
        ThreadPoolTaskExecutor executor = new ThreadPoolTaskExecutor();
        executor.setCorePoolSize(1);
        executor.setMaxPoolSize(2);
        executor.setQueueCapacity(1000);
        executor.setThreadNamePrefix("audit-");
        executor.setRejectedExecutionHandler((task, ex) ->
                log.warn("审计日志队列已满，丢弃一条日志（业务不受影响）"));
        executor.setWaitForTasksToCompleteOnShutdown(true);
        executor.setAwaitTerminationSeconds(5);
        return executor;
    }
}

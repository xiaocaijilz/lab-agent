package com.lab.booking.handler;

import com.lab.booking.entity.User;

/**
 * 当前登录用户上下文：AuthInterceptor 校验通过后放入、afterCompletion 清理。
 * Python 原版把 user 作为依赖参数传进接口函数；Java 用 ThreadLocal 等价实现，
 * 服务层通过 UserContext.get() 取"当前请求的登录用户"。
 */
public final class UserContext {

    private static final ThreadLocal<User> HOLDER = new ThreadLocal<>();
    /** 请求来源 IP（全栈补强 ③ 审计日志用），与 HOLDER 同生命周期 */
    private static final ThreadLocal<String> IP = new ThreadLocal<>();

    private UserContext() {
    }

    public static void set(User user) {
        HOLDER.set(user);
    }

    public static User get() {
        return HOLDER.get();
    }

    public static void setIp(String ip) {
        IP.set(ip);
    }

    public static String getIp() {
        return IP.get();
    }

    /** 必须清理：Tomcat 线程池复用线程，不清会把上一个请求的用户串到下一个请求 */
    public static void clear() {
        HOLDER.remove();
        IP.remove();
    }
}

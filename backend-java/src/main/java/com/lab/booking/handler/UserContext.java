package com.lab.booking.handler;

import com.lab.booking.entity.User;

/**
 * 当前登录用户上下文：AuthInterceptor 校验通过后放入、afterCompletion 清理。
 * Python 原版把 user 作为依赖参数传进接口函数；Java 用 ThreadLocal 等价实现，
 * 服务层通过 UserContext.get() 取"当前请求的登录用户"。
 */
public final class UserContext {

    private static final ThreadLocal<User> HOLDER = new ThreadLocal<>();

    private UserContext() {
    }

    public static void set(User user) {
        HOLDER.set(user);
    }

    public static User get() {
        return HOLDER.get();
    }

    /** 必须清理：Tomcat 线程池复用线程，不清会把上一个请求的用户串到下一个请求 */
    public static void clear() {
        HOLDER.remove();
    }
}

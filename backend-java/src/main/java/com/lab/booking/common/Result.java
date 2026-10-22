package com.lab.booking.common;

/**
 * 统一响应信封，1:1 对齐 Python 的 app/common/response.py：
 *   成功：{"code": 200, "message": "操作成功", "data": {...}}
 *   失败：{"code": 401, "message": "...", "data": null}
 * code 恒等于 HTTP 状态码（GlobalExceptionHandler 里同步设置）。
 *
 * 注意：全局不配 NON_NULL 序列化——错误时 data 必须输出 null（硬契约）。
 */
public record Result<T>(int code, String message, T data) {

    public static <T> Result<T> success(T data) {
        return new Result<>(200, "操作成功", data);
    }

    /** 删除/取消等"没有响应数据"的成功接口：data=null 就是成功标志 */
    public static Result<Void> success() {
        return new Result<>(200, "操作成功", null);
    }

    public static Result<Void> error(int code, String message) {
        return new Result<>(code, message, null);
    }
}

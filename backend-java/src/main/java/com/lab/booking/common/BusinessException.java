package com.lab.booking.common;

/**
 * 业务异常：Python 服务层所有 error(msg, code=xx) 返回的 Java 化身。
 * 由 GlobalExceptionHandler 第一级捕获，渲染成 {code, message, data:null}
 * 且 HTTP 状态码 = code（对齐 Python error() 的 JSONResponse 行为）。
 */
public class BusinessException extends RuntimeException {

    private final int code;

    public BusinessException(int code, String message) {
        super(message);
        this.code = code;
    }

    public int getCode() {
        return code;
    }
}

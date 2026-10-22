"""全局异常处理器：把各种"失败"统一成 Response 格式

不加这个文件的话，只有成功响应是 {code, message, data}，
HTTPException 的错误还是 FastAPI 默认的 {"detail": "..."}、
参数校验错误是 {"detail": [...]}——两种格式并存，前端没法统一处理。
注册之后（在 main.py 里调 register_exception_handlers），
所有失败也变成 {code, message, data: null}。

三类异常都要处理：
    1. HTTPException            —— 代码里主动 raise 的（401 账号或密码错误、404 等）
    2. RequestValidationError   —— 请求体不符合 schema，FastAPI 自动抛的 422
    3. Exception                —— 没预料到的错误（比如 bcrypt 撞上非法哈希），统一兜底成 500
"""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


def register_exception_handlers(app: FastAPI):
    """在 main.py 里调用一次，把三个处理器挂到 app 上"""

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        # FastAPI 的 HTTPException 是 StarletteHTTPException 的子类，
        # 注册父类一个处理器就能全部接住。
        # detail 可能是字符串也可能是 dict，这里统一转成字符串放进 message
        message = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.status_code, "message": message, "data": None},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ):
        # exc.errors() 是错误列表（可能同时多个字段不合格），
        # 这里只取第一条的"字段 + 原因"，够前端提示用
        first = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(x) for x in first.get("loc", []))
        reason = first.get("msg", "")
        return JSONResponse(
            status_code=422,
            content={
                "code": 422,
                "message": f"参数校验失败：{field} {reason}",
                "data": None,
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        # 兜底：任何没被上面两类接住的异常（代码 bug、数据库撞唯一索引等）
        # 都返回统一格
        # 式的 500，不让默认的纯文本错误破坏格式。
        # 注意：必须在这里主动打日志——异常被处理器接住后不会自动打印，
        # 不写这行的话终端里看不到堆栈，调试时会一头雾水
        logger.exception("未捕获异常：%s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"code": 500, "message": "服务器内部错误", "data": None},
        )

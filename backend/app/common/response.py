"""统一响应格式：Response 包装类 + success / error 两个快捷函数

约定（和 common/__init__.py 里的"合同"对应）：
    成功：{"code": 200, "message": "操作成功", "data": {...}}
    失败：{"code": 401, "message": "账号或密码错误", "data": null}
    code 直接复用 HTTP 状态码，前端看一个字段就能分流。
"""

from typing import Generic, TypeVar

from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

T = TypeVar("T")


class Response(BaseModel, Generic[T]):
    """所有接口的统一返回包装

    注意名字：叫 Response 是跟教程保持一致；
    它和 FastAPI/Starlette 自己的 Response 类不是一回事，别混了。
    Generic[T] 让 data 的类型跟着传进来的数据类型走：
    Response[LoginOut] 的 data 就是 LoginOut，Swagger 文档能自动展开。
    """

    code: int = 200
    message: str = "操作成功"
    data: T | None = None


class ErrorResponse(BaseModel):
    """失败响应的文档模型：形状和 Response 一致，专门给 Swagger 的 responses 参数用

    运行时失败响应是 common/exceptions.py 的处理器返回的，接口代码里并不 return 它；
    这里只是让 Swagger 文档"如实描述"失败时返回什么：
    {"code": 状态码, "message": "错误原因", "data": null}
    不加它的话，文档里的 422 还显示着 FastAPI 默认的 {"detail": [...]} 旧形状。
    """

    code: int = Field(description="错误码（= HTTP 状态码）")
    message: str = Field(description="错误原因")
    data: None = Field(default=None, description="恒为 null")


def success(data: T | None = None, message: str = "操作成功") -> Response[T]:
    """成功响应的快捷方式：接口里 return success(数据) 即可"""
    return Response(code=200, message=message, data=data)


def error(message: str = "操作失败", code: int = 500) -> JSONResponse:
    """失败响应的快捷方式：接口里 return error("原因", code=401) 即可

    关键点：这里返回的是 JSONResponse 并且把 HTTP 状态码设成了 code——
    响应体是统一格式 {"code": 401, "message": ..., "data": null}，
    HTTP 状态码也同步是 401，前端 axios 靠状态码判断失败也不会出错。

    两个失败出口的配合：
        接口函数里   → return error(...)，失败原因和状态码在这里明说
        依赖函数里   → 仍用 raise HTTPException（get_current_user 等），
                       由 common/exceptions.py 的全局处理器转成同样的格式
        404 / 500 等  → 同样由全局处理器兜底
    两条路的响应体形状完全一致，前端分不出来，也不用分。
    """
    return JSONResponse(
        status_code=code,
        content={"code": code, "message": message, "data": None},
    )

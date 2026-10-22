"""common 包：跨模块共用的"约定"类代码

教程里的 common 文件夹放的是与具体业务无关、但所有接口都要用的东西：
    response.py   统一响应格式（code / message / data），成功和失败都长一个样
    exceptions.py 全局异常处理器：把 FastAPI 默认的 {"detail": ...} 错误
                  也改造成统一格式，让前端只需要认一种响应形状

使用约定（前后端协作的"合同"，以后写 axios 拦截器就按这个来）：
    成功：{"code": 200, "message": "操作成功", "data": {...}}
    失败：{"code": 401, "message": "账号或密码错误", "data": null}
    code 的值就是 HTTP 状态码（200/401/404/422/500...），
    前端判断 code == 200 即成功，其余按 code 分流处理。
"""

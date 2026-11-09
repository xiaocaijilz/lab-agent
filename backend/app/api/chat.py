"""AI 对话助手接口：POST /api/chat（学生可用，流式返回）

和别的接口不一样的地方：成功响应不是统一 JSON 格式，而是
text/event-stream 流（回答逐字推给前端）。失败仍走统一 JSON 格式：
    1. 后端还没配 LLM_API_KEY → 503（在开流之前判断，还能返回普通 JSON）
    2. 未登录 / 参数不合法 → 401 / 422（由 get_current_user 依赖和全局异常处理器负责）
    3. 管理员 → 403（⑳ admin AI 角色化决定不做，AI 助手收敛为学生端入口）
流开始之后才发生的失败（key 错误、超时、断网）以 SSE error 事件通知前端，
见 services/chat.py。前端靠响应头 content-type 区分这两条路（api/chat.js）。
"""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.common.response import ErrorResponse, error
from app.common.trace import new_trace_id, trace_id_var
from app.config import LLM_API_KEY
from app.dependencies.auth import get_current_user
from app.models import User
from app.schemas import ChatRequest
from app.services import chat as chat_service

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post(
    "",
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "管理员不可用（AI 助手仅学生可用）"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求（历史消息超过 20 条等）"},
        503: {"model": ErrorResponse, "description": "后端未配置 LLM_API_KEY"},
    },
)
async def chat(
    data: ChatRequest,
    request: Request,
    user: User = Depends(get_current_user),
):
    """AI 对话（POST /api/chat）

    权限：登录即可（get_current_user），但管理员 403——⑳ admin AI 角色化
    决定不做（待审核查询与看板重复、审核建议需求弱），AI 助手收敛为学生端
    智能预约入口。三层拦截：前端菜单隐藏 → 路由守卫 → 本接口角色校验。

    ⑤ 起把原始 Authorization 头透传给 stream_chat：工具模式下调 Java
    只读接口要用同一个用户 token（Java 端共享 JWT 密钥验签），查询天然
    以该用户身份进行。

    返回：text/event-stream 流，事件协议见 services/chat.py 模块注释
    （⑤ 起多一种 tool 事件，⑧ 起流首帧是 meta 事件带 trace_id）。
    """
    if user.role == "admin":
        return error("AI 助手仅学生可用", code=403)

    # 未配 key 时在开流之前挡掉：这里还能用全站统一的 JSON 错误格式。
    # 为什么不在 config.py 里 import 时报错？那样后端会直接启动失败，
    # 而 key 是用户后填的——宁可接口返回明确的提示，也别让系统挂掉。
    if not LLM_API_KEY:
        return error("AI 助手未配置：请在 backend/.env 填写 LLM_API_KEY 后重启后端", code=503)

    # ⑧ trace_id：Java 代理已生成并放在 X-Trace-Id 头里，沿用即可；
    # 直连 8001（评测脚本）没带头的场景本地兜底生成。ContextVar 在本请求
    # 任务内可见——SSE 生成器、工具调用、to_thread 子线程的日志都能取到。
    trace_id_var.set(request.headers.get("x-trace-id") or new_trace_id())

    # 前端的 fetch 流式解析不会因为这两行头失败，但加上没坏处：
    #   no-cache            → 防止中间层把"流"缓存成"一次性响应"
    #   X-Accel-Buffering   → 将来套 nginx 时告诉它别缓冲这个接口（本地无效）
    return StreamingResponse(
        # user_id（⑮）：本接口挂了 get_current_user，user 对象里就有 ID，
        # 直接传给 stream_chat 落 ai_usage——评测脚本直连 8001 的流量同样
        # 走这里（验 token 也过），但只有真实登录用户才有 user_id；
        # Java 代理调用时 token 是用户的，user 同样是真实用户
        chat_service.stream_chat(data.messages,
                                 auth_header=request.headers.get("authorization"),
                                 user_id=user.id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

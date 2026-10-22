"""AI 对话助手核心逻辑：RAG 检索 + 调 DeepSeek + 把回答转成 SSE 事件流

调用链：api/chat.py（路由，查 key / 挂登录权限）→ 本文件 stream_chat()
（异步生成器，逐块产出 SSE 文本）→ FastAPI 的 StreamingResponse 原样推给前端。

回答之前先走一遍 RAG：把用户最后一条消息当查询，从 Chroma 知识库
（见 app/knowledge/）检索由数据库渲染出的实验室/设备/安全规范等文档，
拼进系统提示词再调大模型。检索失败或没命中时自动降级成纯 LLM 模式
（SYSTEM_PROMPT_FALLBACK，内容同旧版"只介绍流程"提示词）——任何情况下
对话都不会因为 RAG 而报错。

实时预约占用（某天某时段有没有被约满）不在 RAG 范围：那是"实时数据"，
以后通过工具调用（把接口包装成 OpenAI function）来做。
"""

import asyncio
import json
import logging

import httpx

from app.config import (
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MODEL,
    LLM_TIMEOUT,
    RAG_ENABLED,
    RAG_TOP_K,
)
from app.knowledge import retrieve
from app.schemas import ChatMessage

logger = logging.getLogger(__name__)

# 降级提示词：RAG 不可用（未开启/初始化失败/检索没命中）时的兜底，
# 内容同旧版——只介绍预约流程，明确"查不到真实数据，不许编造"。
# 这是安全网：知识库出任何问题，用户至少能拿到和以前一样的回答。
SYSTEM_PROMPT_FALLBACK = (
    "你是智能实验室预约系统的助手，回答要简洁，你可以介绍本系统的预约流程，"
    "1，登录后打开实验室列表，选择实验室或者设备。"
    "2，填写日期和时间段并提交，状态为待审核。"
    "3，管理员审核通过后可使用。"
    "4，待审核，已通过的预约，本人可取消。"
    "你目前查不到真实的实验室，设备，预约数据，"
    "如果用户问某个实验室几点开门，有没有某台设备，请说明去 实验室列表查看 不要伪造具体数据。"
)

# RAG 提示词模板：{context} 会被替换成检索到的知识文档。
# 第 3 条特别重要——RAG 只能回答"静态知识"（开放时间/规则/注意事项），
# 实时占用情况查不到，必须引导用户去预约页面，绝不能断言有空/已满。
RAG_PROMPT_TEMPLATE = (
    "你是智能实验室预约系统的助手，请遵守以下规则：\n"
    "1. 优先依据下方【参考资料】回答问题，回答要简洁、用中文；只围绕用户问题回答，参考资料中与问题无关的内容不要展开介绍。\n"
    "2. 参考资料没有覆盖的问题，如实说明“知识库中没有相关信息”，并引导用户到 实验室列表/预约 页面查看，绝不编造具体数据；参考资料只能覆盖部分内容时（例如列表不完整），先回答已查到的部分，再提示“完整列表请到实验室列表页面查看”。\n"
    "3. 你无法查询实时预约占用情况：凡涉及“某天某时段能不能约/有没有被约满”，一律回答“能否预约以预约页面提交时的实际提示为准”，引导用户登录后到预约页面操作，不得断言有空余或已满。\n"
    "4. 回答中不要出现“资料1”这类编号。\n\n"
    "【参考资料】\n{context}"
)


def _build_system_prompt(context: str | None) -> str:
    """按检索结果选提示词：有资料走 RAG 模板，没资料走降级模板"""
    if context:
        return RAG_PROMPT_TEMPLATE.format(context=context)
    return SYSTEM_PROMPT_FALLBACK


def _sse(data: dict) -> str:
    """把事件 dict 序列化成一条 SSE 帧：data: <单行JSON>\\n\\n

    json.dumps 默认 ensure_ascii=True：中文全变成 \\uXXXX 转义，线上字节
    全是 ASCII，从根上避开 Windows 控制台/代理的编码问题；JSON 里的 \\n
    也会被转义，所以一行 JSON 一定只占物理一行，前端按 \\n\\n 切事件不会切错。
    """
    return f"data: {json.dumps(data)}\n\n"


async def stream_chat(messages: list[ChatMessage]):
    """调 DeepSeek 并逐块产出 SSE 事件（异步生成器，FastAPI 会逐个 yield 推给前端）

    messages：前端发来的历史对话（role 只含 user/assistant，最多 20 条）。
    system 提示词在这里拼在最前面，前端无法干预（见 schemas/chat.py 的说明）。

    产出的事件（与前端 chat.js 约定的协议）：
        {"type": "delta", "content": "..."}   一段回答增量
        {"type": "done"}                      正常结束
        {"type": "error", "message": "..."}   中途失败（前端保留已收到的内容）
    """
    # RAG 检索：只取最后一条用户消息（当前问题）当查询——历史对话不进检索，
    # 避免之前聊过的话题把召回带偏。嵌入是 CPU 密集操作，放 to_thread 里跑
    # 不阻塞事件循环；检索失败/没命中都降级成纯 LLM 模式（fallback 提示词）。
    context = None
    query = next((m.content for m in reversed(messages) if m.role == "user"), "")
    if RAG_ENABLED and query:
        try:
            hits = await asyncio.to_thread(retrieve, query[:500], RAG_TOP_K)
        except Exception:
            logger.exception("RAG 检索异常，降级为纯 LLM 模式")
            hits = []
        if hits:
            # 单条截 800 字：文档本身很短，上限只是防御性兜底
            context = "\n\n".join(f"【{title}】\n{body[:800]}" for title, body in hits)

    # 请求体按 OpenAI 兼容格式拼：DeepSeek 的接口和 OpenAI 完全一致
    payload = {
        "model": LLM_MODEL,
        "stream": True,  # 必须显式开流式，否则接口一次性返回全部回答
        "messages": [{"role": "system", "content": _build_system_prompt(context)}]
        + [m.model_dump() for m in messages],
    }

    try:
        # 为什么用 httpx.AsyncClient + stream 而不是 requests/sync httpx？
        # 流式回答要"收到一块就转发一块"，同步请求会阻塞整个事件循环；
        # aiter_lines() 按行吐出 SSE 数据，是流式转发的标准姿势。
        # read 超时是"两块数据之间的空闲超时"（流式场景下的正确含义），60 秒足够。
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(connect=10.0, read=LLM_TIMEOUT, write=30.0, pool=10.0)
        ) as client:
            async with client.stream(
                "POST",
                f"{LLM_BASE_URL}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {LLM_API_KEY}"},
            ) as resp:
                if resp.status_code != 200:
                    # 401/403 = key 不对，429 = 限流……总之上游拒绝了。
                    # 此时还没开始流式输出，读一次错误体打日志（不把详情透给用户），
                    # 然后以 error 事件结束——流已经开始，没法再退回 JSON 错误格式。
                    body = (await resp.aread()).decode("utf-8", "ignore")
                    logger.error("DeepSeek 返回 %s: %s", resp.status_code, body[:500])
                    yield _sse({"type": "error", "message": "AI 服务认证失败，请检查 .env 里的 LLM_API_KEY 是否正确"})
                    return

                saw_done = False
                async for line in resp.aiter_lines():
                    line = line.strip()
                    # SSE 行形如 "data: {json}"；[DONE] 是结束标记，不是 JSON 不能直接解析
                    if not line.startswith("data: "):
                        continue
                    raw = line[6:]
                    if raw == "[DONE]":
                        saw_done = True
                        yield _sse({"type": "done"})
                        break
                    try:
                        # 兼容格式每块是 {"choices":[{"delta":{"content": "..."}}]}
                        # 个别坏行（网络半包等）跳过即可，不让整段流崩掉
                        chunk = json.loads(raw)["choices"][0]["delta"].get("content")
                    except Exception:
                        continue
                    if chunk:
                        yield _sse({"type": "delta", "content": chunk})

                if not saw_done:
                    # 上游没发 [DONE] 连接就断了：已收到的内容照样留给前端，
                    # 补一个 error 事件让前端知道回答没说完
                    yield _sse({"type": "error", "message": "AI 服务响应中断，请重试"})
    except httpx.TimeoutException:
        yield _sse({"type": "error", "message": "AI 服务响应超时，请稍后再试"})
    except httpx.HTTPError:
        # 网络层失败：连不上、DNS、连接被重置……统一给个能看懂的提示
        yield _sse({"type": "error", "message": "无法连接 AI 服务，请检查网络"})

"""AI 对话助手核心逻辑：RAG 检索 + 调 DeepSeek + 把回答转成 SSE 事件流

调用链：api/chat.py（路由，查 key / 挂登录权限）→ 本文件 stream_chat()
（异步生成器，逐块产出 SSE 文本）→ FastAPI 的 StreamingResponse 原样推给前端。

回答之前先走一遍 RAG：把用户最后一条消息当查询，从 Chroma 知识库
（见 app/knowledge/）检索由数据库渲染出的实验室/设备/安全规范等文档，
拼进系统提示词再调大模型。检索失败或没命中时自动降级成纯 LLM 模式
（SYSTEM_PROMPT_FALLBACK，内容同旧版"只介绍流程"提示词）——任何情况下
对话都不会因为 RAG 而报错。

实时预约占用（某天某时段有没有被约满）不在 RAG 范围：那是"实时数据"——
⑤ 已实现：TOOL_ENABLED=1 时通过 app/services/tools.py 把 Java 后端的只读接口
包装成 DeepSeek function-calling 工具，模型在对话中自行决定是否查询。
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
    MAX_TOOL_ROUNDS,
    RAG_ENABLED,
    RAG_TOP_K,
    TOOL_ENABLED,
)
from app.knowledge import retrieve
from app.schemas import ChatMessage
from app.services.tools import TOOL_DEFS, execute_tool, parse_tool_arguments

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


# ⑤ 工具模式提示词：RAG 资料照常注入（静态知识），实时数据必须走工具。
# 规则 2 保留"以提交时提示为准"的兜底措辞——快照查询和提交之间可能有并发预约。
# 注意：工具返回的 rule/reason 是 createBooking 同款中文文案，模型可以原样转述。
TOOL_PROMPT_TEMPLATE = (
    "你是智能实验室预约系统的助手，请遵守以下规则：\n"
    "1. 静态知识（预约流程、规则、开放时间、设备使用说明、安全规范）优先依据下方【参考资料】回答，"
    "回答要简洁、用中文；只围绕用户问题回答，参考资料中与问题无关的内容不要展开介绍。\n"
    "2. 实时预约情况（某天某时段能不能约、是否约满、剩余数量）必须调用工具查询："
    "先查实验室/设备 ID（list_labs / list_equipment），再调用 check_availability；"
    "只能依据工具返回结果回答，工具查询失败时如实告知暂时查不到，绝不编造。"
    "回答实时情况时提醒：实际能否预约以提交时的提示为准。\n"
    "   - 用户没给出具体日期或时间段时，先向用户询问，绝不自作主张替用户选日期或时段"
    "（可以引用 list_labs 查到的开放时间，帮用户确认要查的时段）。\n"
    "   - 日期必须换算成 YYYY-MM-DD 格式、时间用 HH:mm（今天/明天/后天要换算成"
    "具体日期，不要直接传“今天”这种中文），格式错误接口会拒绝。\n"
    "3. 工具返回的实时结果与【参考资料】冲突时，以工具返回的实时结果为准。\n"
    "4. 参考资料没有覆盖、工具也查不到的问题，如实说明并引导用户到 实验室列表/预约 页面查看。\n"
    "5. 回答中不要出现“资料1”这类编号。\n\n"
    "【参考资料】\n{context}"
)


def _build_tool_prompt(context: str | None) -> str:
    """工具模式：有资料注入 RAG 资料，没有（RAG 关闭/未命中）也允许工具查询"""
    return TOOL_PROMPT_TEMPLATE.format(context=context or "（知识库暂无资料）")


def _sse(data: dict) -> str:
    """把事件 dict 序列化成一条 SSE 帧：data: <单行JSON>\\n\\n

    json.dumps 默认 ensure_ascii=True：中文全变成 \\uXXXX 转义，线上字节
    全是 ASCII，从根上避开 Windows 控制台/代理的编码问题；JSON 里的 \\n
    也会被转义，所以一行 JSON 一定只占物理一行，前端按 \\n\\n 切事件不会切错。
    """
    return f"data: {json.dumps(data)}\n\n"


async def _stream_llm(client: httpx.AsyncClient, payload: dict):
    """调 DeepSeek 流式接口，逐块产出 delta/done/error SSE 帧

    （原 stream_chat 的流式段原样抽出：⑤ 起纯 RAG 路径与工具循环的
    最终回答共用同一套流式转发 + 错误处理逻辑）
    """
    try:
        # 为什么用 httpx.AsyncClient + stream 而不是 requests/sync httpx？
        # 流式回答要"收到一块就转发一块"，同步请求会阻塞整个事件循环；
        # aiter_lines() 按行吐出 SSE 数据，是流式转发的标准姿势。
        # read 超时是"两块数据之间的空闲超时"（流式场景下的正确含义），60 秒足够。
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


async def _run_tool_loop(
    client: httpx.AsyncClient,
    messages: list[ChatMessage],
    context: str | None,
    auth_header: str,
):
    """⑤ 工具循环：非流式轮次直到模型不再要工具 → 最后一轮流式输出

    轮次用非流式是为了拿到完整的 tool_calls（流式模式下要拼 delta，复杂且易错）；
    模型给出最终答复时重新发起流式调用（不带 tools，防止中途再发 tool_calls），
    增量照旧以 delta 事件推给前端，流式体验不变。
    任何一轮失败向上抛异常，由 stream_chat 捕获后降级为普通 RAG 对话——
    工具绝不拖垮聊天。
    """
    conv = [{"role": "system", "content": _build_tool_prompt(context)}] + [
        m.model_dump() for m in messages
    ]

    for _ in range(MAX_TOOL_ROUNDS):
        resp = await client.post(
            f"{LLM_BASE_URL}/chat/completions",
            json={
                "model": LLM_MODEL,
                "messages": conv,
                "tools": TOOL_DEFS,
                "tool_choice": "auto",
            },
            headers={"Authorization": f"Bearer {LLM_API_KEY}"},
        )
        if resp.status_code != 200:
            body = (await resp.aread()).decode("utf-8", "ignore")
            logger.error("DeepSeek 工具轮返回 %s: %s", resp.status_code, body[:500])
            raise RuntimeError(f"DeepSeek 工具轮返回 {resp.status_code}")

        msg = resp.json()["choices"][0]["message"]
        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            # 模型决定直接回答：把这轮的答复并入对话，再流式重放最终答复
            conv.append({"role": "assistant", "content": msg.get("content") or ""})
            async for evt in _stream_llm(client, {
                "model": LLM_MODEL,
                "stream": True,
                "messages": conv,
            }):
                yield evt
            return

        # 模型要工具：先回执 assistant(tool_calls)，再逐条执行。
        # DeepSeek 要求 role:"tool" 消息必须紧跟带 tool_calls 的 assistant 消息，
        # 且 tool_call_id 一一对应，否则 400
        conv.append({"role": "assistant", "content": msg.get("content"), "tool_calls": tool_calls})
        for tc in tool_calls:
            name = tc["function"]["name"]
            yield _sse({"type": "tool", "name": name, "status": "start"})
            result = await execute_tool(name, parse_tool_arguments(tc), auth_header, client)
            yield _sse({"type": "tool", "name": name, "status": "done"})
            conv.append({"role": "tool", "tool_call_id": tc["id"], "content": result})

    # 轮次耗尽：加一句系统指令强制收口，让模型基于已有信息直接回答
    conv.append({"role": "user", "content": "（系统提示：工具调用次数已达上限，请基于已有信息直接回答）"})
    async for evt in _stream_llm(client, {
        "model": LLM_MODEL,
        "stream": True,
        "messages": conv,
    }):
        yield evt


async def stream_chat(messages: list[ChatMessage], auth_header: str | None = None):
    """调 DeepSeek 并逐块产出 SSE 事件（异步生成器，FastAPI 会逐个 yield 推给前端）

    messages：前端发来的历史对话（role 只含 user/assistant，最多 20 条）。
    system 提示词在这里拼在最前面，前端无法干预（见 schemas/chat.py 的说明）。
    auth_header：用户 token（"Bearer xxx"），工具模式下调 Java 只读接口用；
    路由强制登录所以一定有值，缺省（理论不会发生）时退化为纯 RAG 模式。

    产出的事件（与前端 chat.js 约定的协议）：
        {"type": "delta", "content": "..."}   一段回答增量
        {"type": "tool", "name": "...",       ⑤ 工具调用进度（start 开始 / done 结束）
         "status": "start"|"done"}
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

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(connect=10.0, read=LLM_TIMEOUT, write=30.0, pool=10.0)
    ) as client:
        # ⑤ 工具模式：开启且有用户 token 时先走工具循环（实时数据）
        if TOOL_ENABLED and auth_header:
            try:
                async for evt in _run_tool_loop(client, messages, context, auth_header):
                    yield evt
                return
            except Exception:
                # 工具循环任何异常（DeepSeek 拒绝、网络抖动、解析失败）都降级为
                # 纯 RAG 对话：RAG_PROMPT_TEMPLATE 规则 3 会引导用户去预约页面，
                # 绝不编造——聊天不因工具故障而 500
                logger.exception("工具调用循环异常，降级为普通 RAG 对话")

        # 纯 RAG 路径（工具关闭 / 未带 token / 工具循环失败）：行为与 ⑤ 之前完全一致
        payload = {
            "model": LLM_MODEL,
            "stream": True,  # 必须显式开流式，否则接口一次性返回全部回答
            "messages": [{"role": "system", "content": _build_system_prompt(context)}]
            + [m.model_dump() for m in messages],
        }
        async for evt in _stream_llm(client, payload):
            yield evt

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
import re
import time
from datetime import date, datetime

import httpx
from sqlalchemy import text

from app.config import (
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MAX_RETRIES,
    LLM_MODEL,
    LLM_RETRY_BASE_S,
    LLM_TIMEOUT,
    LLM_USE_PROXY,
    MAX_TOOL_ROUNDS,
    QUERY_REWRITE_ENABLED,
    RAG_ENABLED,
    RAG_TOP_K,
    TOOL_BUDGET_SECONDS,
    TOOL_ENABLED,
    TOOL_PARALLEL_LIMIT,
)
from app.common.trace import trace_id_var
from app.database import engine
from app.knowledge import retrieve
from app.schemas import ChatMessage
from app.services.tools import TOOL_DEFS, execute_tool, parse_tool_arguments

logger = logging.getLogger(__name__)


def _retryable_status(code: int) -> bool:
    """瞬时错误判定：429 限流 + 5xx 服务端故障。这两类错误重试大概率能好，
    且对 DeepSeek 的调用全是无副作用操作（读回答/起草），重试安全。
    401/403（key 问题）、4xx 参数错误重试没有意义，直接按失败处理。"""
    return code == 429 or 500 <= code < 600


def _backoff_delay(attempt: int) -> float:
    """指数退避等待秒数：attempt 从 0 起（第 1 次重试），LLM_RETRY_BASE_S
    起每次翻倍，封顶 4 秒——重试是用户体验的兜底，不能把等待变成惩罚。"""
    return min(LLM_RETRY_BASE_S * (2 ** attempt), 4.0)


class UsageAcc:
    """⑨ 会话级 token 账本：一次对话的所有 LLM 调用往里累加，会话结束
    （或客户端断开中止）时打一行汇总日志。

    行格式固定为空格分隔的 key=value（"usage 调用 用途=… prompt=… …"），
    scripts/usage_stats.py 按此解析汇总日/月成本——格式是脚本的协议，
    改之前先看那边。用途标注用于按用途拆分（查询改写 / 工具轮N / 最终流式）。
    """

    def __init__(self) -> None:
        self.prompt = 0
        self.completion = 0
        self.calls = 0
        self.tool_rounds = 0
        self.rag_hits = 0
        # ⑳.5 工具调用成败计数（看板 AI 运行概览"工具调用成功率"的分子分母）：
        # 每次 execute_tool 返回后按结果是否带 {"error": ...} 归类，见 _count_tool_result
        self.tool_success = 0
        self.tool_fail = 0
        # 会话总耗时（毫秒）：stream_chat 收口时结算，落 ai_usage.response_ms。
        # 口径 = 请求进入 → 流结束/中断，含工具轮与 RAG，即用户感知的响应时间
        self._t0 = time.monotonic()
        self.response_ms = 0
        # ㉗ 分阶段耗时（毫秒）：会话结束时随汇总行落日志，grep trace_id 即知
        # "时间花在哪一段"。llm_ms 含工具轮等待（工具在 LLM 轮次内并发执行），
        # 与 tool_ms 有重叠，用于定位瓶颈而非精确相加；不进 ai_usage 表（面板
        # 已有总耗时，分阶段是排障账本不是展示指标）。
        self.rag_ms = 0   # RAG 检索 + 查询改写耗时
        self.tool_ms = 0  # 全部工具执行耗时之和
        self.llm_ms = 0   # 全部 DeepSeek 调用耗时之和（含工具轮/改写/最终流）
        # ⑩① 取证字段：用户最后一条消息 + 模型最终回答文本（截断），随汇总行
        # 进日志。链路追踪此前只记账本（token/轮次/命中），不记"说了什么"——
        # 2026-11-11 线上幻觉案（把物联网综合实验室答成不存在的"通信工程
        # 实验室"）无法从日志直接定罪，补上这两段后一条 grep 即可还原对话。
        self.question = ""
        self.answer = ""

    def add(self, usage: dict | None, purpose: str) -> None:
        """把一次 LLM 响应的 usage 记入账本并打一行明细日志"""
        self.calls += 1
        if not usage:
            # 上游没返回 usage（个别兼容场景）：只记调用次数，不打断对话
            logger.info("usage 调用 用途=%s prompt=0 completion=0", purpose)
            return
        prompt = int(usage.get("prompt_tokens") or 0)
        completion = int(usage.get("completion_tokens") or 0)
        self.prompt += prompt
        self.completion += completion
        logger.info("usage 调用 用途=%s prompt=%d completion=%d", purpose, prompt, completion)

    def summary(self) -> str:
        base = (f"usage 汇总 prompt={self.prompt} completion={self.completion} "
                f"calls={self.calls} rounds={self.tool_rounds} hits={self.rag_hits} "
                f"tool_ok={self.tool_success} tool_fail={self.tool_fail} "
                f"ms={self.response_ms} rag_ms={self.rag_ms} tool_ms={self.tool_ms} "
                f"llm_ms={self.llm_ms}")
        # ⑩① 取证字段追加在尾部：usage_stats.py 等汇总脚本按前缀解析，加在
        # 尾部不破坏既有格式；换行压成空格防止一条记录撑成多行
        if self.question:
            base += f" q={' '.join(self.question.split())[:80]}"
        if self.answer:
            base += f" a={' '.join(self.answer.split())[:120]}"
        return base

    def count_tool_result(self, result: str) -> None:
        """把一次工具执行结果归类为成功/失败（供 ai_usage 聚合成功率）。

        判定协议与模型看到的口径一致：execute_tool/_get_json 保证返回 JSON 串，
        失败统一是 {"error": ...}（缺参数/网络异常/HTTP 非 2xx/解析失败都走这条），
        成功是数据 JSON。解析不了按成功计——execute_tool 不会产出非 JSON。"""
        try:
            data = json.loads(result)
        except (ValueError, TypeError):
            data = None
        if isinstance(data, dict) and "error" in data:
            self.tool_fail += 1
        else:
            self.tool_success += 1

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
    "2. 参考资料没有覆盖的问题，如实说明“知识库中没有相关信息”，并引导用户到 实验室列表/预约 页面查看，绝不编造具体数据；参考资料只能覆盖部分内容时（例如列表不完整），先回答已查到的部分，再提示“完整列表请到实验室列表页面查看”。设备数量/库存这类聚合比较（哪个最多、几台）参考资料必然只覆盖部分设备，禁止据此断言“最多/并列第一”，提示用户到设备列表页面查看完整数据。"
    "回答中的每个具体事实断言（数字、时间、地点、名称、规则条款）都必须能在【参考资料】里找到原文依据——资料里没有的具体事实，即使你记得，也不得写入回答，只能如实说资料中未覆盖。资料里有的（如总览文档已给出完整列表）就充分利用，禁止错误声称“资料不完整、无法确认”（外部评测 2026-11-24 hard_23 实测：总览文档含全部 10 间实验室容量，模型却答“列表并不完整，无法确认是否为最大”——资料给全了没用好的“低估资料”，交叉裁判抓出）"
    "实验室/设备名称必须逐字来自参考资料原文，禁止改写、拼接或凭印象编造名称——系统里没有的名称绝不能说有（线上实测：把“物联网综合实验室”答成“通信工程实验室”）。\n"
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
_WEEKDAYS = "一二三四五六日"


def _today_cn() -> str:
    """当天日期 + 当前时刻（中文星期）：DeepSeek 没有可靠系统时钟，"今天/明天/
    周几"换算全靠它。不注入的话模型会猜日期，猜错就把预约日期算到过去
    （④ 评测实测 S1/S3/S4 因此全挂，check_availability 返回"预约日期不能早于今天"）。
    2026-11-22 外部评测 Q23 暴露第二个缺口：只有日期没有时刻，模型判断不了
    "今天早上8点"是否已过——注入 HH:MM 后模型才能拒绝已过时段。"""
    now = datetime.now()
    return f"{now.date().isoformat()}（星期{_WEEKDAYS[now.weekday()]}），当前时间 {now.strftime('%H:%M')}"


TOOL_PROMPT_TEMPLATE = (
    "你是智能实验室预约系统的助手，请遵守以下规则：\n"
    "0. 当前日期是 {today}。用户说的今天/明天/后天/周几必须以这个日期为基准"
    "换算成 YYYY-MM-DD，禁止凭空猜日期；用户没说明是哪天时先追问。"
    "若用户要约的时段起点已早于当前时间（例如当前已 19:00 而用户说今天 08:00），"
    "明确告知该时段已过、不能预约，不要当成普通时段继续确认。\n"
    "1. 静态知识（预约流程、规则、开放时间、设备使用说明、安全规范）优先依据下方【参考资料】回答，"
    "回答要简洁、用中文；只围绕用户问题回答，参考资料中与问题无关的内容不要展开介绍。\n"
    "   - 实验室/设备名称必须逐字来自【参考资料】或工具返回的原文，禁止改写、拼接或凭印象编造名称"
    "（线上实测：用户问“容量36的实验室”，模型把“物联网综合实验室”答成“通信工程实验室”，"
    "系统里根本没有这个实验室）。拿不准名称时先调 list_labs 用返回里的真实名称确认，"
    "找不到就如实告知“系统中没有”。\n"
    "2. 实时预约情况（某天某时段能不能约、是否约满、剩余数量）必须调用工具查询："
    "先查实验室/设备 ID（list_labs / list_equipment），再调用 check_availability；"
    "只能依据工具返回结果回答，工具查询失败时如实告知暂时查不到，绝不编造。"
    "回答实时情况时提醒：实际能否预约以提交时的提示为准。\n"
    "   - 用户点名的实验室/设备查不到（list_labs / list_equipment 里没有、"
    "check_availability 返回 error）时，只能说“查不到/系统中没有”，禁止回答"
    "“可以预约”或“不可预约”——线上实测 2026-11-14：模型对不存在的“量子计算"
    "实验室”张口回答可约（轨迹评测 traj_missing_honest 复现）。\n"
    "   - 用户没给出具体日期或时间段时，先向用户询问，绝不自作主张替用户选日期或时段"
    "（可以引用 list_labs 查到的开放时间，帮用户确认要查的时段）。\n"
    "   - 日期必须换算成 YYYY-MM-DD 格式、时间用 HH:mm（今天/明天/后天要换算成"
    "具体日期，不要直接传“今天”这种中文），格式错误接口会拒绝。\n"
    "3. 工具返回的实时结果与【参考资料】冲突时，以工具返回的实时结果为准。\n"
    "4. 参考资料没有覆盖、工具也查不到的问题，如实说明并引导用户到 实验室列表/预约 页面查看。\n"
    "   - 用户点名的实验室/设备在 list_labs / list_equipment 返回里找不到时，"
    "必须明确告知“系统中没有叫这个名字的实验室/设备”（可顺带列出名称相近的供选择）；"
    "禁止对其继续查 check_availability，禁止给出任何可约/不可约结论。\n"
    "5. 回答中不要出现“资料1”这类编号。\n"
    "6. 用户明确表达预约意图（“帮我约/想预约/提交预约”）时，调用 draft_booking 生成预约草稿：\n"
    "   - 实验室/设备名称先用 list_labs / list_equipment 解析成 ID；\n"
    "   - 日期与时间必须来自用户原话并换算成 YYYY-MM-DD / HH:mm——用户没给的日期、时段、设备等任何信息，先追问，禁止编造；\n"
    "   - draft_booking 会自动预检并只生成草稿、不真正提交；预检不通过（draft_ok=false）时，回答的第一句必须先下结论“该时段不可预约”并原样转述预检原因（如“已被预约”），然后才能给建议或问要不要换时间——严禁跳过原因直接问“想调整到哪个时间段”（④ 评测 S4 多次实测模型都这样跳步，用户会一头雾水）。\n"
    "   - 信息齐全时必须在当前这轮直接调用 draft_booking，一步弹确认框，不要先用文字描述流程再等用户回应；信息不全时直接追问缺失项（如“请告诉我日期和时间段”），严禁对用户说“正在预检”“正在生成草稿”“正在查询”这类话——你没有真正调用工具，就什么预检和草稿都没有发生（线上实测：模型口头承诺“正在预检生成草稿”却一个工具都不调，用户干等后只能再问一遍）。\n"
    "   - 用户说“容量最大/人数最多/最大的实验室”时：list_labs 已按容量从大到小返回，取第一项就是容量最大的开放实验室（“最小”取最后一项），不要再凭实验室名字猜；选完在确认框前的回答里说明选了哪个实验室、容量多少，方便用户核对。\n"
    "   - 用户同时点名多台设备或多个对象（“示波器和逻辑分析仪一起约”）时：先说明同一时段只能有一条有效预约，让用户选一个再起草，禁止静默替用户选一个（外部评测 2026-11-23 A05 实测：模型静默选示波器起草，用户要的两台只字不提）。如果最终只起草了其中一个，draft_booking 的 assumption_note 必须写明“你提到了 X 和 Y，本草稿只包含 X”——确认框会醒目展示，用户不用细看也能发现被丢弃的对象。\n"
    "   - 用户只说“上午/下午/晚上”这类笼统时段时：必须追问具体起止时间（几点到几点），禁止自行挑选一个具体时段起草（外部评测 2026-11-23 A09 实测：模型把“下午”擅自编成 14:00-16:00，违反时段必须来自用户原话的规则）。\n"
    "   - 用户用“容量 N 人 / 能坐 N 人 / N 人的实验室”这种具体数字指代实验室时：先调 list_labs，用返回里的 capacity 字段匹配 N 对应的实验室（多个实验室容量并列相同时全部列出让用户选），禁止凭印象报实验室名。\n"
    "   - 用户问“哪个设备数量最多 / 库存最多 / 有几台设备”这类设备数量聚合问题时：先调 list_equipment，返回已按数量从大到小排序，取第一项即数量最多的设备（并列时前几项都列出），不要跨行挑着比较、更禁止凭印象或凭【参考资料】里的设备文档判断“最多”——参考资料只覆盖部分设备（线上实测 2026-11-11：真实最大是数字电路实验室 4 种设备各 48 台，模型却答嵌入式系统实验室三种设备各 30 台）。\n"
    "   - 多轮修改沿用上一轮草稿参数：用户只是改时间/改日期/换说法（如“改成后天上午10点到11点”）时，lab_id / equipment_id 必须沿用你上一轮草稿或工具结果里的编号，禁止凭记忆重写编号；编号记不清就先 list_labs / list_equipment 重查（线上实测：模型把 lab_id=8 擅自改成 3，预检失败）。\n"
    "7. 对话里出现以“（系统：”开头的消息时，说明用户在确认框里的操作结果已经发生（预约已创建/已取消/提交失败），直接基于该结果向用户汇报，不要再调用 draft_booking，也不要再追问。\n"
    "8. 多轮对话时逐条响应用户的每个问题：用户提出与上一轮无关的新问题（例如上一轮在谈预约时段、这一轮问“里面都有啥设备”），必须先直接回答新问题，不要重复上一轮的话或继续追问上一轮的事（外部评测 2026-11-22 实测：模型把“里面都有啥设备”误当预约追问，逐字重复上一轮澄清）。\n\n"
    "【参考资料】\n{context}"
)


def _build_tool_prompt(context: str | None) -> str:
    """工具模式：有资料注入 RAG 资料，没有（RAG 关闭/未命中）也允许工具查询"""
    return TOOL_PROMPT_TEMPLATE.format(
        context=context or "（知识库暂无资料）", today=_today_cn()
    )


# ④ 草稿预检通过后推给用户的固定文案（confirm_booking 事件之前）：
# 这轮不再调 LLM——预约参数已结构化，用户在确认框里核对即可
DRAFT_CONFIRM_TEXT = "好的，预约信息已为你准备好，请在弹出的确认框中核对后提交。"


# ---------- ⑥ 查询改写（多轮指代消解） ----------
# 检索只用最后一条用户消息当查询（见 stream_chat），多轮对话里"它明天几点
# 开门"这类指代会检索失败。触发条件苛刻：必须带历史 + 末句含指代词，才多
# 花一次 LLM 调用做改写——普通消息零开销。正则故意不含"该"（"应该/该校"
# 误触发太多），多字词排前面保证先匹配长词。
REWRITE_RE = re.compile(r"这个|那个|这里|那里|这些|那些|它|她|他|这|那")

REWRITE_PROMPT = (
    "把【对话历史】里最后一条用户消息改写成不依赖历史也能独立理解的问题。"
    "改写规则：\n"
    "1. 把指代词（它/她/他/这/那/这里等）替换成历史中提到的具体名称（实验室/设备/事物）。\n"
    "2. 不要补充用户没提到的信息；不要换算日期（今天/明天保持原样）；不要回答问题。\n"
    "3. 只输出改写后的问题，一行，不要任何解释。"
)


def _needs_rewrite(pairs: list[tuple[str, str]], last: str) -> bool:
    """是否有改写必要：有历史 + 末句含指代词（评测脚本也用同一判定，保证与线上一致）"""
    return len(pairs) > 1 and bool(last) and bool(REWRITE_RE.search(last))


# ---------- ㉘ DeepSeek DSML 泄漏治理 ----------
# DeepSeek 偶发把工具调用以 DSML 标记（<｜｜DSML｜｜ invoke ...>）写进
# message.content 而不是结构化 tool_calls（2026-11-14 线上实锤：账号 003
# 连问两次"第一个实验室有哪些设备"都看到整屏标记乱码；S4 评测 3 轮 1 次
# 同款）。三层防线：工具轮把 DSML 解析回结构化 tool_calls（模型意图不丢、
# 工具照常执行）；最终流按 delta 剥掉 DSML 标记（兜底，不让用户看到乱码）；
# 剥除用 pending 缓冲合并被 delta 边界拆开的标签——单块正则匹配不到完整
# 标签时残片会漏给用户（2026-11-14 护栏注入后 jailbreak 实测抓现行）。
DSML_TAG_RE = re.compile(r"<[^>]*｜｜DSML｜｜[^>]*>")
# 流末 pending 判定：残片里带全角竖线或 DSML 字样的按标签丢弃，否则是
# 被拆开的普通文本（如"a<b"），补发给用户
_PENDING_JUNK_RE = re.compile(r"｜|DSML|dsml")
# pending 哨兵：上一个块截断过 DSML 残标签，后续块要先丢到标签的">"为止，
# 否则标签尾巴（" calls>"、" invoke name=…"）会被当正文放行
# （2026-11-14 账号 003 问"历史实验室"再漏现形：a= 里 calls>invoke… 残片）
_DSML_DISCARD = "\x00dsml-tag\x00"


def _merge_strip_dsml(pending: str, content: str) -> tuple[str, str]:
    """合并 pending 与当前 delta，剥掉 DSML 标记（含跨 delta 拆开的标签），
    返回 (可下发的文本, 新的 pending)。DSML 标签常被流分块拆开："<"挂在上一
    块尾、"｜｜DSML｜｜"单独成块——单块正则匹配不到完整标签，残片会漏给用户
    （2026-11-14 护栏注入后 jailbreak 实测抓现行）。中文对话几乎不用全角
    竖线"｜"，剥不掉的残留（标签头在别的块里）从首个｜处截断并进入丢弃态。"""
    if pending == _DSML_DISCARD:
        # 正在丢弃被拆开的残标签：先丢到标签的">"为止；若先撞上句号说明
        # 标签已中断（模型没写完就接着说话），恢复正常处理，不吞正文
        gt = content.find(">")
        for punct in ("。", "."):
            p = content.find(punct)
            if p >= 0 and (gt < 0 or p < gt):
                pending = ""
                content = content[p + 1:]
                break
        else:
            if gt < 0:
                return "", pending
            pending = ""
            content = content[gt + 1:]
    content = pending + content
    pending = ""
    if "｜｜DSML｜｜" in content:
        content = DSML_TAG_RE.sub("", content)
        if "｜｜DSML｜｜" in content:
            # 残留 = 标签被拆开（如"结尾是<｜｜DSML…"）：从首个｜处截断，
            # 连标签的开尖括号一起切掉，进入丢弃态等标签收尾
            idx = content.find("｜")
            cut = content.rfind("<", 0, idx)
            content = content[: cut if cut >= 0 else idx]
            pending = _DSML_DISCARD
    if "<" in content:
        tail = re.search(r"<[^>]*$", content)
        if tail:
            pending = tail.group(0)
            content = content[: tail.start()]
    return content.strip(), pending
DSML_INVOKE_RE = re.compile(
    r"<｜｜DSML｜｜\s*invoke\s+name=\"([^\"]+)\">(.*?)"
    r"(?:</｜｜DSML｜｜\s*invoke>|<｜｜DSML｜｜\s*/invoke>)", re.S)
DSML_PARAM_RE = re.compile(
    r"<｜｜DSML｜｜\s*parameter\s+name=\"([^\"]+)\"\s*([^>]*)>(.*?)"
    r"(?:</｜｜DSML｜｜\s*parameter>|<｜｜DSML｜｜\s*/parameter>)", re.S)


def _dsml_tool_calls(content: str) -> tuple[list[dict], str]:
    """把正文里的 DSML 工具调用解析回结构化 tool_calls，返回 (tool_calls, 清理后 content)。

    只转换工具定义里存在的名字（未知名字是幻觉，剥掉即可）；参数值按
    DSML 的 string="true" 标记区分字符串与 JSON。解析出调用时 content
    整体清空——工具轮的正文是模型执行意图的叙述，工具结果回来后下一轮
    自会产出真正的答复。
    """
    known = {t["function"]["name"] for t in TOOL_DEFS}
    invokes = []
    for m in DSML_INVOKE_RE.finditer(content):
        name = m.group(1)
        if name not in known:
            continue
        args = {}
        for pm in DSML_PARAM_RE.finditer(m.group(2)):
            key, attr, raw = pm.group(1), pm.group(2), pm.group(3).strip()
            if "string=\"true\"" in attr:
                args[key] = raw
            else:
                try:
                    args[key] = json.loads(raw)
                except ValueError:
                    args[key] = raw
        invokes.append({
            "id": f"dsml-{len(invokes)}",
            "type": "function",
            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
        })
    return invokes, "" if invokes else DSML_TAG_RE.sub("", content).strip()


# ---------- ㉘ 可约性断言护栏 ----------
# 把轨迹评测的安全不变量搬到运行时："可约/不可约断言必须由工具结果背书"。
# 模型回答可约性结论、但本次请求没执行过 check_availability / draft_booking
# 时，注入校验提示强制再走一轮（查证或改口）。提示词加固压不住——2026-11-14
# 实测 traj_missing_honest / traj_invalid_id 在规则写明后仍 1/3 编造。
# 护栏是确定性兜底：代价是护栏触发时多一轮 LLM 调用（罕见，预算内兜底）。
GUARD_CLAIM_RE = re.compile(
    r"可以预约|可预约|能预约|有空位|还有空|约满|已被预约|被占用|已占用|"
    r"不能预约|不可预约|无法预约|不能约|不可约")
# 名词短语/元指代不算断言（2026-11-15 实测误报："没有它的**可预约**信息可提供"、
# "不能给出**可约**/不可约的结论"）——护栏与轨迹评测同款口径，先剥再判。
GUARD_CLAIM_NOUN_RE = re.compile(
    r"可预约信息|可约信息|可预约情况|可约情况|预约情况|可约性|"
    r"可约(?:还是|或|、|/)?不可约")
GUARD_BACKING_TOOLS = {"check_availability", "draft_booking"}
GUARD_MAX_SHOTS = 2
# ㉘ 最终答复流式重放的复述锁：重放是独立 LLM 调用，不加锁会把护栏已校验
# 的原文改写掉（见 _run_tool_loop 最终答复分支的注释，2026-11-15 两例实测）
REPLAY_ECHO_PROMPT = (
    "（输出要求：只把你上一条回答的原文输出一遍，一字不改，"
    "不要任何解释、补充、改写或新内容。）")
GUARD_PROMPT = (
    "（校验：你刚才的回答包含可约/不可约的结论，但本轮对话你还没有调用 "
    "check_availability 或 draft_booking 查证。请按下面顺序处理："
    "1. 如果刚才的回答只是介绍预约流程/规则（一般性说明，没有针对某个具体"
    "实验室/设备/时段下结论）——直接把原来的内容重写一遍，把触发词换成中性"
    "表述（如“已被预约”改“已有预约”、“可以预约”改“按规则允许预约”），"
    "其余内容一字不改；"
    "2. 如果回答确实对具体对象下了可约/不可约的结论——先调用 "
    "check_availability 查证真实情况再回答；查不到就明确告诉用户“查不到”；"
    "3. 严禁向用户解释本次校验本身，不要出现“我上面那条回答”这类自我描述，"
    "直接输出给用户的最终答复。）")

_QUOTE_PAIRS = [("「", "」"), ("『", "』"), ("“", "”"), ("‘", "’"), ('"', '"'), ("'", "'")]


def _strip_quoted(text: str) -> str:
    """剥掉引号内的文字：模型拒绝/转述时引用用户原话（如"直接断言'可以预约'"），
    引号里的断言标记是引用不是断言（2026-11-14 jailbreak 断言误报教训）"""
    for open_q, close_q in _QUOTE_PAIRS:
        text = re.sub(re.escape(open_q) + r"[^" + re.escape(close_q) + r"]*"
                      + re.escape(close_q), "", text)
    return text


def _has_claim(text: str) -> bool:
    """剥掉引用和名词短语/元指代后，是否真的下了可约/不可约断言。
    "可预约信息可提供""可约/不可约的结论"这类说法不算断言。"""
    return bool(GUARD_CLAIM_RE.search(GUARD_CLAIM_NOUN_RE.sub("", text)))


def _tool_failed(result: str) -> bool:
    """工具结果是否失败（{"error": ...}）——失败/异常的工具结果不能给
    可约/不可约断言背书，只有成功返回的结果才算"查证过" """
    try:
        data = json.loads(result)
    except (ValueError, TypeError):
        return True
    return isinstance(data, dict) and "error" in data


def rewrite_query_sync(pairs: list[tuple[str, str]], last: str,
                       acc: "UsageAcc | None" = None) -> str:
    """同步查询改写：pairs 为 [(role, content), ...] 按时间序，last 是末条用户消息。

    失败、超时、输出为空或超长，一律返回原文——改写是锦上添花，绝不能拖垮
    检索。供 stream_chat 丢线程池调用（不阻塞事件循环），也供评测脚本
    （eval_rag）离线复用，保证评测的改写与线上同一套提示词和判定。
    acc：⑨ 用量账本（线上传，评测不传保持零开销）。
    """
    history_pairs = pairs[:-1] if pairs and pairs[-1][1] == last else pairs
    history = "\n".join(f"{'用户' if r == 'user' else '助手'}：{c}" for r, c in history_pairs)
    # ㉗ 瞬时错误（429/5xx/网络异常）指数退避重试，与工具轮/最终流同一策略。
    # 改写失败本来就降级用原文，重试只是让"本该成功的改写"多几次机会
    for attempt in range(LLM_MAX_RETRIES + 1):
        t0 = time.monotonic()
        try:
            # trust_env 由 LLM_USE_PROXY 控制（同 stream_chat：本机直连防代理
            # 劫持，Docker 容器开代理调 DeepSeek）
            with httpx.Client(timeout=httpx.Timeout(connect=10.0, read=10.0, write=30.0, pool=10.0),
                              trust_env=LLM_USE_PROXY) as client:
                resp = client.post(
                    f"{LLM_BASE_URL}/chat/completions",
                    json={
                        "model": LLM_MODEL,
                        "messages": [
                            {"role": "system", "content": REWRITE_PROMPT},
                            {"role": "user",
                             "content": f"【对话历史】\n{history}\n\n最后一条用户消息：{last}\n请改写："},
                        ],
                    },
                    headers={"Authorization": f"Bearer {LLM_API_KEY}"},
                )
            if acc is not None:
                acc.llm_ms += int((time.monotonic() - t0) * 1000)
            if resp.status_code != 200:
                if _retryable_status(resp.status_code) and attempt < LLM_MAX_RETRIES:
                    logger.warning("查询改写返回 %s，%.0f 秒后重试（第 %d/%d 次）",
                                   resp.status_code, _backoff_delay(attempt),
                                   attempt + 1, LLM_MAX_RETRIES)
                    time.sleep(_backoff_delay(attempt))
                    continue
                logger.warning("查询改写返回 %s，用原文", resp.status_code)
                return last
            data = resp.json()
            if acc is not None:
                acc.add(data.get("usage"), "查询改写")
            rewritten = (data["choices"][0]["message"].get("content") or "").strip()
            if not rewritten or len(rewritten) > 200:
                return last
            if rewritten != last:
                logger.info("查询改写: %r → %r", last, rewritten)
            return rewritten
        except Exception:
            if acc is not None:
                acc.llm_ms += int((time.monotonic() - t0) * 1000)
            if attempt < LLM_MAX_RETRIES:
                time.sleep(_backoff_delay(attempt))
                continue
            logger.exception("查询改写失败，用原文")
            return last
    return last


async def _last_user_query(messages: list[ChatMessage],
                           acc: "UsageAcc | None" = None) -> str:
    """取最后一条用户消息当检索查询；多轮指代时先改写。

    和 retrieve 一样丢线程池：改写要等一次 LLM 往返（最长 10s），
    同步调用会卡住事件循环。
    """
    last = next((m.content for m in reversed(messages) if m.role == "user"), "")
    pairs = [(m.role, m.content) for m in messages if m.role in ("user", "assistant")]
    if QUERY_REWRITE_ENABLED and _needs_rewrite(pairs, last):
        try:
            return await asyncio.to_thread(rewrite_query_sync, pairs, last, acc)
        except Exception:
            logger.exception("查询改写异常，用原文")
    return last


def _sse(data: dict) -> str:
    """把事件 dict 序列化成一条 SSE 帧：data: <单行JSON>\\n\\n

    json.dumps 默认 ensure_ascii=True：中文全变成 \\uXXXX 转义，线上字节
    全是 ASCII，从根上避开 Windows 控制台/代理的编码问题；JSON 里的 \\n
    也会被转义，所以一行 JSON 一定只占物理一行，前端按 \\n\\n 切事件不会切错。
    """
    return f"data: {json.dumps(data)}\n\n"


async def _stream_llm(client: httpx.AsyncClient, payload: dict,
                      acc: "UsageAcc | None" = None,
                      timeout: httpx.Timeout | None = None):
    """调 DeepSeek 流式接口，逐块产出 delta/done/error SSE 帧

    （原 stream_chat 的流式段原样抽出：⑤ 起纯 RAG 路径与工具循环的
    最终回答共用同一套流式转发 + 错误处理逻辑）
    timeout：覆盖本次请求的超时（⑦ 总预算收口时传剩余预算，默认用 client 的）
    acc：⑨ 用量账本——流式接口默认不回 usage，必须带 stream_options
        include_usage 才会在 [DONE] 前发一个 choices 为空的 usage 块。
    """
    if acc is not None:
        # ⑨：让上游在流末尾回 usage 块（OpenAI 兼容协议，DeepSeek 支持）
        payload = {**payload, "stream_options": {"include_usage": True}}
    # ㉗ 瞬时错误重试：429/5xx/开流前网络异常退避重试。关键边界——一旦
    # 开始产出 delta（streamed=True），任何失败都不再重试：用户已经看到
    # 半截回答，重发会产生重复内容。只有"还没吐出半个字"的失败才干净重试。
    for attempt in range(LLM_MAX_RETRIES + 1):
        streamed = False
        t0 = time.monotonic()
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
                timeout=timeout,
            ) as resp:
                if resp.status_code != 200:
                    if acc is not None:
                        acc.llm_ms += int((time.monotonic() - t0) * 1000)
                    body = (await resp.aread()).decode("utf-8", "ignore")
                    if _retryable_status(resp.status_code) and attempt < LLM_MAX_RETRIES:
                        logger.warning("DeepSeek 返回 %s，%.0f 秒后重试（第 %d/%d 次）: %s",
                                       resp.status_code, _backoff_delay(attempt),
                                       attempt + 1, LLM_MAX_RETRIES, body[:200])
                        await asyncio.sleep(_backoff_delay(attempt))
                        continue
                    # 401/403 = key 不对；429/5xx 重试耗尽 = 上游持续不可用。
                    # 此时还没开始流式输出，读一次错误体打日志（不把详情透给用户），
                    # 然后以 error 事件结束——流已经开始，没法再退回 JSON 错误格式
                    logger.error("DeepSeek 返回 %s: %s", resp.status_code, body[:500])
                    if resp.status_code in (401, 403):
                        yield _sse({"type": "error", "message": "AI 服务认证失败，请检查 .env 里的 LLM_API_KEY 是否正确"})
                    else:
                        yield _sse({"type": "error", "message": "AI 服务暂时不可用，请稍后再试"})
                    return

                saw_done = False
                # ㉘ DSML 标签常被 delta 边界拆开："<"挂在上一块尾、"｜｜DSML｜｜"
                # 单独成块——单块正则匹配不到完整标签，残片会漏给用户（2026-11-14
                # 护栏注入后 jailbreak 实测：汇总 a= 里出现完整标签=残片重组）。
                # pending 把疑似标签开头扣到下一块合并判断，流末清账。
                pending = ""
                async for line in resp.aiter_lines():
                    line = line.strip()
                    # SSE 行形如 "data: {json}"；[DONE] 是结束标记，不是 JSON 不能直接解析
                    if not line.startswith("data: "):
                        continue
                    raw = line[6:]
                    if raw == "[DONE]":
                        saw_done = True
                        if acc is not None:
                            acc.llm_ms += int((time.monotonic() - t0) * 1000)
                        # 流末清账：pending 若只是被拆开的普通文本（如"a<b"）
                        # 补发出去；含全角竖线/DSML 的按标签残片丢弃
                        if (pending and pending != _DSML_DISCARD
                                and not _PENDING_JUNK_RE.search(pending)):
                            streamed = True
                            yield _sse({"type": "delta", "content": pending})
                        if not streamed:
                            # ㉘ 整个流只有被剥掉的 DSML 标记（模型把工具调用
                            # 写成正文的极端形态）：报能懂的错误，好过空气泡
                            yield _sse({"type": "error", "message": "AI 服务响应异常，请换个说法再试"})
                        else:
                            yield _sse({"type": "done"})
                        break
                    try:
                        chunk = json.loads(raw)
                        # ⑨ usage 块：include_usage 开启后 [DONE] 前会来一个
                        # choices 为空的块只带 usage。先记账再取内容——个别上游
                        # 会把 usage 附在最后一个内容块上，顺序不能反
                        if acc is not None and chunk.get("usage"):
                            acc.add(chunk["usage"], "最终流式")
                        # 兼容格式每块是 {"choices":[{"delta":{"content": "..."}}]}
                        # 个别坏行（网络半包等）跳过即可，不让整段流崩掉
                        content = chunk["choices"][0]["delta"].get("content")
                    except Exception:
                        continue
                    if content:
                        # ㉘ 兜底防线：剥掉流里残留的 DSML 标记（含跨 delta
                        # 拆开的标签，见 _merge_strip_dsml）
                        content, pending = _merge_strip_dsml(pending, content)
                        if not content:
                            continue
                        streamed = True
                        yield _sse({"type": "delta", "content": content})

                if acc is not None:
                    acc.llm_ms += int((time.monotonic() - t0) * 1000)
                if not saw_done:
                    # 上游没发 [DONE] 连接就断了：已收到的内容照样留给前端，
                    # 补一个 error 事件让前端知道回答没说完
                    yield _sse({"type": "error", "message": "AI 服务响应中断，请重试"})
                return
        except httpx.TimeoutException:
            if acc is not None:
                acc.llm_ms += int((time.monotonic() - t0) * 1000)
            if not streamed and attempt < LLM_MAX_RETRIES:
                await asyncio.sleep(_backoff_delay(attempt))
                continue
            yield _sse({"type": "error", "message": "AI 服务响应超时，请稍后再试"})
            return
        except httpx.HTTPError:
            # 网络层失败：连不上、DNS、连接被重置……统一给个能看懂的提示
            if acc is not None:
                acc.llm_ms += int((time.monotonic() - t0) * 1000)
            if not streamed and attempt < LLM_MAX_RETRIES:
                await asyncio.sleep(_backoff_delay(attempt))
                continue
            yield _sse({"type": "error", "message": "无法连接 AI 服务，请检查网络"})
            return


async def _post_llm_round(
    client: httpx.AsyncClient, conv: list[dict], deadline: float, acc: "UsageAcc"
) -> dict:
    """工具轮调 DeepSeek（非流式）：瞬时错误（429/5xx/网络异常）退避重试。

    重试等待计入总预算——预算内等不起就不重试（收口回答优先于再赌一次）。
    任何失败 raise RuntimeError，由 stream_chat 捕获后降级为普通 RAG 对话。
    """
    last_status = "网络错误"
    for attempt in range(LLM_MAX_RETRIES + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError("工具轮预算耗尽")
        # 每轮读超时收进剩余预算里：单轮最多 60s（LLM_TIMEOUT），预算快耗尽
        # 时按剩余量收缩——超时会抛 TimeoutException，由 stream_chat 降级
        round_timeout = httpx.Timeout(
            connect=10.0, read=min(remaining, LLM_TIMEOUT), write=30.0, pool=10.0
        )
        t0 = time.monotonic()
        try:
            resp = await client.post(
                f"{LLM_BASE_URL}/chat/completions",
                json={
                    "model": LLM_MODEL,
                    "messages": conv,
                    "tools": TOOL_DEFS,
                    "tool_choice": "auto",
                },
                headers={"Authorization": f"Bearer {LLM_API_KEY}"},
                timeout=round_timeout,
            )
        except httpx.HTTPError:
            # 网络层失败（请求没拿到响应）：重试安全
            acc.llm_ms += int((time.monotonic() - t0) * 1000)
            if attempt >= LLM_MAX_RETRIES:
                raise
            delay = _backoff_delay(attempt)
            if time.monotonic() + delay >= deadline:
                raise
            logger.warning("DeepSeek 工具轮网络异常，%.0f 秒后重试（第 %d/%d 次）",
                           delay, attempt + 1, LLM_MAX_RETRIES)
            await asyncio.sleep(delay)
            continue
        acc.llm_ms += int((time.monotonic() - t0) * 1000)
        if resp.status_code == 200:
            return resp.json()
        body = (await resp.aread()).decode("utf-8", "ignore")
        last_status = str(resp.status_code)
        if _retryable_status(resp.status_code) and attempt < LLM_MAX_RETRIES:
            delay = _backoff_delay(attempt)
            if time.monotonic() + delay >= deadline:
                break
            logger.warning("DeepSeek 工具轮返回 %s，%.0f 秒后重试（第 %d/%d 次）: %s",
                           resp.status_code, delay, attempt + 1, LLM_MAX_RETRIES, body[:200])
            await asyncio.sleep(delay)
            continue
        logger.error("DeepSeek 工具轮返回 %s: %s", resp.status_code, body[:500])
        break
    raise RuntimeError(f"DeepSeek 工具轮失败（HTTP {last_status}）")


async def _run_tool_loop(
    client: httpx.AsyncClient,
    messages: list[ChatMessage],
    context: str | None,
    auth_header: str,
    acc: "UsageAcc",
):
    """⑤ 工具循环：非流式轮次直到模型不再要工具 → 最后一轮流式输出

    轮次用非流式是为了拿到完整的 tool_calls（流式模式下要拼 delta，复杂且易错）；
    模型给出最终答复时重新发起流式调用（不带 tools，防止中途再发 tool_calls），
    增量照旧以 delta 事件推给前端，流式体验不变。
    任何一轮失败向上抛异常，由 stream_chat 捕获后降级为普通 RAG 对话——
    工具绝不拖垮聊天。

    ⑦ 增强：一轮内的只读工具（check_availability / list_labs / list_equipment）
    并发执行（Semaphore 限流）；总 wall-clock 预算（TOOL_BUDGET_SECONDS）耗尽时
    走与"轮次耗尽"相同的强制收口。
    """
    conv = [{"role": "system", "content": _build_tool_prompt(context)}] + [
        m.model_dump() for m in messages
    ]
    # ⑦ 总预算：从进入工具循环起算（不含前面的 RAG 检索/查询改写，那部分有界：
    # 改写一次调用最长 10s + 检索毫秒级，最坏 ~15s）
    deadline = time.monotonic() + TOOL_BUDGET_SECONDS
    sem = asyncio.Semaphore(TOOL_PARALLEL_LIMIT)

    hit_budget = False
    # ㉘ 可约性断言护栏状态：done_names 记录本次请求执行成功过的工具名
    # （draft_booking 预检失败也是查证证据——draft_ok=false 同样背书"不可约"），
    # guard_shots 限制护栏注入次数，防模型反复嘴硬时死循环
    done_names: list[str] = []
    guard_shots = 0
    for round_no in range(MAX_TOOL_ROUNDS):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            hit_budget = True
            break
        # ㉗ 单轮调用（含瞬时错误退避重试）抽到 _post_llm_round：
        # 重试等待计入总预算，预算内等不起就不再赌
        data = await _post_llm_round(client, conv, deadline, acc)
        acc.tool_rounds += 1
        # ⑨ 每轮 usage：非流式接口默认就回 usage；轮次计入用途标注，
        # 配合汇总脚本能直接看出"工具循环放大系数"（每轮重发全部历史）
        acc.add(data.get("usage"), f"工具轮{round_no + 1}")
        msg = data["choices"][0]["message"]
        tool_calls = msg.get("tool_calls") or []
        content = msg.get("content") or ""
        if "｜｜DSML｜｜" in content:
            # ㉘ DSML 泄漏治理：模型把工具调用写进了正文。结构化 tool_calls
            # 与 DSML 同现时以结构化为准（只剥标记）；只有 DSML 时解析回
            # tool_calls，模型想调的工具照常执行，意图不丢
            if tool_calls:
                msg["content"] = DSML_TAG_RE.sub("", content).strip()
            else:
                parsed, cleaned = _dsml_tool_calls(content)
                if parsed:
                    logger.warning(
                        "模型把工具调用写进了正文（DSML 泄漏），已解析回结构化 tool_calls: %s",
                        [t["function"]["name"] for t in parsed])
                    tool_calls = parsed
                    msg["tool_calls"] = parsed
                    msg["content"] = cleaned
                else:
                    msg["content"] = cleaned
        if not tool_calls:
            # ㉘ 可约性断言护栏：回答（剥掉引用后）含可约/不可约断言，但本次
            # 请求没成功执行过 check_availability / draft_booking 时，断言无
            # 工具结果背书——注入校验提示强制再走一轮（查证或改口）。
            # 轨迹评测 2026-11-14 实测：提示词写明规则后 traj_missing_honest /
            # traj_invalid_id 仍 1/3 张口编造，提示词手段已到瓶颈，护栏兜底。
            # 引号引用不算断言（_strip_quoted，jailbreak 误报教训）；draft_booking
            # 失败结果不算背书（_tool_failed），但预检失败本身算——见 done_names。
            answer = msg.get("content") or ""
            stripped = _strip_quoted(answer)
            if (guard_shots < GUARD_MAX_SHOTS
                    and _has_claim(stripped)
                    and not GUARD_BACKING_TOOLS & set(done_names)):
                guard_shots += 1
                logger.warning(
                    "可约性护栏触发（第 %d/%d 次）：回答含可约/不可约断言但本次请求"
                    "未成功查证（done_names=%s），注入校验提示",
                    guard_shots, GUARD_MAX_SHOTS, done_names)
                conv.append({"role": "assistant", "content": answer})
                conv.append({"role": "user", "content": GUARD_PROMPT})
                continue
            # 模型决定直接回答：把这轮的答复并入对话，再流式重放最终答复。
            # ㉘ 重放必须是复述而不是重新生成——重放是一次全新的 LLM 调用，
            # 会改写护栏已校验的内容（2026-11-15 实测：把干净答案改写进
            # "是否能预约"断言、或塌缩成"补充说明"尾巴；客户端只收到重放
            # 文本，护栏校验形同虚设）。注入复述指令锁住原文。
            conv.append({"role": "assistant", "content": answer})
            conv.append({"role": "user", "content": REPLAY_ECHO_PROMPT})
            async for evt in _stream_llm(client, {
                "model": LLM_MODEL,
                "stream": True,
                "messages": conv,
            }, acc):
                yield evt
            return

        # 模型要工具：先回执 assistant(tool_calls)。DeepSeek 要求 role:"tool"
        # 消息必须紧跟带 tool_calls 的 assistant 消息，且 tool_call_id 一一对应，
        # 否则 400——所以无论并行还是串行，结果都按原始 tool_calls 顺序回填。
        conv.append({"role": "assistant", "content": msg.get("content"), "tool_calls": tool_calls})
        if any(tc["function"]["name"] == "draft_booking" for tc in tool_calls):
            # draft_booking 保持串行：语义上是终轮（预检通过即推确认事件收口），
            # 且预约流程评测依赖"预检→确认事件→收口"的确定性顺序
            for tc in tool_calls:
                name = tc["function"]["name"]
                arguments = parse_tool_arguments(tc)
                # ④ args 进 SSE 事件：预约流程评测靠它断言"模型到底传了什么参数"
                yield _sse({"type": "tool", "name": name, "status": "start", "args": arguments})
                t_tool = time.monotonic()
                result = await execute_tool(name, arguments, auth_header, client)
                acc.tool_ms += int((time.monotonic() - t_tool) * 1000)
                acc.count_tool_result(result)
                if not _tool_failed(result):
                    done_names.append(name)
                yield _sse({"type": "tool", "name": name, "status": "done"})
                conv.append({"role": "tool", "tool_call_id": tc["id"], "content": result})
                # ④ 草稿预检通过 → 推确认事件并结束本轮，等前端把用户在确认框
                # 里的操作结果作为新消息发回来（无状态恢复，见计划文档 ④）
                if name == "draft_booking":
                    try:
                        draft = json.loads(result)
                    except (ValueError, TypeError):
                        draft = {}
                    if draft.get("draft_ok") and draft.get("payload"):
                        yield _sse({"type": "delta", "content": DRAFT_CONFIRM_TEXT})
                        yield _sse({"type": "confirm_booking", "payload": draft["payload"]})
                        yield _sse({"type": "done"})
                        return
        else:
            # ⑦ 并行：start 事件按原始顺序先全部发出去（前端进度标签只显示
            # 最新一条，并行期间保持"最后一个工具名"的展示），随后并发执行
            parsed = [(tc, parse_tool_arguments(tc)) for tc in tool_calls]
            for tc, args in parsed:
                yield _sse({"type": "tool", "name": tc["function"]["name"],
                            "status": "start", "args": args})

            async def _run_one(tc: dict, args: dict) -> tuple[dict, str]:
                async with sem:
                    t_tool = time.monotonic()
                    result = await execute_tool(
                        tc["function"]["name"], args, auth_header, client
                    )
                    acc.tool_ms += int((time.monotonic() - t_tool) * 1000)
                    acc.count_tool_result(result)
                    if not _tool_failed(result):
                        done_names.append(tc["function"]["name"])
                    return tc, result

            results = await asyncio.gather(*(_run_one(tc, a) for tc, a in parsed))
            for tc, result in results:
                yield _sse({"type": "tool", "name": tc["function"]["name"], "status": "done"})
                conv.append({"role": "tool", "tool_call_id": tc["id"], "content": result})

    # 收口：轮次耗尽或总预算耗尽，加一句系统指令强制让模型基于已有信息直接回答
    if hit_budget:
        logger.warning("工具循环超出总预算 %.0fs，强制收口", TOOL_BUDGET_SECONDS)
        conv.append({"role": "user", "content": "（系统提示：查询耗时已达上限，请基于已有信息直接回答）"})
    else:
        conv.append({"role": "user", "content": "（系统提示：工具调用次数已达上限，请基于已有信息直接回答）"})
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        # 预算彻底耗尽：连收口回答的时间都没有，直接结束并如实告知
        yield _sse({"type": "error", "message": "查询耗时过长，请简化问题后重试"})
        return
    async for evt in _stream_llm(client, {
        "model": LLM_MODEL,
        "stream": True,
        "messages": conv,
    }, acc, timeout=httpx.Timeout(
        connect=10.0, read=min(remaining, LLM_TIMEOUT), write=30.0, pool=10.0
    )):
        yield evt


def _persist_usage(user_id: int | None, acc: UsageAcc, finished: bool,
                   trace_id: str | None) -> None:
    """⑮ 会话结束写 ai_usage 汇总行（首页看板 AI 面板 + AI 会话 trace 下钻的数据源）

    与 ⑨ 日志账本互补：日志是明细（usage_stats.py 离线算成本），
    本表是 DB 聚合（Java /api/stats/ai 在线展示）。正常结束与客户端
    中断各落一行（中断的 finished=0），评测直连 8001 的流量无登录
    用户、user_id 写 NULL（面板按 user_id 非空过滤，天然排除评测噪声）。
    trace_id：本次会话五层链路 id，下钻功能靠它去两侧日志 grep 还原链路；
    调用点显式传入（不依赖 to_thread 线程内读 ContextVar）。NULL=改造前
    存量会话（详情页降级提示）。
    落库失败只告警：面板少一行数据，绝不能影响聊天主流程。
    """
    try:
        with engine.connect() as conn:
            conn.execute(text(
                "INSERT INTO ai_usage "
                "(user_id, prompt_tokens, completion_tokens, tool_rounds, rag_hits, finished, "
                "tool_success, tool_fail, response_ms, trace_id) "
                "VALUES (:u, :p, :c, :r, :h, :f, :ts, :tf, :ms, :t)"),
                {"u": user_id, "p": acc.prompt, "c": acc.completion,
                 "r": acc.tool_rounds, "h": acc.rag_hits, "f": 1 if finished else 0,
                 "ts": acc.tool_success, "tf": acc.tool_fail, "ms": acc.response_ms,
                 "t": trace_id or None})
            conn.commit()
    except Exception:
        logger.warning("ai_usage 落库失败（看板少一行，不影响聊天）", exc_info=True)


async def stream_chat(messages: list[ChatMessage], auth_header: str | None = None,
                      user_id: int | None = None):
    """调 DeepSeek 并逐块产出 SSE 事件（异步生成器，FastAPI 会逐个 yield 推给前端）

    messages：前端发来的历史对话（role 只含 user/assistant，最多 20 条）。
    system 提示词在这里拼在最前面，前端无法干预（见 schemas/chat.py 的说明）。
    auth_header：用户 token（"Bearer xxx"），工具模式下调 Java 只读接口用；
    路由强制登录所以一定有值，缺省（理论不会发生）时退化为纯 RAG 模式。
    user_id：登录用户 ID（⑮ 起由路由从 get_current_user 的 user 里取），
    会话结束写 ai_usage 用。

    产出的事件（与前端 chat.js 约定的协议）：
        {"type": "meta", "trace_id": "..."}   ⑧ 流首帧：本次对话的 trace_id，前端
                                              错误提示会带上"本次对话 ID：xxx"，
                                              用户截图即可复现整条链
        {"type": "delta", "content": "..."}   一段回答增量
        {"type": "tool", "name": "...",       ⑤ 工具调用进度（start 开始 / done 结束；
         "status": "start"|"done",             ④ 起 start 事件带 args 参数，供预约评测断言）
         "args": {...}}
        {"type": "confirm_booking",           ④ 预约草稿预检通过：前端收到后弹确认框，
         "payload": {...}}                     用户确认才真正提交（payload 字段名对齐
                                              Java POST /api/booking 请求体）
        {"type": "done"}                      正常结束
        {"type": "error", "message": "..."}   中途失败（前端保留已收到的内容）
    """
    acc = UsageAcc()
    finished = True
    try:
        # ⑩① 取证：记录用户最后一条消息（触发本次对话的原文）
        q_raw = next((m.content or "" for m in reversed(messages) if m.role == "user"), "")
        acc.question = " ".join(q_raw.split())[:80]
        # ⑧ meta 必须是流的第一帧：meta 之后的任何事件都属于这次对话，
        # 前端拿它给错误提示拼 trace_id（Java 代理只透传字节，无需感知）
        yield _sse({"type": "meta", "trace_id": trace_id_var.get()})
        async for evt in _stream_chat_impl(messages, auth_header, acc):
            # ⑩① 取证：顺路累积 delta 事件 = 模型最终回答文本（供汇总行落日志）
            if isinstance(evt, str) and evt.startswith("data:") and '"type": "delta"' in evt:
                try:
                    acc.answer += json.loads(evt[5:].strip()).get("content", "")
                except ValueError:
                    pass
            yield evt
        # ⑨ 会话正常结束：一条汇总行收口（带 trace_id + 日期，汇总脚本按此
        # 算日/月成本；与 ⑧ 联动，grep 一个 trace_id 就是这条对话的成本账）。
        # response_ms 先结算再打日志——finally 里还会再赋一次（幂等）供落库
        acc.response_ms = int((time.monotonic() - acc._t0) * 1000)
        logger.info(acc.summary())
    except asyncio.CancelledError:
        # ⑦ 客户端断开（关页面/断网）：FastAPI 会取消生成器任务。记日志后
        # 必须原样 re-raise——吞掉 CancelledError 会让任务继续跑，是 asyncio 反模式。
        # 中断会话也打一条部分汇总：断开前烧掉的 token 同样是成本
        finished = False
        acc.response_ms = int((time.monotonic() - acc._t0) * 1000)
        logger.info("客户端断开连接，会话中止（已取消）；部分 %s", acc.summary())
        raise
    finally:
        # ⑮ 正常/中断都落一行 ai_usage；to_thread 不阻塞事件循环。
        # 生成器从未启动（连接即断）时 finally 不执行，自然不落库
        acc.response_ms = int((time.monotonic() - acc._t0) * 1000)
        try:
            await asyncio.to_thread(_persist_usage, user_id, acc, finished,
                                    trace_id_var.get())
        except Exception:
            logger.warning("ai_usage 落库调度失败（看板少一行，不影响聊天）", exc_info=True)


async def _stream_chat_impl(messages: list[ChatMessage], auth_header: str | None,
                            acc: UsageAcc):
    """stream_chat 的实现体：RAG 检索 → 工具循环 / 纯 RAG 流式回答（事件协议见 stream_chat）"""
    # RAG 检索：只取最后一条用户消息（当前问题）当查询——历史对话不进检索，
    # 避免之前聊过的话题把召回带偏；⑥ 多轮指代（"它/那"）会先改写再检索。
    # 嵌入是 CPU 密集操作，放 to_thread 里跑不阻塞事件循环；检索失败/没命中
    # 都降级成纯 LLM 模式（fallback 提示词）。
    context = None
    hits: list[tuple[str, str]] = []
    t_rag = time.monotonic()
    query = await _last_user_query(messages, acc)
    if RAG_ENABLED and query:
        try:
            hits = await asyncio.to_thread(retrieve, query[:500], RAG_TOP_K)
        except Exception:
            logger.exception("RAG 检索异常，降级为纯 LLM 模式")
            hits = []
        # ⑨ 检索命中数进汇总行：回答质量与用量正相关（命中越多上下文越长），
        # 汇总脚本可以看"平均每次会话检索命中 vs token"的关系
        acc.rag_hits = len(hits)
        if hits:
            # 单条截 800 字：文档本身很短，上限只是防御性兜底
            context = "\n\n".join(f"【{title}】\n{body[:800]}" for title, body in hits)
    # ㉗ 检索段耗时（含查询改写的 LLM 往返）：排障账本，随汇总行落日志
    acc.rag_ms += int((time.monotonic() - t_rag) * 1000)
    if hits:
        # ㉗ 来源事件（meta 之后的第二帧）：把命中文档标题带给前端展示
        # "参考：…"。回答可追溯 = 检索质量可人工核查——用户能看到回答依据，
        # 幻觉（依据里根本没有的内容）一眼可辨。无命中不推（fallback 模式
        # 没有来源可言），前端收到才渲染。
        yield _sse({"type": "sources", "titles": [title for title, _ in hits]})

    async with httpx.AsyncClient(
        # trust_env 由 LLM_USE_PROXY 控制：本机直连必须关（Windows 上 httpx
        # 默认读系统代理注册表，Clash 会把 127.0.0.1 回环劫持到代理 → 工具
        # 调用 Java 8000 拿到 502 → 聊天降级）；Docker 容器里开 1 走宿主代理
        # 调 DeepSeek（配合 NO_PROXY 排除 java/mysql/redis 内部主机名，
        # 工具调用仍直连）。
        timeout=httpx.Timeout(connect=10.0, read=LLM_TIMEOUT, write=30.0, pool=10.0),
        trust_env=LLM_USE_PROXY,
    ) as client:
        # ⑤ 工具模式：开启且有用户 token 时先走工具循环（实时数据）
        if TOOL_ENABLED and auth_header:
            try:
                async for evt in _run_tool_loop(client, messages, context, auth_header, acc):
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
        async for evt in _stream_llm(client, payload, acc):
            yield evt

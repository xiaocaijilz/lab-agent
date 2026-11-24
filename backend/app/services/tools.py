"""⑤ 工具调用：把 Java 后端的只读接口包装成 DeepSeek function-calling 工具

调用链：services/chat.py 的工具循环 → execute_tool() → Java 8000 的只读接口。
关键约定：
  · Authorization 头用发起对话的用户 token 原样转发（Java 端共享 JWT 密钥验签），
    所以查询天然是"以该用户身份"的（user_conflict 规则能看到用户自己的预约）；
  · Java envelope code != 200 时把 message 变成 {"error": ...} 交回模型，让模型如实转述；
  · 任何网络/解析失败都返回 error JSON，绝不抛异常——工具坏了聊天也不能 500。
"""

import json
import logging

import httpx

from app.common.trace import trace_id_var
from app.config import BOOKING_DRAFT_ENABLED, JAVA_BASE_URL

logger = logging.getLogger(__name__)

# 工具请求单独的超时：查 Java 只读接口应该是毫秒级，10 秒是"挂了就别等"的保险
TOOL_TIMEOUT = 10.0

# 三个工具的 OpenAI/DeepSeek function schema（与 DeepSeek 的 tool_calls 协议一致）。
# 刻意不加 strict / additionalProperties:false——DeepSeek 会拒绝或忽略这些字段。
TOOL_DEFS = [
    {
        "type": "function",
        "function": {
            "name": "check_availability",
            "description": (
                "查询实验室或设备在指定日期和时段的实时可预约状态（是否可约、"
                "剩余库存/容量）。凡涉及“某天某时段能不能约/有没有空/是否约满”"
                "必须调用本工具，禁止凭空回答。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "lab_id": {
                        "type": "integer",
                        "description": "实验室 ID（用户说实验室名称时，先用 list_labs 解析成 ID）",
                    },
                    "equipment_id": {
                        "type": "integer",
                        "description": "设备 ID，可选；不填表示查询整间实验室",
                    },
                    "date": {
                        "type": "string",
                        "description": (
                            "预约日期，格式 YYYY-MM-DD（如 2026-11-03）。"
                            "用户说的今天/明天必须换算成具体日期，不要传中文日期。"
                        ),
                    },
                    "start_time": {"type": "string", "description": "开始时间，24 小时制 HH:mm"},
                    "end_time": {"type": "string", "description": "结束时间，24 小时制 HH:mm"},
                },
                "required": ["lab_id", "date", "start_time", "end_time"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_labs",
            "description": (
                "查询全部实验室实时列表（ID、名称、位置、容纳人数、开放时间、状态）。"
                "用于把实验室名称解析成 ID，或回答当前有哪些实验室。"
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_equipment",
            "description": (
                "按关键字或实验室查询设备实时列表（ID、名称、规格、数量、状态）。"
                "用于把设备名称解析成 ID，或回答某实验室当前有哪些设备。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "设备名称关键字，可选"},
                    "lab_id": {"type": "integer", "description": "按实验室过滤，可选"},
                },
            },
        },
    },
]

# ④ 预约草稿工具：内嵌预检 + 起草，只返回结构化参数、绝不写库。
# 写库必须由用户在前端确认框点"确认"后由前端调 Java POST /api/booking
# 完成（human-in-the-loop：模型起草、人签章）。
DRAFT_BOOKING_DEF = {
    "type": "function",
    "function": {
        "name": "draft_booking",
        "description": (
            "当用户明确表达预约意图（“帮我约/想预约/提交预约”）且实验室、"
            "日期、时段信息齐全时调用：生成预约草稿并自动预检实时可约性。"
            "本工具只生成草稿、绝不真正提交；真正提交必须由用户在弹窗确认"
            "后完成。用户没给的日期/时段/设备等信息禁止编造，先追问。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "lab_id": {
                    "type": "integer",
                    "description": "实验室 ID（用户说实验室名称时，先用 list_labs 解析成 ID）",
                },
                "equipment_id": {
                    "type": "integer",
                    "description": "设备 ID，可选；不填表示预约整间实验室（说设备名称时先用 list_equipment 解析成 ID）",
                },
                "date": {
                    "type": "string",
                    "description": "预约日期，格式 YYYY-MM-DD；今天/明天/后天必须换算成具体日期，不要传中文日期",
                },
                "start_time": {"type": "string", "description": "开始时间，24 小时制 HH:mm；上午/下午/几点必须换算成具体时刻"},
                "end_time": {"type": "string", "description": "结束时间，24 小时制 HH:mm"},
                "remark": {"type": "string", "description": "备注，可选；只有用户明确提到时才填写"},
                "assumption_note": {
                    "type": "string",
                    "description": (
                        "假设说明，可选但强烈建议填：当用户提到多个对象而你只选了"
                        "其中一个（如“示波器和逻辑分析仪一起约”但你只起草了示波器）、"
                        "或你做了任何用户没明说的假设时，在这里写明，例如"
                        "“你提到了示波器和逻辑分析仪，本草稿只包含示波器”。"
                        "没有丢弃或假设时留空。"
                    ),
                },
            },
            "required": ["lab_id", "date", "start_time", "end_time"],
        },
    },
}

# ④ 开关：关闭时 draft 不进注册表，模型不可见 → 行为与 ⑤ 完全一致
if BOOKING_DRAFT_ENABLED:
    TOOL_DEFS.append(DRAFT_BOOKING_DEF)


async def _get_json(
    client: httpx.AsyncClient,
    path: str,
    auth_header: str,
    params: dict | None = None,
) -> str:
    """GET Java 只读接口，把 envelope 转成给大模型的 JSON 字符串（ensure_ascii=False）。

    envelope code != 200 / HTTP 非 2xx / 网络异常 → {"error": message}，
    不抛异常——工具挂了要让模型"如实告知查不到"，而不是把整个聊天搞 500。
    """
    # ⑧ trace_id：把对话 trace 带进 Java 工具接口（链路第五层）——Java 侧
    # TraceIdFilter 收进 MDC，工具查询的日志与这次对话可 grep 关联。
    # ContextVar 在工具执行的任务上下文里取值，与对话同 trace。
    headers = {"Authorization": auth_header, "X-Trace-Id": trace_id_var.get()}
    try:
        resp = await client.get(
            f"{JAVA_BASE_URL}{path}", headers=headers, params=params, timeout=TOOL_TIMEOUT
        )
    except httpx.HTTPError as e:
        logger.warning("工具请求失败 %s: %s", path, e)
        return json.dumps({"error": "工具服务暂不可用，请稍后再试"}, ensure_ascii=False)
    try:
        body = resp.json()
    except ValueError:
        return json.dumps(
            {"error": f"工具返回异常（HTTP {resp.status_code}）"}, ensure_ascii=False
        )
    if resp.status_code != 200 or body.get("code") != 200:
        message = body.get("message") or f"HTTP {resp.status_code}"
        return json.dumps({"error": message}, ensure_ascii=False)
    return json.dumps(body.get("data"), ensure_ascii=False)


def parse_tool_arguments(tool_call: dict) -> dict:
    """tool_call["function"]["arguments"] 是 JSON 字符串；解析失败返回 {}（交给工具报错）"""
    raw = (tool_call.get("function") or {}).get("arguments") or "{}"
    try:
        args = json.loads(raw)
        return args if isinstance(args, dict) else {}
    except (ValueError, TypeError):
        logger.warning("工具参数不是合法 JSON：%r", raw)
        return {}


async def execute_tool(
    name: str,
    arguments: dict,
    auth_header: str | None,
    client: httpx.AsyncClient,
) -> str:
    """按名分发工具；返回字符串（作为 role:"tool" 消息的 content）"""
    if not auth_header:
        return json.dumps({"error": "缺少用户凭证，无法查询实时数据"}, ensure_ascii=False)

    if name == "check_availability":
        # 必填参数缺失时直接把缺失项报给模型（模型下一轮通常会自行修正）
        missing = [k for k in ("lab_id", "date", "start_time", "end_time") if k not in arguments]
        if missing:
            return json.dumps({"error": f"缺少参数：{', '.join(missing)}"}, ensure_ascii=False)
        params = {
            "lab_id": arguments["lab_id"],
            "date": arguments["date"],
            "start_time": arguments["start_time"],
            "end_time": arguments["end_time"],
        }
        if arguments.get("equipment_id") is not None:
            params["equipment_id"] = arguments["equipment_id"]
        raw = await _get_json(client, "/api/booking/availability", auth_header, params)
        # 不可约时把"必须转述原因"的指令写进返回值（与 draft_booking 的
        # model_hint 同款）：④ 评测 S4 实测模型拿到不可约结果后常跳过原因
        # 直接问"想换到哪个时间段"（三跑两挂），指令跟着数据走比系统
        # 提示词里的规则更接近模型的注意力焦点。
        try:
            result = json.loads(raw)
            if isinstance(result, dict) and result.get("available") is False:
                reason = result.get("reason") or "该时段已被预约或不可用"
                result["model_hint"] = (
                    f"该时段不可预约，原因：{reason}。你的回答第一句必须先下结论"
                    f"“该时段不可预约，原因：{reason}”，然后才能问用户"
                    f"要不要换时间或给建议——严禁跳过原因直接问"
                    f"“想调整到哪个时间段”。"
                )
                return json.dumps(result, ensure_ascii=False)
        except ValueError:
            pass
        return raw

    if name == "list_labs":
        raw = await _get_json(
            client, "/api/lab/student", auth_header, {"page": 1, "page_size": 100}
        )
        # 只留模型用得上的字段，避免无关内容稀释注意力
        try:
            items = json.loads(raw)
            if isinstance(items, dict) and "error" in items:
                return raw
            trimmed = [
                {
                    "id": l["id"],
                    "name": l["name"],
                    "location": l.get("location"),
                    "capacity": l.get("capacity"),
                    "open_time": l.get("open_time"),
                    "close_time": l.get("close_time"),
                    "status": l.get("status"),
                }
                for l in items.get("items", [])
            ]
            # 按容量降序返回：模型有"取列表第一项"的惯性（线上实测：用户要
            # "容量最大的实验室"，模型不比较 capacity 直接取第一项，把 24 人
            # 的机器人实验室当最大约了出去）。数据顺序与模型惯性对齐——
            # 第一项即容量最大，模型"拿第一个"也拿不错；提示词里同步写明。
            trimmed.sort(key=lambda l: -(l.get("capacity") or 0))
            return json.dumps(trimmed, ensure_ascii=False)
        except (ValueError, TypeError, KeyError, AttributeError):
            return json.dumps({"error": "实验室列表解析失败"}, ensure_ascii=False)

    if name == "list_equipment":
        params = {"page": 1, "page_size": 100}
        if arguments.get("keyword"):
            params["keyword"] = arguments["keyword"]
        if arguments.get("lab_id") is not None:
            params["lab_id"] = arguments["lab_id"]
        raw = await _get_json(client, "/api/equipment/list", auth_header, params)
        try:
            items = json.loads(raw)
            if isinstance(items, dict) and "error" in items:
                return raw
            trimmed = [
                {
                    "id": e["id"],
                    "name": e["name"],
                    "spec": e.get("spec"),
                    "quantity": e.get("quantity"),
                    "status": e.get("status"),
                    "lab_id": e.get("lab_id"),
                    "lab_name": e.get("lab_name"),
                }
                for e in items.get("items", [])
            ]
            # 按数量降序返回：与 list_labs 的容量降序同款治理——模型有
            # "取列表第一项"的惯性（线上实测 2026-11-11：用户问"哪个设备
            # 数量最多"，模型不跨行比较 quantity，答了 30 台的嵌入式三件套，
            # 真实最大是 48 台的数字电路实验室四件套）。数据顺序与模型惯性
            # 对齐，第一项即数量最多（并列时前几项都是）。
            trimmed.sort(key=lambda e: -(e.get("quantity") or 0))
            return json.dumps(trimmed, ensure_ascii=False)
        except (ValueError, TypeError, KeyError, AttributeError):
            return json.dumps({"error": "设备列表解析失败"}, ensure_ascii=False)

    if name == "draft_booking":
        # ④ 预约草稿：内嵌预检（check_availability 同款查询）——一次调用完成
        # "预检+起草"，比"先 check_availability 再 draft"少一个漏检的失败
        # 模式。预检通过 → draft_ok + 结构化 payload（字段名对齐 Java 的
        # POST /api/booking 请求体）；预检不通过 → draft_ok=false + 预检
        # 原因（中文），由模型转述、不出确认事件。任何情况都不写库。
        missing = [k for k in ("lab_id", "date", "start_time", "end_time") if k not in arguments]
        if missing:
            return json.dumps({"error": f"缺少参数：{', '.join(missing)}"}, ensure_ascii=False)
        # ㉘ lab_id 校验：模型多轮修改时会凭记忆换编号（2026-11-15 实测 S8
        # 二轮把 lab_id=8 幻觉成 3 → availability 404 → 预检静默失败）。
        # 起草前先查实验室列表核对编号，不存在就返回明确 error，让模型走
        # list_labs 自愈；查列表失败不阻塞起草（校验是防御，不是新依赖）。
        _labs: list[dict] = []
        try:
            labs_raw = await _get_json(
                client, "/api/lab/student", auth_header, {"page": 1, "page_size": 100}
            )
            _labs = (json.loads(labs_raw) or {}).get("items", []) or []
            if _labs and not any(
                    str(_lab.get("id")) == str(arguments["lab_id"]) for _lab in _labs):
                return json.dumps(
                    {"error": f"lab_id={arguments['lab_id']} 在系统中不存在，"
                              f"请先调用 list_labs 查证正确的实验室编号"},
                    ensure_ascii=False,
                )
        except (ValueError, TypeError, KeyError, AttributeError):
            _labs = []
        params = {
            "lab_id": arguments["lab_id"],
            "date": arguments["date"],
            "start_time": arguments["start_time"],
            "end_time": arguments["end_time"],
        }
        if arguments.get("equipment_id") is not None:
            params["equipment_id"] = arguments["equipment_id"]
        raw = await _get_json(client, "/api/booking/availability", auth_header, params)
        try:
            precheck = json.loads(raw)
        except ValueError:
            precheck = {}
        if not isinstance(precheck, dict) or "available" not in precheck:
            return json.dumps({"error": "预检失败，暂时无法起草预约，请稍后再试"}, ensure_ascii=False)
        # payload 字段名 = Java POST /api/booking 请求体字段名，前端确认框
        # 原样转发即可提交；展示字段（名称/预检）一并带上，确认框直接显示
        payload = {
            "lab_id": arguments["lab_id"],
            "book_date": arguments["date"],
            "start_time": arguments["start_time"],
            "end_time": arguments["end_time"],
        }
        if arguments.get("equipment_id") is not None:
            payload["equipment_id"] = arguments["equipment_id"]
        if arguments.get("remark"):
            payload["remark"] = arguments["remark"]
        # ⑩·续7 A05 加固（2026-11-24）：模型静默丢弃用户提到的其他对象时，
        # 把"假设说明"显式带进草稿——前端确认框醒目展示，用户不用细看也能
        # 发现"你提到了 A 和 B，本草稿只包含 A"。代码级字段 + 前端展示，
        # 不依赖模型自觉（模型漏填时字段缺省，确认框照常显示草稿内容）
        if arguments.get("assumption_note"):
            payload["assumption_note"] = arguments["assumption_note"]
        if not precheck.get("available"):
            # 预检不通过：把"必须转述原因"的指令直接写进工具返回值——
            # 提示词里这条规则模型遵守率只有约 1/3（④ 评测 S4 三跑两挂，
            # 模型总是跳过原因直接问"想换到哪个时间段"）。工具结果是模型
            # 注意力最高的上下文，指令跟着数据走比写在系统提示词里更管用。
            reason = precheck.get("reason") or "该时段已被预约或不可用"
            return json.dumps(
                {
                    "draft_ok": False,
                    "precheck": precheck,
                    "model_hint": (
                        f"预检不通过：{reason}。你的回答第一句必须先下结论"
                        f"“该时段不可预约，原因：{reason}”，然后才能问用户"
                        f"要不要换时间或给建议——严禁跳过原因直接问"
                        f"“想调整到哪个时间段”。"
                    ),
                },
                ensure_ascii=False,
            )
        payload["lab_name"] = precheck.get("lab_name")
        if precheck.get("equipment_name"):
            payload["equipment_name"] = precheck["equipment_name"]
        # 展示字段：容纳人数——availability 不返回 capacity。实验室列表在
        # 上面 lab_id 校验时已查过一次，直接复用（查询失败时 _labs 为空、
        # 只是确认框不显示人数，不阻塞起草）。
        for _lab in _labs:
            if str(_lab.get("id")) == str(arguments["lab_id"]) and _lab.get("capacity") is not None:
                payload["lab_capacity"] = _lab["capacity"]
                break
        payload["precheck"] = {
            "available": True,
            "reason": precheck.get("reason"),
            "open_time": precheck.get("open_time"),
            "close_time": precheck.get("close_time"),
        }
        return json.dumps({"draft_ok": True, "payload": payload}, ensure_ascii=False)

    return json.dumps({"error": f"未知工具：{name}"}, ensure_ascii=False)

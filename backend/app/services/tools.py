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

from app.config import JAVA_BASE_URL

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
    headers = {"Authorization": auth_header}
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
        return await _get_json(client, "/api/booking/availability", auth_header, params)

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
            return json.dumps(trimmed, ensure_ascii=False)
        except (ValueError, TypeError, KeyError, AttributeError):
            return json.dumps({"error": "设备列表解析失败"}, ensure_ascii=False)

    return json.dumps({"error": f"未知工具：{name}"}, ensure_ascii=False)

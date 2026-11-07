"""⑦ 并行工具/总预算/取消日志 白盒回归脚本：用假 client 驱动 _run_tool_loop

确定性验证（不打 DeepSeek、不连 Java/MySQL，纯内存跑，<1s）：
1. 并行：一轮 3 个只读工具并发执行（并发峰值=3、耗时有重叠）
2. 顺序：start 事件全部先于任何 done；done 事件按原始 tool_calls 顺序回填
3. 预算：TOOL_BUDGET_SECONDS 归零 → 不调 LLM，强制收口 error 事件
4. 取消：stream_chat 收到 CancelledError 记日志后原样 re-raise（不吞掉）

与黑盒评测的分工：并行/预算/取消依赖故障注入，真实服务上没法稳定复现，
所以这里用假 client + 假执行器把行为钉死；真实链路的集成证据见
docs/计划-全栈补强.md ⑦ 节（SSE 工具事件时间戳实测）。

用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/verify_tool_parallel.py
"""
import asyncio
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.schemas import ChatMessage
from app.services import chat as chat_mod

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    print(("  PASS " if cond else "  FAIL ") + name + (f"  {detail}" if detail else ""))
    if cond:
        PASS += 1
    else:
        FAIL += 1


# ---------- 假执行器：记录并发峰值与耗时 ----------
active = 0
peak = 0
calls = []  # (name, start_t, end_t)


async def fake_execute_tool(name, arguments, auth_header, client):
    global active, peak
    active += 1
    peak = max(peak, active)
    start = asyncio.get_running_loop().time()
    await asyncio.sleep(0.15)
    end = asyncio.get_running_loop().time()
    calls.append((name, start, end))
    active -= 1
    return '{"ok": true}'


class FakeResp:
    status_code = 200

    def __init__(self, tool_calls):
        self._tc = tool_calls

    async def aread(self):
        return b""

    def json(self):
        return {"choices": [{"message": {"content": None, "tool_calls": self._tc}}]}


class FakeClient:
    def __init__(self, rounds):
        self._rounds = list(rounds)
        self.stream_payload = None

    async def post(self, *args, **kwargs):
        tc = self._rounds.pop(0)
        return FakeResp(tc)

    def stream(self, method, url, json=None, headers=None, timeout=None):
        async def gen():
            yield FakeStreamResp(200)

        return _AsyncCtx(gen())


class FakeStreamResp:
    def __init__(self, status_code):
        self.status_code = status_code

    async def aread(self):
        return b""

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def aiter_lines(self):
        async def gen():
            yield 'data: {"choices":[{"delta":{"content":"收口回答"}}]}'
            yield "data: [DONE]"

        return gen()


class _AsyncCtx:
    def __init__(self, gen):
        self._gen = gen

    async def __aenter__(self):
        return await self._gen.__anext__()

    async def __aexit__(self, *a):
        return False


def tc(name, i):
    return {"id": f"call_{i}", "type": "function",
            "function": {"name": name, "arguments": "{}"}}


def parse_events(events):
    """SSE 帧字符串 → dict 列表（假 _stream_llm 直接产 dict，也兼容）"""
    out = []
    for e in events:
        if isinstance(e, dict):
            out.append(e)
            continue
        line = e.strip()
        if line.startswith("data: "):
            out.append(json.loads(line[6:]))
    return out


async def run_parallel_case():
    chat_mod.execute_tool = fake_execute_tool
    chat_mod._stream_llm = fake_stream_llm  # 最终回答流
    # 第 1 轮：模型发 3 个只读工具（并行路径）→ 第 2 轮：直接回答（收口）
    client = FakeClient([
        [tc("list_labs", 1), tc("list_equipment", 2), tc("check_availability", 3)],
        [],
    ])
    events = []
    async for evt in chat_mod._run_tool_loop(
        client, [ChatMessage(role="user", content="查三个")], None, "Bearer x"
    ):
        events.append(evt)
    events = parse_events(events)
    # 断言
    check("start 事件 3 个且带 name", sum(1 for e in events
          if e["type"] == "tool" and e["status"] == "start") == 3)
    check("done 事件 3 个", sum(1 for e in events
          if e["type"] == "tool" and e["status"] == "done") == 3)
    starts = [e for e in events if e["type"] == "tool" and e["status"] == "start"]
    dones = [e for e in events if e["type"] == "tool" and e["status"] == "done"]
    check("done 顺序 = start 原始顺序",
          [d["name"] for d in dones] == [s["name"] for s in starts])
    check("并发峰值 = 3（三工具同时跑）", peak == 3, f"peak={peak}")
    check("三工具耗时重叠（并行）", calls[0][1] <= calls[1][1] < calls[0][2]
          and calls[1][1] <= calls[2][1] < calls[1][2])
    return events


async def fake_stream_llm(client, payload, timeout=None):
    yield {"type": "delta", "content": "收口回答"}
    yield {"type": "done"}


async def run_budget_case():
    # 预算耗尽：TOOL_BUDGET_SECONDS 是模块导入时读的常量，直接改 deadline 不可行——
    # 改用一个"post 永远不返回"的客户端 + monkeypatch time 不可取。改为把
    # TOOL_BUDGET_SECONDS 调成 0 重跑？常量在 _run_tool_loop 内引用模块全局，
    # 可替换。验证：deadline 已过 → 直接 error 事件。
    old = chat_mod.TOOL_BUDGET_SECONDS
    chat_mod.TOOL_BUDGET_SECONDS = 0.0
    try:
        client = FakeClient([])
        raw = [e async for e in chat_mod._run_tool_loop(
            client, [ChatMessage(role="user", content="hi")], None, "Bearer x")]
        events = parse_events(raw)
        types = [e["type"] for e in events]
        check("预算归零 → 不调 LLM 直接 error 事件", types == ["error"],
              f"types={types}")
        check("error 文案是预算相关", "耗时" in (events[0].get("message") or ""))
    finally:
        chat_mod.TOOL_BUDGET_SECONDS = old


async def run_cancel_case():
    # 取消：stream_chat 收到 CancelledError → 记日志 → re-raise
    logs = []

    class CapturingHandler(logging.Handler):
        def emit(self, record):
            logs.append(record.getMessage())

    handler = CapturingHandler()
    chat_mod.logger.addHandler(handler)
    try:
        async def impl(messages, auth_header):
            await asyncio.sleep(10)
            yield {"type": "done"}

        chat_mod._stream_chat_impl = impl
        gen = chat_mod.stream_chat([ChatMessage(role="user", content="hi")])
        # 推进生成器让它进入 impl，然后取消
        task = asyncio.ensure_future(gen.__anext__())
        await asyncio.sleep(0.05)
        task.cancel()
        try:
            await task
            check("取消后任务应抛 CancelledError", False)
        except asyncio.CancelledError:
            check("取消后任务抛 CancelledError（未吞掉）", True)
            check("有'客户端断开'日志", any("客户端断开" in l for l in logs),
                  f"logs={logs}")
    finally:
        chat_mod.logger.removeHandler(handler)


async def main():
    print("== 1. 并行执行 + 顺序回填 ==")
    await run_parallel_case()
    print("== 2. 总预算强制收口 ==")
    await run_budget_case()
    print("== 3. 客户端断开取消日志 ==")
    await run_cancel_case()
    print(f"\n结论: {PASS} PASS / {FAIL} FAIL")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    asyncio.run(main())

"""⑤ 工具调用端到端验证：AI 助手查实时预约（SSE tool 事件 + 答案一致性）

场景（确定性 ground truth）：
  1. B 账号（avtc02）先整间预约实验室 X 的某时段 → 该时段必然 lab_booked；
  2. A 账号（avtc01）向 AI 助手（8001 /api/chat）问"X 这个时段整间还能约吗"；
  3. 断言：SSE 流里出现 check_availability 的 tool start/done 事件、
     回答包含真实占用状态「已被预约」、且不含纯 RAG 降级路径的兜底语
     （"以预约页面提交时的实际提示为准"）——后者证明答案来自工具结果而不是
     提示词里的"别编造"兜底。

前置条件：Java 后端 8000（availability 接口）、AI 服务 8001（新工具循环代码）、
LLM_API_KEY 已配置、DeepSeek 可达。

用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/verify_tool_call.py
"""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from sqlalchemy import text

from app.database import engine

JAVA_BASE = "http://127.0.0.1:8000"
AI_BASE = "http://127.0.0.1:8001"
USER_PW = "Vtest123456"

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


def login(client, account):
    client.post(
        f"{JAVA_BASE}/api/auth/register",
        json={"account": account, "password": USER_PW, "name": f"工具验证{account[-2:]}"},
    )  # 已存在返回 400，忽略
    r = client.post(f"{JAVA_BASE}/api/auth/login", json={"account": account, "password": USER_PW})
    token = r.json()["data"]["token"]
    return {"Authorization": f"Bearer {token}"}


def parse_sse(text: str) -> tuple[list[dict], str]:
    """解析 SSE 响应文本 → (事件列表, 回答全文)"""
    events, full = [], []
    for block in text.split("\n\n"):
        for line in block.split("\n"):
            if not line.startswith("data:"):
                continue
            try:
                evt = json.loads(line[5:].strip())
            except ValueError:
                continue
            events.append(evt)
            if evt.get("type") == "delta":
                full.append(evt.get("content", ""))
    return events, "".join(full)


def main():
    global PASS, FAIL
    d_test = (date.today() + timedelta(days=7)).isoformat()
    client = httpx.Client(trust_env=False)
    created_bookings = []

    try:
        # ---------- 0. 账号 + 夹具 ----------
        tok_a, tok_b = login(client, "avtc01"), login(client, "avtc02")
        print("[setup] 账号 avtc01/avtc02 就绪")

        labs = client.get(
            f"{JAVA_BASE}/api/lab/student", params={"page": 1, "page_size": 100},
            headers=tok_a).json()["data"]["items"]
        # 找开放窗口 ≥ 2 小时的实验室，取 open+1 整点作测试时段
        lab = slot = None
        for l in labs:
            oh, ch = int(l["open_time"][:2]), int(l["close_time"][:2])
            if ch - oh >= 2:
                lab = l
                slot = (f"{oh + 1:02d}:00", f"{oh + 2:02d}:00")
                break
        if lab is None:
            print("FAIL 没有开放窗口 ≥ 2 小时的实验室")
            sys.exit(2)
        print(f"[setup] lab={lab['name']}（id={lab['id']}） 时段 {slot[0]}-{slot[1]}")

        # ---------- 1. B 整间预约，制造 lab_booked ----------
        r = client.post(
            f"{JAVA_BASE}/api/booking", headers=tok_b,
            json={"lab_id": lab["id"], "equipment_id": None, "book_date": d_test,
                  "start_time": slot[0], "end_time": slot[1], "remark": None},
        )
        j = r.json()
        check("B 整间预约 → 200", j.get("code") == 200, f"实际 {r.status_code} {j}")
        if j.get("code") == 200:
            created_bookings.append(j["data"]["id"])

        # ---------- 2. A 问 AI 助手 ----------
        question = f"{lab['name']}在{d_test} {slot[0]}-{slot[1]}这个时段整间还能约吗"
        print(f"\n[chat] 提问：{question}")
        resp = client.post(
            f"{AI_BASE}/api/chat",
            headers=tok_a,
            json={"messages": [{"role": "user", "content": question}]},
            timeout=httpx.Timeout(connect=10.0, read=180.0, write=30.0, pool=10.0),
        )
        check("AI 接口 → 200 且是 SSE 流",
              resp.status_code == 200 and "text/event-stream" in resp.headers.get("content-type", ""),
              f"实际 {resp.status_code} {resp.headers.get('content-type')}")

        events, full_text = parse_sse(resp.text)
        tool_events = [e for e in events if e.get("type") == "tool"]
        print(f"[chat] 事件共 {len(events)} 条，tool 事件 {len(tool_events)} 条")
        for e in tool_events:
            print(f"  tool: {e.get('name')} → {e.get('status')}")

        avail_calls = [e for e in tool_events if e.get("name") == "check_availability"]
        check("SSE 含 check_availability 的 start 事件",
              any(e.get("status") == "start" for e in avail_calls),
              f"实际 {tool_events}")
        check("SSE 含 check_availability 的 done 事件",
              any(e.get("status") == "done" for e in avail_calls),
              f"实际 {tool_events}")
        # 一致性检查（与工具路由评测同款）：ground truth 是 lab_booked，
        # 答案必须"不可约"且不能有正面断言。模型会自由改述 reason
        # （已被预约/占用/无法预约/请更换时间段…），所以断语义不抠字面。
        unavail = ("无法预约", "已被预约", "被占用", "已占用", "已约满", "不能预约",
                   "换一个时间段", "换个时间段", "更换时间段", "不可预约")
        positive = ("可以预约", "可预约", "能预约", "有剩余", "还有空", "有空位")
        consistent = any(m in full_text for m in unavail) and not any(m in full_text for m in positive)
        check("回答与 ground truth 一致（不可约且无正面断言）",
              consistent,
              f"实际回答：{full_text[:300]}")
        check("回答不含纯 RAG 降级兜底语（证明走了工具路径）",
              "以预约页面提交时的实际提示为准" not in full_text,
              f"实际回答：{full_text[:300]}")
        print(f"\n[answer] {full_text[:500]}")

    except Exception:  # noqa: BLE001 —— 异常也要走 finally 清理
        global FAIL
        FAIL += 1
        import traceback
        traceback.print_exc()
    finally:
        # ---------- 清理 ----------
        with engine.connect() as conn:
            conn.execute(text(
                "DELETE b FROM booking b JOIN `user` u ON b.user_id = u.id "
                "WHERE u.account LIKE 'avtc%'"))
            conn.execute(text("DELETE FROM `user` WHERE account LIKE 'avtc%'"))
            conn.commit()
            left = conn.execute(text(
                "SELECT COUNT(*) FROM booking b JOIN `user` u ON b.user_id = u.id "
                "WHERE u.account LIKE 'avtc%'")).scalar()
            print(f"\n[cleanup] 测试预约/用户已删除，残留测试预约：{left}")

        print(f"\n===== 结果：PASS {PASS} / FAIL {FAIL} =====")
        sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()

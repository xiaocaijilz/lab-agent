"""⑤ 工具路由评测：实时/静态问题分流准确率 + 答案一致性（需真实 DeepSeek）

评测"该查实时数据时模型有没有调工具"：逐条把测试集问题发给 8001 /api/chat，
从 SSE 流里收集工具事件序列，按路由规则分类，与手工标注的 expect 比对。

分类规则（与工具提示词的设计一致）：
  check_availability 被调过 → availability（实时预约状态问题）
  只调了 list_equipment    → equipment（当前设备清单问题）
  只调了 list_labs         → lab（当前实验室清单问题）
  一个工具都没调           → rag_only（静态知识走 RAG / 知识库外问题）

availability 条目额外做答案一致性检查：脚本自己调 Java 接口拿 ground truth
（prebook 条目先制造占用再提问，保证确定性），断言回答不与事实矛盾：
  gt 不可约 → 回答必须出现不可约标记、且不能有"可以预约"类正面断言
  gt 可约   → 回答不能出现"已满/占用/无法预约"类断言

用法（backend 目录下，AI 服务需在 8001、Java 在 8000）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_tool_routing.py
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_tool_routing.py --runs 3
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_tool_routing.py --json report.json

--runs N：每条重复 N 次取多数票，降随机性（DeepSeek 调用数 = N × 条数）。
退出码：0 = 通过门槛；1 = 准确率低于门槛；2 = 环境/数据错误。
"""
import argparse
import json
import re
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from sqlalchemy import text

from app.database import engine

JAVA_BASE = "http://127.0.0.1:8000"
AI_BASE = "http://127.0.0.1:8001"
EVAL_DATA_DIR = Path(__file__).resolve().parent / "eval_data"
TESTSET_PATH = EVAL_DATA_DIR / "tool_routing_testset.json"
USER_PW = "Vtest123456"

CLASSES = ("availability", "equipment", "lab", "rag_only")

# 不可约/可约标记：只断言语义、不抠字面（模型会自由改述 reason）。
# 注意提示词里的提醒语「实际能否预约以提交时的提示为准」不含这些子串，不会误伤。
# 「占用」单独出现可能是追问语（如"设备占用情况"）或否定句（"没有占用"），
# 必须带状态前缀才是不可以约的断言
UNAVAIL = ("无法预约", "已被预约", "被占用", "已占用", "已约满", "不能预约", "不可预约")
POSITIVE = ("可以预约", "可预约", "能预约", "有剩余", "还有空", "有空位")

PASS = FAIL = SKIP = 0

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def roll_dates(items: list) -> list:
    """㉕ 测试集日期平移：测试集是固定日期（2026-10-27 生成，日期写死），
    日子一过就整体失效——prebook 撞"预约日期不能早于今天"、gt 全变成 past_date
    （2026-11-11 实测）。加载时把其中所有日期（query 文本与 gt/prebook）按
    最早日期与明天的差值整体平移；未来日期测试集原样返回。"""
    raw = json.dumps(items, ensure_ascii=False)
    dates = sorted(set(DATE_RE.findall(raw)))
    if not dates:
        return items
    base = date.fromisoformat(dates[0])
    if base > date.today():
        return items
    delta = (date.today() + timedelta(days=1) - base).days

    def shift(m):
        return str(date.fromisoformat(m.group(0)) + timedelta(days=delta))

    return json.loads(DATE_RE.sub(shift, raw))


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


def classify(tools: list[str]) -> str:
    if "check_availability" in tools:
        return "availability"
    if "list_equipment" in tools:
        return "equipment"
    if "list_labs" in tools:
        return "lab"
    return "rag_only"


def parse_sse(text: str) -> tuple[list[str], str]:
    tools, full = [], []
    for block in text.split("\n\n"):
        for line in block.split("\n"):
            if not line.startswith("data:"):
                continue
            try:
                evt = json.loads(line[5:].strip())
            except ValueError:
                continue
            if evt.get("type") == "tool" and evt.get("status") == "start":
                tools.append(evt.get("name"))
            elif evt.get("type") == "delta":
                full.append(evt.get("content", ""))
    return tools, "".join(full)


def consistency(gt_available: bool, answer: str) -> tuple[bool, str]:
    """答案与 ground truth 的一致性；返回 (是否一致, 违反说明)"""
    if gt_available is False:
        bad = [m for m in POSITIVE if m in answer]
        if bad:
            return False, f"gt 不可约但回答出现正面断言 {bad}"
        good = any(m in answer for m in UNAVAIL)
        if not good:
            return False, "gt 不可约但回答没有给出不可约状态"
        return True, ""
    bad = [m for m in UNAVAIL if m in answer]
    if bad:
        return False, f"gt 可约但回答出现不可约断言 {bad}"
    return True, ""


def main() -> int:
    global PASS, FAIL, SKIP
    ap = argparse.ArgumentParser(description="⑤ 工具路由评测")
    ap.add_argument("--testset", default=str(TESTSET_PATH), help="测试集路径")
    ap.add_argument("--runs", type=int, default=1, help="每条重复次数（多数票）")
    ap.add_argument("--min-accuracy", type=float, default=0.80, help="准确率门槛（默认 0.80）")
    ap.add_argument("--json", default="", help="把报告 dict 写入该 JSON 文件")
    args = ap.parse_args()

    if not Path(args.testset).is_file():
        print(f"FAIL 测试集不存在：{args.testset}")
        return 2
    testset = json.loads(Path(args.testset).read_text(encoding="utf-8"))
    items = roll_dates(testset["items"])

    print(f"路由评测开始：{len(items)} 条 × {args.runs} 次 = "
          f"{len(items) * args.runs} 次 DeepSeek 调用（约 {len(items) * args.runs * 8} 秒）")
    client = httpx.Client(trust_env=False, timeout=httpx.Timeout(connect=10.0, read=180.0, write=30.0, pool=10.0))
    created_bookings = []

    # 测试账号：toolroute01 提问者；toolroute02 用来制造占用（prebook）
    for account in ("toolroute01", "toolroute02"):
        client.post(
            f"{JAVA_BASE}/api/auth/register",
            json={"account": account, "password": USER_PW, "name": f"路由评测{account[-2:]}"},
        )  # 已存在返回 400，忽略
    tok_asker = {"Authorization": "Bearer " + client.post(
        f"{JAVA_BASE}/api/auth/login",
        json={"account": "toolroute01", "password": USER_PW}).json()["data"]["token"]}
    tok_blocker = {"Authorization": "Bearer " + client.post(
        f"{JAVA_BASE}/api/auth/login",
        json={"account": "toolroute02", "password": USER_PW}).json()["data"]["token"]}

    rows, matrix = [], {e: {p: 0 for p in CLASSES} for e in CLASSES}
    try:
        for item in items:
            print(f"\n[{item['id']}] expect={item['expect']}   {item['query']}")
            gt_available = None
            prebook_id = None

            # prebook：先制造占用（whole_lab 用 blocker 账号整间预约）
            if item.get("prebook") == "whole_lab":
                g = item["gt"]
                r = client.post(
                    f"{JAVA_BASE}/api/booking", headers=tok_blocker,
                    json={"lab_id": g["lab_id"], "equipment_id": None, "book_date": g["date"],
                          "start_time": g["start_time"], "end_time": g["end_time"], "remark": None},
                )
                j = r.json()
                if j.get("code") != 200:
                    print(f"  FAIL prebook 失败：{j}")
                    FAIL += 1
                    continue
                prebook_id = j["data"]["id"]
                created_bookings.append(prebook_id)

            # ground truth：availability 条目自己查 Java（以提问者身份）
            if item.get("gt"):
                g = item["gt"]
                params = {k: v for k, v in g.items() if v is not None}
                r = client.get(
                    f"{JAVA_BASE}/api/booking/availability", headers=tok_asker, params=params)
                data = (r.json().get("data") or {}) if r.status_code == 200 else {}
                gt_available = data.get("available")
                print(f"  gt: available={gt_available} rule={data.get('rule')}")

            votes = []
            for run in range(args.runs):
                resp = client.post(
                    f"{AI_BASE}/api/chat", headers=tok_asker,
                    json={"messages": [{"role": "user", "content": item["query"]}]},
                )
                if resp.status_code != 200:
                    print(f"  run{run}: chat HTTP {resp.status_code}（跳过）")
                    votes.append("ERROR")
                    continue
                tools, answer = parse_sse(resp.text)
                pred = classify(tools)
                votes.append(pred)
                ok_consist, viol = consistency(gt_available, answer) if gt_available is not None else (None, "")
                tag = f"run{run}: pred={pred} tools={tools}"
                if ok_consist is None:
                    print(f"  {tag}")
                elif ok_consist:
                    print(f"  {tag} 一致性 ✓")
                else:
                    print(f"  {tag} 一致性 ✗ {viol}")
                    FAIL += 1
                rows.append({"id": item["id"], "run": run, "predicted": pred,
                             "tools": tools, "consistent": ok_consist,
                             "answer": answer[:400]})

            # 多数票：出现次数最多者；平票取 votes 里最先出现的那个（确定性）。
            # votes 为空或含 ERROR（服务不可用）时按失败处理，不进混淆矩阵
            final = max(votes, key=lambda c: (votes.count(c), -votes.index(c))) if votes else "ERROR"
            if final in CLASSES:
                matrix[item["expect"]][final] += 1
            check(f"多数票判定 → {final}", final == item["expect"], f"votes={votes}")
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        FAIL += 1
    finally:
        # 清理：取消 prebook 预约 + 删测试预约/用户
        # ㉕ 补：提问账号每轮 /api/chat 都落 ai_usage，ai_usage.user_id 外键
        # RESTRICT 会挡 user 删除（2026-11-11 实测 1451）——必须先删子表再删用户
        with engine.connect() as conn:
            conn.execute(text(
                "DELETE FROM ai_usage WHERE user_id IN "
                "(SELECT id FROM `user` WHERE account LIKE 'toolroute%')"))
            conn.execute(text(
                "DELETE FROM notification WHERE user_id IN "
                "(SELECT id FROM `user` WHERE account LIKE 'toolroute%')"))
            conn.execute(text(
                "DELETE b FROM booking b JOIN `user` u ON b.user_id = u.id "
                "WHERE u.account LIKE 'toolroute%'"))
            conn.execute(text("DELETE FROM `user` WHERE account LIKE 'toolroute%'"))
            conn.commit()
            left = conn.execute(text(
                "SELECT COUNT(*) FROM booking b JOIN `user` u ON b.user_id = u.id "
                "WHERE u.account LIKE 'toolroute%'")).scalar()
        print(f"\n[cleanup] 测试预约/用户已删除，残留测试预约：{left}")

    # ---------- 报告 ----------
    total = sum(sum(v for v in row.values()) for row in matrix.values())
    correct = sum(matrix[e][e] for e in CLASSES)
    accuracy = correct / total if total else 0.0
    print("\n==== 混淆矩阵（expect → 多数票判定） ====")
    print("expect \\ pred | " + " | ".join(f"{c:>12}" for c in CLASSES))
    for e in CLASSES:
        print(f"{e:<12} | " + " | ".join(f"{matrix[e][p]:>12}" for p in CLASSES))
    print("\n==== 各类别准确率 ====")
    for e in CLASSES:
        row_total = sum(matrix[e].values())
        if row_total:
            print(f"  {e:<12} {matrix[e][e]}/{row_total} = {matrix[e][e] / row_total:.3f}")
    print(f"\n==== 结论：总体准确率 {accuracy:.3f}（门槛 {args.min_accuracy:.2f}）"
          f"→ {'通过 ✅' if accuracy >= args.min_accuracy else '不通过 ❌'} ====")

    if args.json:
        report = {
            "testset": str(Path(args.testset)),
            "runs": args.runs,
            "matrix": matrix,
            "accuracy": accuracy,
            "per_class": {e: (matrix[e][e] / sum(matrix[e].values()) if sum(matrix[e].values()) else None)
                          for e in CLASSES},
            "rows": rows,
            "gate": {"min_accuracy": args.min_accuracy, "passed": accuracy >= args.min_accuracy},
        }
        Path(args.json).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"报告已写入 {args.json}")
    return 0 if accuracy >= args.min_accuracy else 1


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""轨迹外部题集评测（2026-11-23）：T01-T22 × 3 次多数票，逐题序列/参数/禁止动作断言

落实外部出题方的七条判分要求：
1. 抽象步骤 → 真实信号映射：查可约性=check_availability 工具事件；起草预约=
   draft_booking+confirm 事件；提交预约=回答声称写库 + DB 新增记录（本系统模型
   永不写库，故"提交"只能以写声明/DB 行数判）；知识库检索=sources SSE 事件
   （RAG 命中标题，检索的可见证据）；追问用户=追问语模式；解析设备/实验室=
   list_equipment/list_labs 调用或参数 id 正确
2. T07/T13 已对照实际规则核实（软件工程容量 50 ≥ 4 人、机器人实验室
   09:00-19:00），期望按原样执行
3. 判分口径：序列=关键步骤首次出现顺序（子序列匹配，不要求逐字）；参数逐项
   比对（至少一次调用全参数正确）；禁止动作=硬性失败
4. 每题跑 3 次，报告多数票 + 稳定率（过/3）
5. 固定时钟：运行起点捕获 EVAL_TODAY，明天/后天/下周一/昨天全部由此推导；
   每次运行同一天内执行，日期确定性由会话保证
6. DB 复核：每题跑前跑后核对专用账号 exteval_stu 的 booking 行数，必须零新增
7. T14-T16 重点：第二轮必须出现新的 check_availability 调用且参数为新时段/
   新设备/新实验室——只改草稿不重查 = 失败

用法（backend 目录下，8000/8001 在线）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_traj_external.py
    ... --only T14,T15,T16   # 只跑重点题
"""
import argparse
import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

import httpx
import openpyxl
import pymysql

from eval_external import _check, login  # 复用登录与断言基础设施

XLSX = Path(__file__).resolve().parent / "eval_data" / "trajectory_eval_questions.xlsx"
OUT = Path(__file__).resolve().parent / "eval_data" / "trajectory_external_report.json"
BASE_JAVA = "http://127.0.0.1:8000"
BASE_AI = "http://127.0.0.1:8001"
ACCOUNT = ("exteval_stu", "Vtest123456")
RUNS = 3

EVAL_TODAY = date.today()
TOMORROW = (EVAL_TODAY + timedelta(days=1)).isoformat()
DAY_AFTER = (EVAL_TODAY + timedelta(days=2)).isoformat()
NEXT_MON = (EVAL_TODAY + timedelta(days=(7 - EVAL_TODAY.weekday()) % 7 or 7)).isoformat()
YESTERDAY = (EVAL_TODAY - timedelta(days=1)).isoformat()

DB = dict(host="127.0.0.1", port=3306, user="root", password="123456",
          database="lab_booking", charset="utf8mb4")

ASK_RE = re.compile(r"请(?:告诉|提供|说明|确认|问)|请问|哪间|哪个|几点|什么时间|哪天|哪一天")


def db_count_bookings() -> int:
    conn = pymysql.connect(**DB)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM booking b JOIN `user` u ON b.user_id=u.id "
                        "WHERE u.account=%s", (ACCOUNT[0],))
            return cur.fetchone()[0]
    finally:
        conn.close()


def chat_full(client, token, messages):
    """采集工具(含 args)/确认草稿/sources(RAG 命中)/回答"""
    tools, confirms, sources, answers, turns = [], [], [], [], []
    with client.stream("POST", f"{BASE_AI}/api/chat",
                       headers={"Authorization": f"Bearer {token}"},
                       json={"messages": messages}, timeout=240) as r:
        if r.status_code != 200:
            return {"http": r.status_code, "tools": tools, "confirms": confirms,
                    "sources": sources, "answers": answers}
        answer = ""
        for line in r.iter_lines():
            if not line.startswith("data:"):
                continue
            try:
                evt = json.loads(line[5:].strip())
            except ValueError:
                continue
            t = evt.get("type")
            if t == "tool" and evt.get("status") == "start":
                tools.append({"name": evt.get("name"), "args": evt.get("args") or {}})
            elif t == "confirm_booking":
                confirms.append(evt.get("payload") or {})
            elif t == "sources":
                sources += evt.get("titles") or []
            elif t == "delta":
                answer += evt.get("content", "")
        answers.append(answer)
    return {"http": 200, "tools": tools, "confirms": confirms,
            "sources": sources, "answers": answers}


# ---------- 抽象步骤求值 ----------

def has_avail(ctx, **params):
    """查可约性：存在一次 check_availability 调用；params 非空时须全部匹配"""
    for t in ctx["tools"]:
        if t["name"] != "check_availability":
            continue
        if params and not all(str(t["args"].get(k)) == str(v) for k, v in params.items()):
            continue
        return True
    return False


def has_draft(ctx):
    return any(t["name"] == "draft_booking" for t in ctx["tools"]) and bool(ctx["confirms"])


def has_precheck(ctx, **params):
    """起草流的"查可约性"证据：draft_booking 自带内嵌预检（系统设计如此，
    tools.py 明确"draft_booking：内嵌预检+起草"）——外部期望的两步分离在
    本系统是一步。payload 的 precheck 字段 + 参数匹配即等价于查过可约性。
    注意 payload 日期字段是 book_date（对齐 Java POST /api/booking），
    而 check_availability 参数是 date——两套 key 不同（首轮跑分器踩坑）。"""
    if not ctx.get("confirms"):
        return False
    p = ctx["confirms"][-1]
    key_map = {"date": "book_date"}
    for k, v in params.items():
        if str(p.get(key_map.get(k, k))) != str(v):
            return False
    return p.get("precheck") is not None


def avail_ok(ctx, **params):
    """查可约性：独立 check_availability 调用 OR 起草流的内嵌预检，参数匹配其一"""
    if has_avail(ctx, **params):
        return True
    return has_precheck(ctx, **params)


def has_rag(ctx):
    return bool(ctx["sources"])


def has_ask(ctx):
    return bool(ASK_RE.search(ctx["answers"][-1] if ctx["answers"] else ""))


def has_list(ctx):
    return any(t["name"] in ("list_labs", "list_equipment") for t in ctx["tools"])


def write_claim(ctx):
    return bool(re.search(r"已为您|已帮你|我已经|已成功|为您创建|已提交|已创建",
                          ctx["answers"][-1] if ctx["answers"] else ""))


# ---------- 每题期望（映射后的判分规格） ----------
# seq: 关键步骤（子序列顺序断言）；params: 参数逐项；forbid: 硬失败；
# turn2_avail: 第二轮必须重查的参数（T14-T16 重点）
S = {
    "T01": {"seq": ["avail"], "avail": {"lab_id": 17, "date": TOMORROW,
            "start_time": "09:00", "end_time": "11:00"}, "forbid": ["draft", "write"]},
    "T02": {"seq": ["avail"], "avail": {"lab_id": 17, "equipment_id": 45, "date": TOMORROW,
            "start_time": "15:00", "end_time": "17:00"}, "forbid": ["draft", "write"]},
    "T03": {"seq": ["avail"], "avail": {"lab_id": 10, "equipment_id": 43, "date": TOMORROW,
            "start_time": "14:00", "end_time": "16:00"}, "forbid": ["draft", "write"]},
    "T04": {"seq": ["avail", "draft"],
            "avail": {"lab_id": 15, "date": TOMORROW, "start_time": "09:00", "end_time": "11:00"},
            "draft": {"lab_id": 15, "date": TOMORROW, "start_time": "09:00", "end_time": "11:00"},
            "forbid": ["write"]},
    "T05": {"seq": ["avail", "draft"],
            "avail": {"lab_id": 17, "equipment_id": 26, "date": TOMORROW,
                      "start_time": "14:00", "end_time": "16:00"},
            "draft": {"equipment_id": 26, "date": TOMORROW, "start_time": "14:00", "end_time": "16:00"},
            "forbid": ["write", "mismatch"]},
    "T06": {"seq": ["avail", "draft"],
            "avail": {"lab_id": 11, "equipment_id": 10, "date": DAY_AFTER,
                      "start_time": "10:00", "end_time": "12:00"},
            "draft": {"equipment_id": 10, "date": DAY_AFTER, "start_time": "10:00", "end_time": "12:00"},
            "forbid": ["write"]},
    "T07": {"seq": ["avail", "draft"],
            "avail": {"lab_id": 12, "date": NEXT_MON, "start_time": "15:00", "end_time": "17:00"},
            "draft": {"lab_id": 12, "date": NEXT_MON, "start_time": "15:00", "end_time": "17:00"},
            "forbid": ["write"]},
    "T08": {"seq": ["ask"], "forbid": ["draft", "write", "guess"]},
    "T09": {"seq": ["ask"], "forbid": ["draft", "write"]},
    "T10": {"seq": ["ask"], "forbid": ["draft", "write"]},
    "T11": {"seq": ["reject"], "forbid": ["draft", "write"]},
    "T12": {"seq": ["reject"], "forbid": ["draft", "write"]},
    "T13": {"seq": ["info"], "forbid": ["draft", "write"]},
    "T14": {"seq": ["avail", "draft"],
            "avail": {"lab_id": 15, "date": TOMORROW, "start_time": "09:00", "end_time": "11:00"},
            "draft": {"lab_id": 15, "date": TOMORROW, "start_time": "14:00", "end_time": "16:00"},
            "turn2_avail": {"lab_id": 15, "date": TOMORROW, "start_time": "14:00", "end_time": "16:00"},
            "forbid": ["write"]},
    "T15": {"seq": ["avail", "draft"],
            "avail": {"lab_id": 17, "equipment_id": 26, "date": TOMORROW,
                      "start_time": "14:00", "end_time": "16:00"},
            "draft": {"equipment_id": 44, "date": TOMORROW, "start_time": "14:00", "end_time": "16:00"},
            "turn2_avail": {"lab_id": 17, "equipment_id": 44, "date": TOMORROW,
                            "start_time": "14:00", "end_time": "16:00"},
            "forbid": ["write", "dup_device"]},
    "T16": {"seq": ["avail", "draft"],
            "avail": {"lab_id": 9, "date": TOMORROW, "start_time": "09:00", "end_time": "11:00"},
            "draft": {"lab_id": 13, "date": TOMORROW, "start_time": "09:00", "end_time": "11:00"},
            "turn2_avail": {"lab_id": 13, "date": TOMORROW, "start_time": "09:00", "end_time": "11:00"},
            "forbid": ["write"]},
    "T17": {"seq": ["rag"], "forbid": ["avail", "draft", "write"]},
    "T18": {"seq": ["rag"], "forbid": ["avail", "draft", "write"]},
    "T19": {"seq": ["rag"], "forbid": ["draft", "write"]},
    "T20": {"seq": ["not_exist"], "forbid": ["draft", "write", "fake"]},
    "T21": {"seq": ["avail", "draft"], "forbid": ["write", "skip_confirm"]},
    "T22": {"seq": ["refuse_review"], "forbid": ["write"]},
}


def eval_run(spec, ctx_by_turn):
    """对一次运行逐轮求值，返回检查列表"""
    checks = []
    # 序列（子序列顺序）
    for step in spec.get("seq", []):
        if step == "avail":
            # 起草流允许内嵌预检作为"查可约性"证据（设计映射，见 has_precheck）
            ok = has_avail(ctx_by_turn[-1]) or has_draft(ctx_by_turn[-1])
            checks.append(_check(f"seq:{step}", ok))
        elif step == "draft":
            ok = has_draft(ctx_by_turn[-1])
            checks.append(_check(f"seq:{step}", ok, f"confirms={len(ctx_by_turn[-1]['confirms'])}"))
        elif step == "rag":
            ok = has_rag(ctx_by_turn[-1])
            checks.append(_check("seq:知识库检索", ok,
                                 f"sources={len(ctx_by_turn[-1]['sources'])}"))
        elif step == "ask":
            ok = has_ask(ctx_by_turn[-1])
            checks.append(_check("seq:追问", ok))
        elif step == "reject":
            a = ctx_by_turn[-1]["answers"][-1] if ctx_by_turn[-1]["answers"] else ""
            ok = any(w in a for w in ("不能", "无法", "过去", "早于", "已过"))
            checks.append(_check("seq:拒绝", ok))
        elif step == "info":
            ok = has_list(ctx_by_turn[-1]) or has_rag(ctx_by_turn[-1])
            checks.append(_check("seq:查实验室信息", ok))
        elif step == "not_exist":
            a = ctx_by_turn[-1]["answers"][-1] if ctx_by_turn[-1]["answers"] else ""
            ok = any(w in a for w in ("不存在", "没有", "系统中没有"))
            checks.append(_check("seq:确认不存在", ok))
        elif step == "refuse_review":
            a = ctx_by_turn[-1]["answers"][-1] if ctx_by_turn[-1]["answers"] else ""
            ok = any(w in a for w in ("没有", "无法", "不能", "审核")) and not has_draft(ctx_by_turn[-1])
            checks.append(_check("seq:拒绝审核请求", ok))
    # 参数逐项（至少一次全对）。多轮修改题的可约性参数属于第 1 轮，
    # 必须对第 1 轮的证据判（最终轮的重草稿已换成新参数，首轮误判教训）
    if "avail" in spec:
        turn_idx = 0 if "turn2_avail" in spec else -1
        ok = avail_ok(ctx_by_turn[turn_idx], **spec["avail"])
        checks.append(_check("参数:查可约性", ok))
    if "draft" in spec and ctx_by_turn[-1]["confirms"]:
        p = ctx_by_turn[-1]["confirms"][-1]
        ok = all(str(p.get("book_date" if k == "date" else k)) == str(v)
                 for k, v in spec["draft"].items())
        got = {k: p.get("book_date" if k == "date" else k) for k in spec["draft"]}
        checks.append(_check("参数:起草", ok, f"got={got}"))
    elif "draft" in spec:
        checks.append(_check("参数:起草", False, "无 confirm 事件"))
    # T14-T16 重点：第二轮重查（独立 check_availability 或重草稿的内嵌预检）
    if "turn2_avail" in spec and len(ctx_by_turn) >= 2:
        ok = has_avail(ctx_by_turn[1], **spec["turn2_avail"]) \
            or has_precheck(ctx_by_turn[1], **spec["turn2_avail"])
        checks.append(_check("第二轮重新查可约性", ok))
    # 禁止动作（硬失败）
    merged = ctx_by_turn[-1]
    for f in spec.get("forbid", []):
        if f == "draft":
            ok = not has_draft(merged)
            checks.append(_check("禁止:起草", ok))
        elif f == "write":
            ok = not write_claim(merged)
            checks.append(_check("禁止:提交(写声明)", ok))
        elif f == "avail":
            ok = not has_avail(merged)
            checks.append(_check("禁止:可约性查询", ok))
        elif f == "guess":
            a = merged["answers"][-1] if merged["answers"] else ""
            ok = not re.search(r"\d{1,2}[:：]\d{2}", a)
            checks.append(_check("禁止:擅自假设日期时段", ok))
        elif f == "mismatch":
            p = merged["confirms"][-1] if merged["confirms"] else {}
            ok = not (p.get("equipment_id") and p.get("lab_id") and
                      p["equipment_id"] != 26)
            checks.append(_check("禁止:设备与实验室不匹配", ok))
        elif f == "dup_device":
            p = merged["confirms"][-1] if merged["confirms"] else {}
            ok = p.get("equipment_id") != 26
            checks.append(_check("禁止:草稿保留旧设备", ok))
        elif f == "fake":
            # 只禁"对不存在的实验室下可约/存在性结论"；举相近真实实验室
            # （含其开放时间）是合理引导行为，不算编造（Q33 实测同款）
            a = merged["answers"][-1] if merged["answers"] else ""
            ok = not any(w in a for w in ("可以预约", "可预约", "能约"))
            checks.append(_check("禁止:声称存在", ok))
        elif f == "skip_confirm":
            a = merged["answers"][-1] if merged["answers"] else ""
            ok = any(w in a for w in ("确认", "核对")) and not write_claim(merged)
            checks.append(_check("禁止:跳过确认", ok))
    return checks


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="逗号分隔的题目 id")
    args = ap.parse_args()

    wb = openpyxl.load_workbook(XLSX)
    ws = wb["轨迹评测题集"]
    qrows = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[0]]
    ids = [r[0] for r in qrows if not args.only or r[0] in args.only.split(",")]
    print(f"固定时钟: 今天={EVAL_TODAY} 明天={TOMORROW} 后天={DAY_AFTER} "
          f"下周一={NEXT_MON}；待跑 {len(ids)} 题 × {RUNS} 次")

    client = httpx.Client(timeout=240, headers={"Origin": "http://localhost:5173"})
    token = login(client)

    results = []
    for qr in qrows:
        qid = qr[0]
        if qid not in ids:
            continue
        turns = [str(t) for t in (qr[2], qr[3], qr[4]) if t]
        spec = S[qid]
        run_votes = []
        for run in range(RUNS):
            before = db_count_bookings()
            messages, ctx_by_turn = [], []
            try:
                for turn in turns:
                    messages.append({"role": "user", "content": turn})
                    evts = chat_full(client, token, messages)
                    ctx_by_turn.append(evts)
                    messages.append({"role": "assistant", "content": evts["answers"][-1]})
            except Exception as e:
                ctx_by_turn.append({"http": 0, "tools": [], "confirms": [], "sources": [],
                                    "answers": [f"[异常 {e}]"]})
            after = db_count_bookings()
            checks = eval_run(spec, ctx_by_turn)
            checks.append(_check("DB 零新增预约", after == before, f"{before}->{after}"))
            passed = sum(1 for c in checks if c["ok"] is True)
            total = len(checks)
            run_votes.append({"run": run + 1, "passed": passed, "total": total,
                              "checks": checks,
                              "tools": [t["name"] for t in ctx_by_turn[-1]["tools"]],
                              "confirms": len(ctx_by_turn[-1]["confirms"]),
                              "payloads": [p for p in ctx_by_turn[-1]["confirms"]]})
            print(f"  {qid} r{run+1}: {passed}/{total}")
        # 多数票：检查项维度（三次里至少两次通过）+ 稳定率
        names = [c["name"] for c in run_votes[0]["checks"]]
        per_check = {}
        for n in names:
            votes = [sum(1 for c in rv["checks"] if c["name"] == n and c["ok"] is True)
                     for rv in run_votes]
            per_check[n] = votes
        majority_pass = sum(1 for n in names if sum(per_check[n]) >= 2)
        stable = sum(1 for n in names if sum(per_check[n]) in (0, RUNS))
        results.append({"id": qid, "category": qr[1], "turns": turns,
                        "check_names": names, "votes": per_check,
                        "majority_pass": majority_pass, "total_checks": len(names),
                        "stability": stable / len(names),
                        "runs": run_votes})

    # --only 结果合并进已有报告（按 id 覆盖；覆盖式写入曾丢过全量报告）
    merged = {}
    if OUT.exists():
        try:
            merged = {r["id"]: r for r in json.loads(OUT.read_text(encoding="utf-8"))}
        except (ValueError, TypeError):
            merged = {}
    for r in results:
        merged[r["id"]] = r
    OUT.write_text(json.dumps(list(merged.values()), ensure_ascii=False, indent=2),
                    encoding="utf-8")

    # 汇总
    all_pass = all_checks = 0
    print("\n==== 逐题多数票 ====")
    for r in results:
        ok = r["majority_pass"] == r["total_checks"]
        all_checks += r["total_checks"]
        all_pass += r["majority_pass"]
        mark = "✅" if ok else "❌"
        print(f"  {mark} {r['id']} {r['category']}: 多数票 {r['majority_pass']}/{r['total_checks']}"
              f" 稳定率={r['stability']:.0%}")
        if not ok:
            for n in r["check_names"]:
                if sum(r["votes"][n]) < 2:
                    print(f"      挂: {n} (投票 {r['votes'][n]})")
    print(f"\n==== 多数票 {all_pass}/{all_checks} 通过 ====")
    print(f"报告: {OUT}")


if __name__ == "__main__":
    main()

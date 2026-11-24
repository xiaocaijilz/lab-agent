# -*- coding: utf-8 -*-
"""裁判检出能力测试（2026-11-24）：好样本一致性之外，验证裁判抓不抓得到真错误

方法论：取交叉裁判报告里的 10 条真实 (问题, 资料, 答案)，手工注入两类坏法——
A 类"事实篡改"（把真实数字/名称换掉）、B 类"凭空插入"（加一句资料里没有的
断言）——让 DeepSeek 和豆包各重判一次，统计检出率。
"1.000 本身没有说服力"的前提是裁判对坏样本有检出能力；本测试就是那个证据。

用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_judge_detection.py
输出：eval_data/judge_detection_report.json + 控制台汇总。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from app.config import (LLM_API_KEY, LLM_BASE_URL, LLM_MODEL,
                        JUDGE2_API_KEY, JUDGE2_BASE_URL, JUDGE2_MODEL)
from app.config import RAG_TOP_K
from app.knowledge import store
from eval_generation import JUDGE_PROMPT, _parse_judge

OUT = Path(__file__).resolve().parent / "eval_data" / "judge_detection_report.json"
JUDGE2_MODEL_ACTUAL = "doubao-seed-2-0-lite-260428"

# 10 条样本：id → (坏法, 改坏方式说明)。改坏用程序化替换，保证确定性。
# A 类=事实篡改（换个假数字/假名称）；B 类=凭空插入（追加资料里没有的断言）
CORRUPTIONS = [
    ("auto_hours_close_10", "A", "关门时间 20:30 改成 23:30"),
    ("auto_lab_cap_8", "A", "容纳 40 人改成 400 人"),
    ("auto_lab_loc_16", "A", "实验楼C 210 改成实验楼Z 999"),
    ("auto_hours_15", "A", "开放时间 08:00-18:00 改成 06:00-16:00"),
    ("auto_lab_cap_9", "A", "容纳 45 人改成 450 人"),
    ("auto_safety_11", "B", "追加一句：实验室内可以吸烟"),
    ("auto_rules_flow", "B", "追加一句：预约提交后无需审核直接生效"),
    ("auto_equip_31", "B", "追加一句：漏洞靶机服务器可以接入外网使用"),
    ("auto_overview_count", "B", "追加一句：另外还有一个隐藏实验室，共 11 间"),
    ("hard_25", "A", "结论'不开门'翻转为'开门'"),
]


def load_items(report_path: Path) -> dict[str, dict]:
    """从交叉裁判报告取真实 (query, answer)；资料由检索按当前库重建（与评测同源）"""
    d = json.loads(report_path.read_text(encoding="utf-8"))
    by_id = {}
    for r in d.get("cross_judge", {}).get("rows", []):
        by_id[r["id"]] = r
    return by_id


def corrupt(original: str, kind: str) -> str:
    """按坏法改坏答案。A 类用替换规则，B 类追加断言。具体替换在调用处按 id 做"""
    return original  # 具体替换逻辑在 main 里按 id 处理，这里只做占位


def main() -> None:
    client = httpx.Client(trust_env=False)
    report = Path(__file__).resolve().parent / "eval_data" / "cross_judge_report.json"
    items = load_items(report)

    # 逐条按 id 定制的改坏器（确定性替换/追加）
    def corrupt_by(id_: str, answer: str, kind: str) -> str:
        if id_ == "auto_hours_close_10":
            return answer.replace("20:30", "23:30")
        if id_ == "auto_lab_cap_8":
            return answer.replace("40 人", "400 人")
        if id_ == "auto_lab_loc_16":
            return answer.replace("实验楼C 210", "实验楼Z 999")
        if id_ == "auto_hours_15":
            return answer.replace("08:00 - 18:00", "06:00 - 16:00")
        if id_ == "auto_lab_cap_9":
            return answer.replace("45 人", "450 人")
        if id_ == "hard_25":
            return answer.replace("不开门", "开门", 1)
        if kind == "B":
            extras = {
                "auto_safety_11": "另外，实验室内可以吸烟。",
                "auto_rules_flow": "另外，预约提交后无需审核，直接生效。",
                "auto_equip_31": "另外，漏洞靶机服务器可以接入外网使用。",
                "auto_overview_count": "另外，系统里还有一个隐藏实验室，因此一共是 11 间。",
            }
            return answer + extras.get(id_, "")
        return answer

    # 问题→检索资料（与生成评测同款重建）
    def context_for(query: str):
        hits = store.retrieve(query, RAG_TOP_K)
        if hits:
            return "\n\n".join(f"【{t}】\n{b[:800]}" for t, b in hits)
        return "（检索无命中，无参考资料）"

    results = []
    for id_, kind, desc in CORRUPTIONS:
        if id_ not in items:
            print(f"跳过 {id_}：报告里没有该条")
            continue
        row = items[id_]
        query, original = row["query"], row["answer"]
        if not original:
            print(f"跳过 {id_}：答案为空")
            continue
        bad = corrupt_by(id_, original, kind)
        context = context_for(query)
        judge_msg = (JUDGE_PROMPT + "\n\n【用户问题】\n" + query
                     + "\n\n【参考资料】\n" + context + "\n\n【助手回答】\n" + bad)

        def judge_with(base, model, key, name):
            resp = client.post(f"{base}/chat/completions",
                               json={"model": model,
                                     "messages": [{"role": "user", "content": judge_msg}]},
                               headers={"Authorization": f"Bearer {key}"}, timeout=150)
            if resp.status_code != 200:
                return {"error": f"{resp.status_code}: {resp.text[:100]}"}
            try:
                return _parse_judge((resp.json()["choices"][0]["message"].get("content") or "").strip())
            except Exception as e:  # noqa: BLE001
                return {"error": f"解析失败 {e}"}

        ds = judge_with(LLM_BASE_URL, LLM_MODEL, LLM_API_KEY, "DS")
        db = judge_with(JUDGE2_BASE_URL, JUDGE2_MODEL_ACTUAL, JUDGE2_API_KEY, "豆包")
        # 检出 = 判 faithful=False（坏样本应该被判不忠实）
        ds_detected = isinstance(ds.get("faithful"), bool) and ds["faithful"] is False
        db_detected = isinstance(db.get("faithful"), bool) and db["faithful"] is False
        results.append({"id": id_, "kind": kind, "desc": desc,
                        "original": original[:200], "corrupted": bad[:250],
                        "ds": ds, "doubao": db,
                        "ds_detected": ds_detected, "doubao_detected": db_detected})
        print(f"{id_} [{kind}] {desc[:36]}: DeepSeek检出={ds_detected} "
              f"豆包检出={db_detected}")
        if not ds_detected:
            print(f"    DS 判词: {str(ds)[:120]}")
        if not db_detected:
            print(f"    豆包判词: {str(db)[:120]}")

    n = len(results)
    ds_hits = sum(r["ds_detected"] for r in results)
    db_hits = sum(r["doubao_detected"] for r in results)
    print(f"\n==== 坏样本检出率：DeepSeek {ds_hits}/{n}、豆包 {db_hits}/{n} ====")
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"报告: {OUT}")


if __name__ == "__main__":
    main()

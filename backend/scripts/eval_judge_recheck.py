# -*- coding: utf-8 -*-
"""判分提示词改严后的复审（2026-11-24 评审整改）：
Part A 好样本误杀检查——原 50 条双裁判样本用新判分提示词重判，统计"原本判
忠实、新判不忠实"的条数（潜在假阳性）与明细；
Part B 聚合类问法变体——8 种换说法 × 3 次生成 + 新提示词双裁判单票，
验证 hard_23 修复不是"盯着的那条题"过拟合。
（Part C 坏样本重判 = 直接重跑 eval_judge_detection.py，新提示词自动生效。）

用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_judge_recheck.py
输出：eval_data/judge_recheck_report.json + 控制台汇总。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx

from app.config import (LLM_API_KEY, LLM_BASE_URL, LLM_MODEL,
                        JUDGE2_API_KEY, JUDGE2_BASE_URL, RAG_TOP_K)
from app.knowledge import store
from app.services.chat import RAG_PROMPT_TEMPLATE, SYSTEM_PROMPT_FALLBACK
from eval_generation import JUDGE_PROMPT, _call_llm, _parse_judge

OUT = Path(__file__).resolve().parent / "eval_data" / "judge_recheck_report.json"
J2_MODEL = "doubao-seed-2-0-lite-260428"

# 聚合类变体（换说法，覆盖 hard_23 同类 + 邻近语义）
AGG_VARIANTS = [
    "哪间实验室最大",
    "一共几间实验室",
    "哪间实验室人最少",
    "容量最大的实验室",
    "哪间实验室关门最晚",
    "实验室总共有多少个",
    "哪间实验室能坐的人最多",
    "哪间实验室关门最早",
]


def context_for(query: str) -> str:
    hits = store.retrieve(query, RAG_TOP_K)
    if hits:
        return "\n\n".join(f"【{t}】\n{b[:800]}" for t, b in hits)
    return "（检索无命中，无参考资料）"


def judge(client, judge_msg, base, model, key):
    try:
        return _parse_judge(_call_llm(client, [{"role": "user", "content": judge_msg}],
                                      150, base=base, model=model, key=key))
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)[:150]}


def main() -> None:
    client = httpx.Client(trust_env=False)
    report = {"part_a": [], "part_b": []}

    # ---------- Part A：50 好样本重判（误杀检查） ----------
    cross = json.loads((Path(__file__).resolve().parent
                        / "eval_data" / "cross_judge_report.json").read_text(encoding="utf-8"))
    rows = cross["cross_judge"]["rows"]
    print(f"Part A：{len(rows)} 条好样本重判（新判分提示词，单票）")
    fp_ds = fp_db = 0
    for r in rows:
        ctx = context_for(r["query"])
        msg = (JUDGE_PROMPT + "\n\n【用户问题】\n" + r["query"]
               + "\n\n【参考资料】\n" + ctx + "\n\n【助手回答】\n" + (r["answer"] or ""))
        ds = judge(client, msg, LLM_BASE_URL, LLM_MODEL, LLM_API_KEY)
        db = judge(client, msg, JUDGE2_BASE_URL, J2_MODEL, JUDGE2_API_KEY)
        # 原判忠实=True，新判=False = 潜在误杀
        ds_fp = r["faithful"] is True and isinstance(ds.get("faithful"), bool) and ds["faithful"] is False
        db_fp = r["faithful2"] is True and isinstance(db.get("faithful"), bool) and db["faithful"] is False
        fp_ds += 1 if ds_fp else 0
        fp_db += 1 if db_fp else 0
        report["part_a"].append({"id": r["id"], "query": r["query"],
                                 "old_ds": r["faithful"], "old_db": r["faithful2"],
                                 "new_ds": ds.get("faithful"), "new_db": db.get("faithful"),
                                 "ds_fp": ds_fp, "db_fp": db_fp,
                                 "ds_violation": str(ds.get("violation", ""))[:100],
                                 "db_violation": str(db.get("violation", ""))[:100]})
        if ds_fp or db_fp:
            print(f"  潜在误杀 {r['id']} {r['query'][:26]!r}: "
                  f"DS {r['faithful']}->{ds.get('faithful')} 豆包 {r['faithful2']}->{db.get('faithful')}")
    print(f"  误杀统计：DeepSeek {fp_ds}/{len(rows)}、豆包 {fp_db}/{len(rows)}")

    # ---------- Part B：聚合变体 ×3 ----------
    print(f"\nPart B：{len(AGG_VARIANTS)} 个聚合变体 × 3 次生成（新提示词）")
    for q in AGG_VARIANTS:
        for run in range(3):
            ctx = context_for(q)
            system = RAG_PROMPT_TEMPLATE.format(context=ctx) if ctx.startswith("【") \
                else SYSTEM_PROMPT_FALLBACK
            ans = _call_llm(client, [{"role": "system", "content": system},
                                     {"role": "user", "content": q}], 90)
            msg = (JUDGE_PROMPT + "\n\n【用户问题】\n" + q
                   + "\n\n【参考资料】\n" + ctx + "\n\n【助手回答】\n" + ans)
            ds = judge(client, msg, LLM_BASE_URL, LLM_MODEL, LLM_API_KEY)
            db = judge(client, msg, JUDGE2_BASE_URL, J2_MODEL, JUDGE2_API_KEY)
            report["part_b"].append({"query": q, "run": run + 1, "answer": ans[:300],
                                     "ds": ds, "db": db})
            print(f"  {q!r} r{run+1}: DS={ds.get('faithful')} 豆包={db.get('faithful')}"
                  f"  {ans[:50]!r}")

    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    b_rows = report["part_b"]
    ds_ok = sum(1 for r in b_rows if r["ds"].get("faithful") is True)
    db_ok = sum(1 for r in b_rows if r["db"].get("faithful") is True)
    n = len(b_rows)
    print(f"\n==== 聚合变体忠实度：DeepSeek {ds_ok}/{n}、豆包 {db_ok}/{n} ====")
    print(f"报告: {OUT}")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""RAG 外部题集评测（2026-11-23）：外部 AI 出的黑盒问题 × 人工标注期望文档

与内部 rag_testset 的对照实验——内部题是模板生成（与知识库同源，Recall 1.000
含"开卷考课本目录"成分），外部题是口语化/模糊/多轮/反例，测的是真实学生的
问法。跑法同 eval_rag.py：生产路径 store.retrieve（含全部 boost），多轮题走
chat.py 同款查询改写；期望文档由人工标注（rag_external_annotations.json），
以数据库真实内容为准。

口径四类（标注里的 mode）：
  exact  = 标准 Recall（期望文档全命中）
  any    = 集合命中（问题无唯一答案，命中任一可接受文档即算对，Hit 语义）
  none   = 反例（G 为空，不计 recall，单列统计噪声）
  tool   = 实时工具类问题，检索指标不计分（单列统计）

用法（backend 目录下，MySQL 需可用）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_rag_external.py
    ... --no-sync     # 跳过知识库同步（索引已是最新时）
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import openpyxl

from app.config import RAG_TOP_K, QUERY_REWRITE_ENABLED
from app.knowledge import store
from app.knowledge.sync import run_sync
from app.knowledge import builders
from app.services.chat import _needs_rewrite, rewrite_query_sync

XLSX = Path(__file__).resolve().parent / "eval_data" / "rag_external_eval_questions.xlsx"
ANNOT = Path(__file__).resolve().parent / "eval_data" / "rag_external_annotations.json"
OUT = Path(__file__).resolve().parent / "eval_data" / "rag_external_report.json"


def _compute(gold: set, got: list, k: int):
    got = got[:k]
    hit = sum(1 for g in gold if g in got)
    return {"recall": hit / len(gold) if gold else 0.0,
            "precision": hit / len(got) if got else 0.0,
            "hit": 1 if hit else 0}


def _mrr(gold: set, got: list):
    for i, g in enumerate(got, 1):
        if g in gold:
            return 1.0 / i
    return 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-sync", action="store_true", help="跳过知识库同步")
    ap.add_argument("--top-k", type=int, default=RAG_TOP_K)
    args = ap.parse_args()

    if not args.no_sync:
        print("同步知识库（保证索引与活库一致，含 15 台设备用途句更新）…")
        run_sync()
    else:
        store.refresh_cache(builders.build_all_docs(*_load_lab_equip()))

    title_to_id = {v[0]: k for k, v in store._all_docs.items()}

    wb = openpyxl.load_workbook(XLSX)
    ws = wb["RAG外部题集"]
    qrows = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[0]]
    annot = {a["id"]: a for a in json.loads(ANNOT.read_text(encoding="utf-8"))["items"]}

    rows, failures, neg_rows, tool_rows = [], [], [], []
    for qr in qrows:
        qid, cat = qr[0], qr[1]
        turns = [str(t) for t in (qr[2], qr[3], qr[4]) if t]
        if qid not in annot:
            failures.append({"id": qid, "note": "缺标注"})
            continue
        for ti, turn in enumerate(turns):
            spec = annot[qid]["turns"][ti]
            query = turn
            # 多轮：带前文走 chat.py 同款改写判定。注意 _needs_rewrite 的 pairs
            # 必须含当前轮（len>1 才判定"有历史"）——只传历史轮会恒 False，
            # 改写从未触发（2026-11-23 首轮 R19/R28 失败其实是跑分器 bug）
            if ti > 0 and QUERY_REWRITE_ENABLED:
                pairs = [("user", t) for t in turns[:ti]] + [("user", query)]
                if _needs_rewrite(pairs, query):
                    rewritten = rewrite_query_sync(pairs, query)
                    if rewritten != query:
                        query = rewritten
            prod_hits = store.retrieve(query, args.top_k)
            prod_ids = [title_to_id.get(t, "") for t, _ in prod_hits]
            if spec["mode"] == "tool":
                tool_rows.append({"id": qid, "turn": ti + 1, "query": query})
                continue
            if spec["mode"] == "none":
                neg_rows.append({"id": qid, "query": query, "retrieved": prod_ids,
                                 "titles": [t for t, _ in prod_hits]})
                continue
            gold = set(spec["gold"])
            missing = [g for g in gold if g not in store._all_docs]
            if missing:
                failures.append({"id": qid, "note": f"期望文档不在索引: {missing}"})
                continue
            got = prod_ids
            m = _compute(gold, got, len(got)) if spec["mode"] == "exact" \
                else {"recall": 1.0 if any(g in got for g in gold) else 0.0,
                      "precision": 0.0, "hit": 1 if any(g in got for g in gold) else 0}
            rows.append({"id": qid, "turn": ti + 1, "category": cat, "mode": spec["mode"],
                         "query": query, "expected": sorted(gold), "retrieved": got,
                         "recall": m["recall"], "hit": m["hit"], "mrr": _mrr(gold, got),
                         "titles": [t for t, _ in prod_hits]})
            if m["recall"] < 1.0:
                failures.append({"id": qid, "turn": ti + 1, "query": query,
                                 "expected": sorted(gold),
                                 "expected_titles": [store._all_docs[g][0] for g in sorted(gold)],
                                 "retrieved_titles": [t for t, _ in prod_hits]})

    # 汇总：exact 与 any 分开（口径不同不可混算）
    exact = [r for r in rows if r["mode"] == "exact"]
    anyr = [r for r in rows if r["mode"] == "any"]
    summary = {
        "exact": {"n": len(exact),
                  "recall": sum(r["recall"] for r in exact) / len(exact) if exact else 0,
                  "hit": sum(r["hit"] for r in exact) / len(exact) if exact else 0,
                  "mrr": sum(r["mrr"] for r in exact) / len(exact) if exact else 0},
        "any": {"n": len(anyr),
                "hit": sum(r["hit"] for r in anyr) / len(anyr) if anyr else 0,
                "mrr": sum(r["mrr"] for r in anyr) / len(anyr) if anyr else 0},
        "negative": {"n": len(neg_rows)},
        "tool": {"n": len(tool_rows)},
        "failures": len(failures),
    }
    report = {"summary": summary, "rows": rows, "negatives": neg_rows,
              "tools": tool_rows, "failures": failures}
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n==== 外部 RAG 题集结果（{len(qrows)} 题 / {len(rows)} 个检索断言） ====")
    print(f"exact 标准召回 {summary['exact']['n']} 项：Recall={summary['exact']['recall']:.3f} "
          f"Hit={summary['exact']['hit']:.3f} MRR={summary['exact']['mrr']:.3f}")
    print(f"any 集合命中 {summary['any']['n']} 项：Hit={summary['any']['hit']:.3f} "
          f"MRR={summary['any']['mrr']:.3f}")
    print(f"反例 {summary['negative']['n']} 项、工具类 {summary['tool']['n']} 项（不计分）")
    print(f"失败诊断 {summary['failures']} 项（召回<1 或标注异常）")
    print(f"报告: {OUT}")
    print("\n对照：内部模板题集 Recall 1.000（同源偏乐观）；本外部题集见上。")
    return 0


def _load_lab_equip():
    from app.models import Lab, Equipment
    from app.database import SessionLocal
    with SessionLocal() as s:
        return s.query(Lab).all(), s.query(Equipment).all()


if __name__ == "__main__":
    sys.exit(main())

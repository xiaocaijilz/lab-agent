"""RAG 检索评测（⑤ 阶段）：Recall / Precision / Hit / MRR

离线评测：跑一轮知识库同步（run_sync，保证索引和活库一致）→ 逐条用测试集
问题过两条检索路径：

  1. 生产路径 store.retrieve(query, top_k)：向量召回 + 实验室名 boost +
     聚合关键词 boost + 人工文档恒追加（chat.py 实际喂给模型的名单）；
  2. 纯向量对照：只做嵌入相似度 top-k，跳过全部 boost——量化三个 boost
     对生产路径的贡献，防止"指标好看但全靠兜底"。

⑥ 多轮指代：测试集条目可带 history 字段。默认行为与线上一致——history 的
条目先走 chat.py 同款查询改写（rewrite_query_sync + _needs_rewrite 判定）
再用改写结果检索；--no-rewrite 跳过改写，用于对照"没有改写时多轮条目会
召回多少"。改写的 LLM 调用只发生在带 history 且含指代词的条目上，其余
条目保持零 API 成本。

指标定义（G = 测试集标注的期望文档 id，R = 检索返回文档 id）：
  Recall@k  = |R∩G| / |G|      召回：期望文档被捞回了多少
  Precision = |R∩G| / |R|      精确：捞回的里面有多少是期望的
  Hit@k     = 1 if |R∩G|>0     命中：至少捞回一条期望文档
  MRR       = mean(1/首个期望文档的排名)

注意（结构性事实，不是 bug）：
  - 反例条目（G=∅）不参与上述指标，单独报告"噪声"；噪声统计时剔除恒追加的
    人工文档（rules/guide）——它们无条件附带，会结构性压低反例的"干净度"，
    这是设计取舍（规则类问题必中 > 反例零噪声）。
  - 生产路径返回条数随 boost 波动（5 + 名字 boost ≤4 + 聚合 1 + 人工 2），
    指标按"整份返回名单"计算——这就是 chat.py 实际给模型看的范围。

用法（backend 目录下，MySQL 需可用）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_rag.py
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_rag.py --no-sync   # 跳过同步，直接用现有索引
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_rag.py --no-rewrite  # 多轮条目不改写（对照）
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_rag.py --json report.json

退出码：0 = 通过门槛；1 = Recall 低于门槛；2 = 环境/数据错误。
"""
import argparse
import json
import os
import statistics
import sys
from pathlib import Path

# 离线评测必须不依赖网络：huggingface_hub 加载缓存模型时默认会联网校验
# etag，镜像（HF_ENDPOINT）不可达会挂死几分钟。这里强制只读本地缓存——
# 缓存完整即可加载；缓存缺失时模型加载干净地失败，报告里能看到全量失败
# 而不是脚本卡死。
os.environ.setdefault("HF_HUB_OFFLINE", "1")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import QUERY_REWRITE_ENABLED, RAG_TOP_K
from app.database import SessionLocal
from app.knowledge import builders, run_sync, store
from app.models import Equipment, Lab
from app.services.chat import _needs_rewrite, rewrite_query_sync

EVAL_DATA_DIR = Path(__file__).resolve().parent / "eval_data"
TESTSET_PATH = EVAL_DATA_DIR / "rag_testset.json"

# 聚合关键词（与 store.retrieve 里的 overview 触发词一致，改 store.py 必须同步这里）
OVERVIEW_KWS = ("几个", "多少", "哪些", "所有", "全部", "一共", "共有", "有哪些", "总览", "最")


def _load_testset(path: Path) -> dict:
    if not path.is_file():
        print(f"FAIL 测试集不存在：{path}（先跑 gen_rag_testset.py）")
        sys.exit(2)
    return json.loads(path.read_text(encoding="utf-8"))


def _refresh_cache_only() -> None:
    """--no-sync 时只刷内存缓存不重建索引。

    内存缓存（_all_docs/_lab_names/_manual_docs）只在 run_sync 里刷新；
    新进程跳过同步的话名字 boost 会静默失效、标题→id 反查表为空（Recall
    全部误报 0）。所以"跳过同步"必须自己把缓存刷一遍——索引不动，只读库。
    """
    db = SessionLocal()
    try:
        labs = db.query(Lab).all()
        equipment = db.query(Equipment).all()
    finally:
        db.close()
    store.refresh_cache(builders.build_all_docs(labs, equipment))


def _raw_vector(query: str, top_k: int) -> list[str]:
    """纯向量路径：只做嵌入相似度 top-k，跳过全部 boost（对照用）"""
    if not store._ensure_init():
        return []
    total = store._collection.count()
    if total == 0:
        return []
    qe = store._model.encode(
        [store.QUERY_INSTRUCTION + query], normalize_embeddings=True
    ).tolist()
    res = store._collection.query(query_embeddings=qe, n_results=min(top_k, total))
    metas = res["metadatas"][0]
    return [(metas[i] or {}).get("title", "") for i in range(len(metas))]


def _compute(gold: set[str], retrieved: list[str], k: int) -> dict:
    """对截断到前 k 的检索名单算 Recall/Precision/Hit（retrieved 是 doc id 列表）"""
    top = retrieved[:k]
    inter = len(set(top) & gold)
    return {
        "recall": inter / len(gold) if gold else 0.0,
        "precision": inter / len(top) if top else 0.0,
        "hit": 1.0 if inter > 0 else 0.0,
    }


def _mrr(gold: set[str], retrieved: list[str]) -> float:
    """首个期望文档的倒数排名（1 起；没捞到 = 0）"""
    for rank, doc_id in enumerate(retrieved, start=1):
        if doc_id in gold:
            return 1.0 / rank
    return 0.0


def main() -> int:
    ap = argparse.ArgumentParser(description="RAG 检索评测（离线）")
    ap.add_argument("--testset", default=str(TESTSET_PATH), help="测试集路径")
    ap.add_argument("--no-sync", action="store_true", help="跳过 run_sync，直接用现有索引")
    ap.add_argument("--top-k", type=int, default=RAG_TOP_K, help="检索条数（默认取配置）")
    ap.add_argument("--min-recall", type=float, default=0.90, help="Recall 门槛（默认 0.90）")
    ap.add_argument("--no-rewrite", action="store_true", help="带 history 的条目不做查询改写（对照用）")
    ap.add_argument("--json", default="", help="把报告 dict 写入该 JSON 文件")
    args = ap.parse_args()

    testset = _load_testset(Path(args.testset))
    items = testset["items"]
    top_k = args.top_k

    # 1. 同步知识库（保证索引与活库一致）。首次跑会下载模型/重建索引，较慢。
    #    跳过同步时只刷内存缓存（见 _refresh_cache_only 的说明）。
    if not args.no_sync:
        print("同步知识库（首次会加载嵌入模型，请稍候）…")
        run_sync()
    else:
        _refresh_cache_only()

    # 2. 标题 → doc id 反查表（retrieve 返回的是标题）
    title_to_id: dict[str, str] = {v[0]: k for k, v in store._all_docs.items()}
    manual_titles = {t for t, _ in store._manual_docs}

    pos_items = [i for i in items if i["relevant_doc_ids"]]
    neg_items = [i for i in items if not i["relevant_doc_ids"]]

    rows, failures, neg_rows, rewrites = [], [], [], []
    for item in pos_items:
        query = item["query"]
        # ⑥ 多轮指代：与线上同一判定（_needs_rewrite）和同一改写函数——评测的
        # 就是线上行为；改写失败返回原文，条目照常评测（Recall 会反映失败）。
        # hard_19 这类无 history 的条目不触发改写。
        if (
            not args.no_rewrite
            and QUERY_REWRITE_ENABLED
            and item.get("history")
        ):
            pairs = [(m["role"], m["content"]) for m in item["history"]] + [("user", query)]
            if _needs_rewrite(pairs, query):
                rewritten = rewrite_query_sync(pairs, query)
                if rewritten != query:
                    rewrites.append({"id": item["id"], "original": query, "rewritten": rewritten})
                    print(f"  改写: {query!r} → {rewritten!r}")
                query = rewritten

        gold = set(item["relevant_doc_ids"])
        prod_hits = store.retrieve(query, top_k)
        prod_ids = [title_to_id.get(t, "") for t, _ in prod_hits]
        raw_titles = _raw_vector(query, top_k)
        raw_ids = [title_to_id.get(t, "") for t in raw_titles]

        # 期望文档不在索引里（测试集过期）：记失败但不 crash
        missing_gold = [g for g in gold if g not in store._all_docs]
        if missing_gold:
            failures.append(
                {"id": item["id"], "query": query, "expected": sorted(gold),
                 "retrieved": prod_ids, "note": f"期望文档不在索引：{missing_gold}"}
            )

        prod_recall = _compute(gold, prod_ids, k=len(prod_ids))  # 整份名单
        rows.append({
            "id": item["id"], "query": query, "category": item["category"],
            "expected": sorted(gold), "retrieved": prod_ids,
            "prod_recall": prod_recall["recall"],
            "prod_precision": prod_recall["precision"],
            "prod_hit": prod_recall["hit"],
            "prod_mrr": _mrr(gold, prod_ids),
            "prod_len": len(prod_ids),
            "raw_recall": _compute(gold, raw_ids, top_k)["recall"],
            "raw_hit": _compute(gold, raw_ids, top_k)["hit"],
            "raw_len": len(raw_ids),
            "raw_ids": raw_ids,
        })
        if prod_recall["recall"] < 1.0:
            # 失败诊断：哪个 boost 触发过、期望/实际名单
            names_hit = [n for n in store._lab_names if n and n in query]
            kws_hit = [kw for kw in OVERVIEW_KWS if kw in query]
            appended = [t for t, _ in prod_hits if t in manual_titles]
            failures.append({
                "id": item["id"], "query": query,
                "expected": sorted(gold),
                "expected_titles": [store._all_docs[g][0] for g in sorted(gold)],
                "retrieved_titles": [t for t, _ in prod_hits],
                "name_boost": names_hit or None,
                "overview_kw": kws_hit or None,
                "manual_appended": appended or None,
            })

    for item in neg_items:
        prod_hits = store.retrieve(item["query"], top_k)
        noise = [t for t, _ in prod_hits if t not in manual_titles]
        neg_rows.append({
            "id": item["id"], "query": item["query"],
            "noise": noise,
            "retrieved": [t for t, _ in prod_hits],
        })

    # 3. 汇总
    def mean(xs):
        return statistics.fmean(xs) if xs else 0.0

    prod = {
        "recall": mean(r["prod_recall"] for r in rows),
        "precision": mean(r["prod_precision"] for r in rows),
        "hit": mean(r["prod_hit"] for r in rows),
        "mrr": mean(r["prod_mrr"] for r in rows),
        "avg_len": mean(r["prod_len"] for r in rows),
    }
    raw = {
        "recall": mean(r["raw_recall"] for r in rows),
        "hit": mean(r["raw_hit"] for r in rows),
    }
    # 纯向量路径分 k 明细（k 只有对纯向量才有"截断"意义）
    raw_by_k = {
        k: {"recall": mean(_compute(set(r["expected"]), r["raw_ids"], k)["recall"] for r in rows)}
        for k in (1, 3, 5)
    }

    by_category = {}
    for r in rows:
        c = by_category.setdefault(r["category"], {"n": 0, "recall": [], "precision": [], "mrr": []})
        c["n"] += 1
        c["recall"].append(r["prod_recall"])
        c["precision"].append(r["prod_precision"])
        c["mrr"].append(r["prod_mrr"])

    neg_with_noise = [n for n in neg_rows if n["noise"]]

    # 4. 报告
    print("\n==== RAG 检索评测报告 ====")
    print(f"测试集：{len(items)} 条（非反例 {len(pos_items)} / 反例 {len(neg_items)}），"
          f"top_k={top_k}，活库文档 {len(store._all_docs)} 份")
    multi_items = [i for i in items if i.get("history")]
    if multi_items:
        print(f"⑥ 多轮条目 {len(multi_items)} 条，查询改写 {'关闭（--no-rewrite）' if args.no_rewrite else '开启'}，"
              f"生效 {len(rewrites)} 条")
        for r in rewrites:
            print(f"    {r['original']!r} → {r['rewritten']!r}")
    print("\n| 路径 | Recall | Precision | Hit | MRR | 平均返回条数 |")
    print("|---|---|---|---|---|---|")
    print(f"| 生产 retrieve()（含全部 boost） | {prod['recall']:.3f} | {prod['precision']:.3f} "
          f"| {prod['hit']:.3f} | {prod['mrr']:.3f} | {prod['avg_len']:.1f} |")
    print(f"| 纯向量对照（无 boost，k={top_k}） | {raw['recall']:.3f} | - | {raw['hit']:.3f} | - | {top_k} |")
    raw_k_line = " / ".join(f"R@{k}={raw_by_k[k]['recall']:.3f}" for k in (1, 3, 5))
    print(f"\n纯向量分 k 召回（对照）：{raw_k_line}")

    print("\n| 分类（生产路径） | 条数 | Recall | Precision | MRR |")
    print("|---|---|---|---|---|")
    for cat, c in sorted(by_category.items()):
        print(f"| {cat} | {c['n']} | {mean(c['recall']):.3f} | {mean(c['precision']):.3f} | {mean(c['mrr']):.3f} |")

    if failures:
        print(f"\n== 失败清单（生产路径 Recall<1，共 {len(failures)} 条）==")
        for f in failures:
            print(f"\n- [{f['id']}] {f['query']}")
            print(f"  期望: {f['expected_titles']}")
            print(f"  实际: {f['retrieved_titles']}")
            if f.get("name_boost"):
                print(f"  诊断: 名字 boost 触发 {f['name_boost']}")
            if f.get("overview_kw"):
                print(f"  诊断: 聚合关键词触发 {f['overview_kw']}")
            if f.get("manual_appended"):
                print(f"  诊断: 恒追加人工文档 {f['manual_appended']}")
            if f.get("note"):
                print(f"  诊断: {f['note']}")

    print(f"\n== 反例噪声（{len(neg_items)} 条，已剔除恒追加的人工文档 rules/guide）==")
    print(f"{len(neg_with_noise)}/{len(neg_items)} 条检出了非人工文档噪声")
    for n in neg_rows:
        print(f"- [{n['id']}] {n['query']} → 噪声: {n['noise'] or '无'}")

    passed = prod["recall"] >= args.min_recall
    print(f"\n==== 结论：生产路径 Recall={prod['recall']:.3f} "
          f"（门槛 {args.min_recall:.2f}）→ {'通过 ✅' if passed else '不通过 ❌'} ====")

    if args.json:
        report = {
            "testset": str(Path(args.testset)),
            "counts": {"total": len(items), "positive": len(pos_items), "negative": len(neg_items)},
            "top_k": top_k,
            "production": prod,
            "raw_vector": raw,
            "raw_vector_by_k": raw_by_k,
            "by_category": {cat: {k2: (mean(v) if isinstance(v, list) else v)
                                  for k2, v in c.items()}
                            for cat, c in by_category.items()},
            "failures": failures,
            "negative": {"noise_items": len(neg_with_noise), "details": neg_rows},
            "rewrite": {"enabled": not args.no_rewrite and QUERY_REWRITE_ENABLED,
                        "multi_turn_items": len(multi_items),
                        "applied": rewrites},
            "gate": {"min_recall": args.min_recall, "passed": passed},
        }
        Path(args.json).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"报告已写入 {args.json}")

    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())

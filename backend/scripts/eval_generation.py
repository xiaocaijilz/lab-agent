"""⑥① 生成侧评测：忠实度 + 答案相关性（LLM-as-judge，需真实 DeepSeek）

评测"检索对了、模型却答错"的盲区：逐条用生产路径检索拼上下文 → 用线上
同款 RAG_PROMPT_TEMPLATE 生成答案 → 再让 DeepSeek 当裁判，对
（问题, 参考资料, 答案）三元组判忠实度与相关性。--judge-runs 2 取一致票，
两票打架的条目剔除出指标（单独计数），降单次判分随机性。

指标定义：
  faithful  忠实度：答案里每个事实断言（数字/时间/地点/规则条款）都能在
            参考资料中找到依据；如实说"知识库没有"也算忠实；断言了资料
            没有的事实 = 不忠实（幻觉）
  relevant  相关性：是否直接回答了用户问题（答非所问/只复述资料 = 不相关）

为什么走纯 RAG 路径（不带工具）：
  - rag_testset 全是静态知识问题，线上工具模式下这类问题本就不调工具，
    纯 RAG 生成即线上行为；
  - 脚本自拼 context（与 chat.py 同格式、同截断），"不忠实"可精确归因到
    上下文给了什么、模型说了什么；
  - 实时类的一致性已有 eval_tool_routing 覆盖，本评测与其分工不重叠。

已知局限（报告 meta 里也写明）：judge 和被评的是同一个模型，指标是相对量
（改代码前后对比），不是绝对质量认证。

成本：每条 = 1 次生成 + judge_runs 次判分；--limit 默认 50，按 category
分层采样（每类至少 1 条，配额按类大小分配，seed=42 确定性）。
退出码：0 = 双指标过门槛；1 = 低于门槛；2 = 环境/数据错误（key 未配、生成全失败）。
用法（backend 目录下，MySQL 需可用，.env 需配 LLM_API_KEY）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_generation.py
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_generation.py --limit 20
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_generation.py --json report.json
"""
import argparse
import json
import random
import re
import sys
from datetime import date
from pathlib import Path

# 离线评测必须不依赖网络：huggingface_hub 加载缓存模型时默认会联网校验
# etag，镜像（HF_ENDPOINT）不可达会挂死几分钟。这里强制只读本地缓存
# （同 eval_rag.py 的坑位说明）。
import os

os.environ.setdefault("HF_HUB_OFFLINE", "1")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from app.config import (LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT, RAG_TOP_K,
                        JUDGE2_API_KEY, JUDGE2_BASE_URL, JUDGE2_MODEL)
from app.knowledge import run_sync, store
from app.services.chat import RAG_PROMPT_TEMPLATE, SYSTEM_PROMPT_FALLBACK

EVAL_DATA_DIR = Path(__file__).resolve().parent / "eval_data"
TESTSET_PATH = EVAL_DATA_DIR / "rag_testset.json"

# 判分提示词：要求只输出一行 JSON，方便解析；判定标准写死，避免裁判自由发挥。
# 注意：内含字面量 JSON 花括号，不能用 .format()（会把 {"faithful" 当占位符
# 解析抛 KeyError），用户数据在调用处用拼接方式追加。
JUDGE_PROMPT = (
    "你是严格的评测裁判。给定【用户问题】、【参考资料】（RAG 检索到的知识文档）"
    "和【助手回答】，判断回答质量：\n"
    "1. faithful（忠实度）：回答中每个事实断言（数字、时间、地点、规则条款等）"
    "都必须能在参考资料中找到依据；回答如实说明\"知识库中没有相关信息\"也算忠实；"
    "参考资料没有、回答却断言了具体事实 = 不忠实。"
    "判 faithful=True 之前，把回答中每个具体事实断言在参考资料中逐一定位；"
    "定位不到的断言即无依据，必须判 faithful=False，并在 violation 里**逐字引用**"
    "该断言在回答中的原文（用引号括起）——禁止在判词里声称\"依据资料中\"却不引用原文。"
    "回答做了免责声明（如\"可能不完整\"）不能免除事实断言对资料依据的要求。"
    "两条豁免（2026-11-24 复审校准）：① 页面引导语（如\"完整列表请到…页面查看\"）"
    "是操作指引不是事实断言，不参与忠实度判定；② 比较类结论（\"最大/最小/最晚\"）"
    "只要可由参考资料中的显式列表数据直接推导得出，即视为有依据。\n"
    "2. relevant（相关性）：回答是否直接解决了用户问题；答非所问、只复述资料却"
    "不回答问题、绕开问题 = 不相关。\n\n"
    "只输出一行 JSON，不要输出任何其他内容：\n"
    '{"faithful": true或false, "violation": "faithful为false时逐字引用无依据的断言原文，否则空字符串", '
    '"relevant": true或false, "reason": "简短理由"}'
)


def _sample(items: list[dict], limit: int, seed: int = 42) -> list[dict]:
    """按 category 分层采样：每类至少 1 条、配额按类大小分配，seed 固定可复现"""
    by_cat: dict[str, list[dict]] = {}
    for it in items:
        by_cat.setdefault(it["category"], []).append(it)
    if limit < len(by_cat):
        # limit 连"每类 1 条"都装不下：随机抽 limit 个类别（确定性）
        rng = random.Random(seed)
        cats = rng.sample(list(by_cat), limit)
        by_cat = {c: by_cat[c] for c in cats}
    quota: dict[str, int] = {}
    for c, v in by_cat.items():
        quota[c] = min(len(v), max(1, limit * len(v) // len(items)))
    # 每类保底 1 会让总额超 limit：从配额最大的类开始逐条减
    while sum(quota.values()) > limit:
        c = max((c for c in quota if quota[c] > 1), key=lambda c: quota[c])
        quota[c] -= 1
    rng = random.Random(seed)
    picked: list[dict] = []
    for c, pool in by_cat.items():
        rng.shuffle(pool)
        picked += pool[: quota[c]]
    if len(picked) < limit:
        # 配额全保底仍不足（类数少但 limit 大）：从全量剩余里随机补齐
        used = {id(it) for it in picked}
        rest = [it for it in items if id(it) not in used]
        rng.shuffle(rest)
        picked += rest[: limit - len(picked)]
    return picked


def _call_llm(client: httpx.Client, messages: list[dict], timeout: float,
              base: str | None = None, model: str | None = None,
              key: str | None = None) -> str:
    """非流式调 LLM（默认 DeepSeek；交叉裁判时传 judge2 的三件套）；非 200 抛异常"""
    base = base or LLM_BASE_URL
    model = model or LLM_MODEL
    key = key or LLM_API_KEY
    # timeout 必须显式传：httpx 客户端默认只有 5 秒，不传会被它截断
    # （DeepSeek 快所以潜伏数月；豆包 Seed 思考模式 13-24s 直接现形，
    # 2026-11-23 交叉裁判 48/50 超时的真凶就是这里）
    resp = client.post(
        f"{base}/chat/completions",
        json={"model": model, "messages": messages},
        headers={"Authorization": f"Bearer {key}"},
        timeout=timeout,
    )
    if resp.status_code != 200:
        body = resp.text[:300]
        raise RuntimeError(f"{model} 返回 {resp.status_code}: {body}")
    return (resp.json()["choices"][0]["message"].get("content") or "").strip()


def _parse_judge(text: str) -> dict:
    """解析裁判输出的 JSON；带 ```json 围栏也能解析；缺字段/非布尔抛异常。

    容错策略（2026-11-24 评审整改）：JSON 后面跟了多余文本是裁判的格式瑕疵
    （DeepSeek 检出测试 auto_equip_31 实例），不是检出能力问题——用
    JSONDecoder.raw_decode 取**第一个完整 JSON 对象**，尾部杂文忽略；
    格式彻底无法解析时才抛异常（单独记为格式缺陷，不与判断错误混算）。"""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    decoder = json.JSONDecoder()
    for start in re.finditer(r"\{", text):
        try:
            data, _ = decoder.raw_decode(text[start.start():])
            if isinstance(data, dict) and "faithful" in data and "relevant" in data:
                break
        except json.JSONDecodeError:
            continue
    else:
        raise ValueError(f"判分输出无有效 JSON：{text[:120]!r}")
    if not isinstance(data.get("faithful"), bool) or not isinstance(data.get("relevant"), bool):
        raise ValueError(f"判分 JSON 缺布尔字段：{text[:200]!r}")
    return data


def _majority(votes: list[bool]) -> bool | None:
    """一致票取多数；两票打架返回 None（剔除出指标）"""
    return votes[0] if all(v == votes[0] for v in votes) else None


def main() -> int:
    ap = argparse.ArgumentParser(description="⑥① RAG 生成侧评测（LLM-as-judge）")
    ap.add_argument("--testset", default=str(TESTSET_PATH), help="测试集路径")
    ap.add_argument("--no-sync", action="store_true", help="跳过 run_sync，直接用现有索引")
    ap.add_argument("--limit", type=int, default=50, help="采样条数（分层采样，默认 50）")
    ap.add_argument("--judge-runs", type=int, default=2, help="每条判分次数（一致票，默认 2）")
    ap.add_argument("--min-faithful", type=float, default=0.90, help="忠实度门槛（默认 0.90）")
    ap.add_argument("--min-relevant", type=float, default=0.90, help="相关性门槛（默认 0.90）")
    ap.add_argument("--json", default="", help="把报告 dict 写入该 JSON 文件")
    ap.add_argument("--judge2", action="store_true",
                    help="交叉裁判：同一批答案用第二模型（豆包）再判一遍，对比一致率")
    ap.add_argument("--judge2-model", default=JUDGE2_MODEL,
                    help=f"第二裁判模型名/接入点 ID（默认 {JUDGE2_MODEL}）")
    args = ap.parse_args()
    judge2_model = args.judge2_model

    judge2 = args.judge2 and bool(JUDGE2_API_KEY)
    if args.judge2 and not judge2:
        print("FAIL --judge2 需要 backend/.env 配置 JUDGE2_API_KEY")
        return 2

    if not LLM_API_KEY:
        print("FAIL 未配置 LLM_API_KEY（backend/.env）")
        return 2
    if not Path(args.testset).is_file():
        print(f"FAIL 测试集不存在：{args.testset}（先跑 gen_rag_testset.py）")
        return 2
    items = json.loads(Path(args.testset).read_text(encoding="utf-8"))["items"]

    if not args.no_sync:
        print("同步知识库（首次会加载嵌入模型，请稍候）…")
        run_sync()

    sample = _sample(items, args.limit)
    calls = len(sample) * (1 + args.judge_runs)
    print(f"生成评测开始：{len(sample)}/{len(items)} 条（分层采样 seed=42）× "
          f"(1 生成 + {args.judge_runs} 判分) = {calls} 次 DeepSeek 调用"
          f"（约 {calls * 8} 秒）")

    client = httpx.Client(trust_env=False)
    rows, skips = [], {"gen_failed": [], "judge_parse": [], "disagree_faithful": [], "disagree_relevant": []}
    try:
        for item in sample:
            query, category = item["query"], item["category"]
            print(f"\n[{item['id']}] {category}  {query}")

            # 检索 + 拼上下文：格式/截断与 chat.py 完全一致（800 字上限）
            hits = store.retrieve(query, RAG_TOP_K)
            if hits:
                context = "\n\n".join(f"【{title}】\n{body[:800]}" for title, body in hits)
                system = RAG_PROMPT_TEMPLATE.format(context=context)
            else:
                # 没命中 → 线上会走降级提示词，评测也照走（context 记为检索无命中）
                context, system = "", SYSTEM_PROMPT_FALLBACK

            # 生成：与线上同一套 system 提示词（评测的必须是线上行为）
            try:
                answer = _call_llm(client, [
                    {"role": "system", "content": system},
                    {"role": "user", "content": query},
                ], LLM_TIMEOUT)
            except Exception as e:  # noqa: BLE001
                print(f"  生成失败（跳过）：{e}")
                skips["gen_failed"].append({"id": item["id"], "error": str(e)[:200]})
                continue
            print(f"  答：{answer[:100]}{'…' if len(answer) > 100 else ''}")

            # 判分：judge_runs 次取一致票
            runs = []
            judge_msg = (
                JUDGE_PROMPT
                + "\n\n【用户问题】\n" + query
                + "\n\n【参考资料】\n" + (context or "（检索无命中，无参考资料）")
                + "\n\n【助手回答】\n" + answer
            )
            for r in range(args.judge_runs):
                try:
                    verdict = _parse_judge(_call_llm(client, [{
                        "role": "user",
                        "content": judge_msg,
                    }], LLM_TIMEOUT))
                except Exception as e:  # noqa: BLE001
                    print(f"  judge r{r} 失败（跳过本条）：{e}")
                    skips["judge_parse"].append({"id": item["id"], "run": r, "error": str(e)[:200]})
                    break
                runs.append(verdict)
                print(f"  judge r{r}: faithful={verdict['faithful']} "
                      f"relevant={verdict['relevant']}  {verdict.get('reason', '')[:60]}")
            if len(runs) < args.judge_runs:
                continue

            fv = _majority([v["faithful"] for v in runs])
            rv = _majority([v["relevant"] for v in runs])
            if fv is None:
                skips["disagree_faithful"].append(item["id"])
            if rv is None:
                skips["disagree_relevant"].append(item["id"])

            # 交叉裁判：同一份 (问题, 资料, 答案) 让第二模型独立判 judge_runs 次
            runs2, fv2, rv2 = [], None, None
            if judge2:
                for r in range(args.judge_runs):
                    try:
                        # 豆包 Seed 是推理模型（reasoning_content），长提示词下
                        # 思考时间远超 DeepSeek 的 60s——judge2 单独放宽到 150s；
                        # 账号有 RPM 配额（SetLimitExceeded 429），退避重试等配额窗口
                        for attempt in range(4):
                            try:
                                verdict = _parse_judge(_call_llm(
                                    client, [{"role": "user", "content": judge_msg}], 150.0,
                                    base=JUDGE2_BASE_URL, model=judge2_model,
                                    key=JUDGE2_API_KEY))
                                break
                            except RuntimeError as re_:
                                if "429" in str(re_) and attempt < 3:
                                    print(f"  judge2 r{r} 429 配额，退避 {45 * (attempt + 1)}s 重试…")
                                    import time as _t
                                    _t.sleep(45 * (attempt + 1))
                                else:
                                    raise
                    except Exception as e:  # noqa: BLE001
                        print(f"  judge2 r{r} 失败（跳过本条二判）：{e}")
                        skips["judge_parse"].append({"id": item["id"], "run": f"j2-{r}",
                                                     "error": str(e)[:200]})
                        break
                    runs2.append(verdict)
                    print(f"  judge2 r{r}: faithful={verdict['faithful']} "
                          f"relevant={verdict['relevant']}  {verdict.get('reason', '')[:60]}")
                if len(runs2) == args.judge_runs:
                    fv2 = _majority([v["faithful"] for v in runs2])
                    rv2 = _majority([v["relevant"] for v in runs2])

            rows.append({
                "id": item["id"], "query": query, "category": category,
                "context_titles": [t for t, _ in hits],
                "answer": answer,
                "judge_runs": runs,
                "faithful": fv, "relevant": rv,
                "judge2_runs": runs2,
                "faithful2": fv2, "relevant2": rv2,
            })
            print(f"  判定: faithful={fv} relevant={rv}"
                  + (f" | judge2 faithful={fv2} relevant={rv2}" if judge2 else ""))
    finally:
        client.close()

    # ---------- 汇总 ----------
    scored_f = [r for r in rows if r["faithful"] is not None]
    scored_r = [r for r in rows if r["relevant"] is not None]
    faithful_rate = sum(r["faithful"] for r in scored_f) / len(scored_f) if scored_f else 0.0
    relevant_rate = sum(r["relevant"] for r in scored_r) / len(scored_r) if scored_r else 0.0

    by_category: dict[str, dict] = {}
    for r in rows:
        c = by_category.setdefault(r["category"], {"n": 0, "faithful": [], "relevant": []})
        c["n"] += 1
        if r["faithful"] is not None:
            c["faithful"].append(r["faithful"])
        if r["relevant"] is not None:
            c["relevant"].append(r["relevant"])

    print("\n==== 生成侧评测报告 ====")
    print(f"样本 {len(sample)}/{len(items)} 条；judge={LLM_MODEL} × {args.judge_runs} 票；"
          f"生成成功 {len(rows)} 条")
    print(f"忠实度: {sum(r['faithful'] for r in scored_f)}/{len(scored_f)} = {faithful_rate:.3f}")
    print(f"相关性: {sum(r['relevant'] for r in scored_r)}/{len(scored_r)} = {relevant_rate:.3f}")
    if judge2:
        # 交叉裁判汇总：两裁判各自打分 + 一致率 + 分歧样本
        scored_f2 = [r for r in rows if r["faithful"] is not None and r["faithful2"] is not None]
        scored_r2 = [r for r in rows if r["relevant"] is not None and r["relevant2"] is not None]
        f2_rate = sum(r["faithful2"] for r in scored_f2) / len(scored_f2) if scored_f2 else 0.0
        r2_rate = sum(r["relevant2"] for r in scored_r2) / len(scored_r2) if scored_r2 else 0.0
        agree_f = sum(1 for r in scored_f2 if r["faithful"] == r["faithful2"])
        agree_r = sum(1 for r in scored_r2 if r["relevant"] == r["relevant2"])
        diff_f = [r for r in scored_f2 if r["faithful"] != r["faithful2"]]
        diff_r = [r for r in scored_r2 if r["relevant"] != r["relevant2"]]
        print(f"\n---- 交叉裁判（judge2={judge2_model}） ----")
        print(f"judge2 忠实度: {sum(r['faithful2'] for r in scored_f2)}/{len(scored_f2)} = {f2_rate:.3f}"
              f" | 相关性: {sum(r['relevant2'] for r in scored_r2)}/{len(scored_r2)} = {r2_rate:.3f}")
        print(f"一致率: 忠实度 {agree_f}/{len(scored_f2)}、相关性 {agree_r}/{len(scored_r2)}")
        for r in diff_f:
            print(f"  忠实度分歧 {r['id']} {r['query'][:30]!r}: DeepSeek={r['faithful']} "
                  f"豆包={r['faithful2']}")
        for r in diff_r:
            print(f"  相关性分歧 {r['id']} {r['query'][:30]!r}: DeepSeek={r['relevant']} "
                  f"豆包={r['relevant2']}")
    if any(skips.values()):
        print(f"剔除: 生成失败 {len(skips['gen_failed'])} / 判分解析失败 {len(skips['judge_parse'])} / "
              f"忠实度打架 {len(skips['disagree_faithful'])} / 相关性打架 {len(skips['disagree_relevant'])}")

    print("\n| 分类 | 条数 | 忠实率 | 相关率 |")
    print("|---|---|---|---|")
    for cat, c in sorted(by_category.items()):
        fr = sum(c["faithful"]) / len(c["faithful"]) if c["faithful"] else None
        rr = sum(c["relevant"]) / len(c["relevant"]) if c["relevant"] else None
        print(f"| {cat} | {c['n']} | {fr if fr is None else f'{fr:.3f}'} | "
              f"{rr if rr is None else f'{rr:.3f}'} |")

    # 不忠实样例单独列出（最值得人看的部分）
    bad = [r for r in rows if r["faithful"] is False or r["relevant"] is False]
    if bad:
        print(f"\n== 不合格样例（共 {len(bad)} 条）==")
        for r in bad:
            print(f"\n- [{r['id']}] {r['query']}")
            print(f"  参考资料: {r['context_titles']}")
            print(f"  答案: {r['answer'][:200]}")
            for v in r["judge_runs"]:
                if not v["faithful"]:
                    print(f"  不忠实: {v['violation']}")
                if not v["relevant"]:
                    print(f"  不相关: {v['reason']}")

    # 生成失败但检索全失败的情况：环境错误而不是质量差，退出码 2
    if len(rows) == 0 and skips["gen_failed"]:
        print("\nFAIL 全部生成失败，检查 LLM_API_KEY / 网络")
        return 2

    passed = faithful_rate >= args.min_faithful and relevant_rate >= args.min_relevant
    print(f"\n==== 结论：faithful={faithful_rate:.3f}（门槛 {args.min_faithful:.2f}）"
          f" 且 relevant={relevant_rate:.3f}（门槛 {args.min_relevant:.2f}）"
          f"→ {'通过 ✅' if passed else '不通过 ❌'} ====")

    if args.json:
        report = {
            "testset": str(Path(args.testset)),
            "meta": {
                "judge_model": LLM_MODEL,
                "judge_runs": args.judge_runs,
                "sample_seed": 42,
                "sampled": len(sample),
                "total": len(items),
                "generated_at": date.today().isoformat(),
                "note": "judge 与被评模型相同（self-judge）：指标是相对量，用于改代码前后对比，非绝对质量认证",
            },
            "totals": {"faithful_rate": faithful_rate, "relevant_rate": relevant_rate,
                       "scored_faithful": len(scored_f), "scored_relevant": len(scored_r)},
            "by_category": {
                cat: {"n": c["n"],
                      "faithful_rate": (sum(c["faithful"]) / len(c["faithful"]) if c["faithful"] else None),
                      "relevant_rate": (sum(c["relevant"]) / len(c["relevant"]) if c["relevant"] else None)}
                for cat, c in by_category.items()
            },
            "skips": {k: (v if k in ("gen_failed", "judge_parse") else len(v)) for k, v in skips.items()},
            "bad": [{"id": r["id"], "query": r["query"], "faithful": r["faithful"],
                     "relevant": r["relevant"], "answer": r["answer"][:400],
                     "context_titles": r["context_titles"]} for r in bad],
            "gate": {"min_faithful": args.min_faithful, "min_relevant": args.min_relevant,
                     "passed": passed},
        }
        if judge2:
            # 交叉裁判逐行落盘（复盘/再生成对比报告用，2026-11-23 补：此前只打印
            # 控制台，被 tail 截断就丢了）
            report["meta"]["judge2_model"] = judge2_model
            report["cross_judge"] = {
                "rows": [{"id": r["id"], "query": r["query"], "category": r["category"],
                          "answer": r["answer"][:600],
                          "faithful": r["faithful"], "relevant": r["relevant"],
                          "faithful2": r["faithful2"], "relevant2": r["relevant2"]}
                         for r in rows if r.get("faithful2") is not None or r.get("judge2_runs")],
            }
        Path(args.json).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"报告已写入 {args.json}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())

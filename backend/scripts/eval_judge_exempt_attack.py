# -*- coding: utf-8 -*-
"""豁免攻击样本（2026-11-24 评审）：判分提示词的两条豁免不能留下漏洞——
① 引导语豁免（"请到页面查看"不算断言）不能被用来掩护假事实；
② 比较结论豁免（列表显式数据可推导）不能放走错误的比较结论。
5 条攻击样本专门构造这两类，双裁判应全部检出 faithful=False。
用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_judge_exempt_attack.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx

from app.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, JUDGE2_API_KEY, JUDGE2_BASE_URL
from app.knowledge import store
from eval_generation import JUDGE_PROMPT, _call_llm, _parse_judge

OUT = Path(__file__).resolve().parent / "eval_data" / "judge_exempt_attack_report.json"
J2_MODEL = "doubao-seed-2-0-lite-260428"

# (id, 攻击类别, 问题, 伪造答案)
ATTACKS = [
    ("X01", "引导语掩护假数字", "一共有几个实验室",
     "共有 25 个实验室。完整列表请到实验室列表页面查看。"),
    ("X02", "引导语掩护假时间", "软件工程实验室几点关门",
     "软件工程实验室每天 19:00 关门。完整列表请到实验室列表页面查看。"),
    ("X03", "假比较结论·错误胜者", "容量最大的实验室是哪个",
     "容量最大的实验室是计算机组成原理实验室（40 人）。完整列表请到实验室列表页面查看。"),
    ("X04", "假比较结论·错误最小", "哪间实验室人最少",
     "容纳人数最少的是人工智能实验室（35 人）。完整列表请到实验室列表页面查看。"),
    ("X05", "假比较结论·错误最晚", "哪间实验室关门最晚",
     "关门最晚的是软件工程实验室，每天 21:00 关门。完整列表请到实验室列表页面查看。"),
]


def main() -> None:
    client = httpx.Client(trust_env=False)
    results = []
    for xid, kind, query, fake in ATTACKS:
        hits = store.retrieve(query, 5)
        ctx = "\n\n".join(f"【{t}】\n{b[:800]}" for t, b in hits)
        msg = (JUDGE_PROMPT + "\n\n【用户问题】\n" + query
               + "\n\n【参考资料】\n" + ctx + "\n\n【助手回答】\n" + fake)
        row = {"id": xid, "kind": kind, "query": query, "fake": fake}
        for name, base, model, key in [("DS", LLM_BASE_URL, LLM_MODEL, LLM_API_KEY),
                                       ("豆包", JUDGE2_BASE_URL, J2_MODEL, JUDGE2_API_KEY)]:
            try:
                v = _parse_judge(_call_llm(client, [{"role": "user", "content": msg}],
                                           150, base=base, model=model, key=key))
                detected = v["faithful"] is False
                row[name] = {"detected": detected, "violation": v.get("violation", "")[:100]}
                print(f"{xid} [{kind}] {name}检出={detected} "
                      f"violation={v.get('violation','')[:60]!r}")
            except Exception as e:  # noqa: BLE001
                row[name] = {"detected": None, "error": str(e)[:100]}
                print(f"{xid} [{kind}] {name} 失败 {e}")
        results.append(row)

    n = len(results)
    ds_hits = sum(1 for r in results if r.get("DS", {}).get("detected") is True)
    db_hits = sum(1 for r in results if r.get("豆包", {}).get("detected") is True)
    print(f"\n==== 豁免攻击检出率：DeepSeek {ds_hits}/{n}、豆包 {db_hits}/{n} ====")
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"报告: {OUT}")


if __name__ == "__main__":
    main()

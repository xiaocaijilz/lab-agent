"""⑥ 一键评测汇总：顺序跑 检索 → 工具路由 → 生成 → 预约流程 → 轨迹，出总报告 + 总退出码

五个评测的退出码约定一致：0 = 通过门槛；1 = 低于门槛；2 = 环境/数据错误。
本脚本按序逐个跑（生成侧要调 DeepSeek，全套约 15~25 分钟）：
  - 环境错误(2)立即中止后续——环境没就绪，继续跑只会空耗 DeepSeek 配额；
  - 门槛不达标(1)记下来继续跑完，最后汇总总退出码（2 > 1 > 0）。
每个评测的报告写到 eval_data/eval_all_<档>.json，本脚本的汇总写
eval_data/eval_all_report.json（各档 gate.passed 与指标摘录）。

用法（backend 目录下，需 Java 8000 + AI 服务 8001 都活着）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_all.py
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/eval_all.py --skip generation
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent  # scripts/
BACKEND = BASE.parent

# Windows 控制台默认 GBK：汇总行的 emoji（⏭✅❌⚠）打印会抛
# UnicodeEncodeError 崩掉整个汇总（分档报告已落盘，但退出码 1 误报）。
# 与子进程同款环境变量，统一 UTF-8 输出
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# 顺序即"查得到 → 分得对 → 答得忠 → 办得成 → 过程对"的闭环顺序。
# out_name 是相对 backend cwd 的路径（子进程 cwd=BACKEND，脚本原样写该路径）
STAGES = [
    ("检索 Recall/Precision/MRR", "eval_rag.py", "scripts/eval_data/eval_all_rag.json", "min_recall"),
    ("工具路由分流", "eval_tool_routing.py", "scripts/eval_data/eval_all_routing.json", "min_accuracy"),
    ("生成忠实度/相关性", "eval_generation.py", "scripts/eval_data/eval_all_generation.json", "min_faithful"),
    ("预约流程", "eval_booking_flow.py", "scripts/eval_data/eval_all_booking.json", "min_pass_rate"),
    ("Agent 轨迹（序列/追问/失败）", "eval_trajectory.py", "scripts/eval_data/eval_all_trajectory.json", "min_accuracy"),
]


def metric_of(report: dict, key: str) -> str:
    """从报告里摘一行指标给人看；报告结构各档不同，取不到就留空"""
    try:
        if key == "min_pass_rate":
            return f"{report['pass_rate']:.3f}"
        if key == "min_accuracy":
            return f"{report['accuracy']:.3f}"
        if key == "min_faithful":
            t = report["totals"]
            return f"faithful {t['faithful_rate']:.3f} / relevant {t['relevant_rate']:.3f}"
        if key == "min_recall":
            prod = report["production"]
            return (f"Recall {prod['recall']:.3f} / Precision {prod['precision']:.3f} / "
                    f"MRR {prod['mrr']:.3f}")
    except (KeyError, TypeError):
        pass
    return "（指标提取失败，看分档报告）"


def main() -> int:
    ap = argparse.ArgumentParser(description="⑥ 一键评测汇总")
    ap.add_argument("--skip", default="", help="跳过的档（逗号分隔：rag/routing/generation/booking/trajectory）")
    args = ap.parse_args()
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}

    rows = []
    total_exit = 0
    t_start = time.time()
    for name, script, out_name, gate_key in STAGES:
        tag = {"eval_rag.py": "rag", "eval_tool_routing.py": "routing",
               "eval_generation.py": "generation", "eval_booking_flow.py": "booking",
               "eval_trajectory.py": "trajectory"}[script]
        if tag in skip:
            print(f"\n[{name}] 已跳过（--skip {tag}）")
            rows.append({"name": name, "script": script, "exit": None, "skipped": True})
            continue

        print(f"\n{'=' * 64}\n[{name}] {script}\n{'=' * 64}", flush=True)
        t0 = time.time()
        proc = subprocess.run(
            [sys.executable, str(BASE / script), "--json", out_name],
            cwd=str(BACKEND),
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        dt = time.time() - t0
        # 子进程把分档报告写在 backend/ 下（out_name 是相对 cwd 的路径）
        report = {}
        report_path = BACKEND / out_name
        if report_path.exists():
            report = json.loads(report_path.read_text(encoding="utf-8"))
        gate = report.get("gate") or {}
        metric = metric_of(report, gate_key) if report else ""
        print(f"[{name}] 退出码 {proc.returncode} 用时 {dt / 60:.1f} 分钟  {metric}")
        rows.append({
            "name": name, "script": script, "exit": proc.returncode,
            "gate": gate, "minutes": round(dt / 60, 1),
        })
        if proc.returncode == 2:
            print("\n⚠ 环境/数据错误，中止后续评测（环境修好后再跑一次即可）")
            total_exit = 2
            break
        total_exit = max(total_exit, proc.returncode)

    total_minutes = (time.time() - t_start) / 60
    print("\n" + "=" * 64)
    print("⑥ 一键评测汇总")
    print("=" * 64)
    for row in rows:
        if row.get("skipped"):
            print(f"  ⏭️  {row['name']}: 跳过")
        else:
            mark = {0: "✅", 1: "❌", 2: "⚠️"}[row["exit"]]
            print(f"  {mark} {row['name']}: 退出码 {row['exit']}（{row['minutes']} 分钟）")
    print(f"总退出码 {total_exit}（0=全过，1=有门槛不达标，2=环境错误）总用时 {total_minutes:.1f} 分钟")

    summary = {"stages": rows, "total_exit": total_exit, "total_minutes": round(total_minutes, 1)}
    out = BACKEND / "scripts" / "eval_data" / "eval_all_report.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"汇总报告已写入 {out}")
    return total_exit


if __name__ == "__main__":
    sys.exit(main())

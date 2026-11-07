"""⑨ 用量汇总脚本：从 AI 服务日志解析 usage 行，按天/用途汇总 token 与成本

日志里的两种 usage 行（app/services/chat.py 的 UsageAcc 打的，格式即协议）：

    usage 调用 用途=工具轮1 prompt=8123 completion=234      ← 每次 LLM 调用一行
    usage 汇总 prompt=18234 completion=1102 calls=3 rounds=1 hits=5   ← 每次会话一行

用法：python scripts/usage_stats.py <日志文件...>（支持通配符，可传多个/日志轮转）

只认这两个行式，别的行一律忽略；日期取行首 asctime（ai_main.py 的日志格式
带 %Y-%m-%d 时间戳）。不做 dashboard/告警——测量归测量，系统是产品化。
"""
import glob
import re
import sys
from collections import defaultdict

# DeepSeek 官方价（https://api-docs.deepseek.com/quick_start/pricing，
# 2026-08 起 deepseek-chat 是 deepseek-v4-flash 的别名）：非高峰价，
# 高峰（工作日 09:00-12:00 / 14:00-18:00 北京时间）翻倍——本脚本按
# 非高峰估算。价格调整时改这里即可。
PRICE_PROMPT_PER_1M = 0.22      # 美元 / 1M input tokens
PRICE_COMPLETION_PER_1M = 0.66  # 美元 / 1M output tokens

DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) ")
USAGE_RE = re.compile(r"usage (调用|汇总) ")
KV_RE = re.compile(r"(\w+)=(\S+)")


def parse_files(paths: list[str]) -> tuple[dict, dict]:
    """返回 (按天×用途的调用明细, 按天的会话汇总)。

    调用明细: day -> purpose -> {calls, prompt, completion}
    会话汇总: day -> {sessions, prompt, completion, rounds, hits}
    """
    calls: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    sessions: dict = defaultdict(lambda: defaultdict(int))
    for pattern in paths:
        matched = glob.glob(pattern) or [pattern]
        for path in matched:
            try:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()
            except OSError:
                print(f"  跳过（打不开）: {path}")
                continue
            print(f"  已读 {path}: {len(lines)} 行")
            for line in lines:
                m = USAGE_RE.search(line)
                if not m:
                    continue
                date = (DATE_RE.match(line).group(1)
                        if DATE_RE.match(line) else "??-??-??")
                kv = dict(KV_RE.findall(line[m.start():]))
                prompt = int(kv.get("prompt", 0))
                completion = int(kv.get("completion", 0))
                if m.group(1) == "调用":
                    purpose = kv.get("用途", "未知")
                    bucket = calls[date][purpose]
                    bucket["calls"] += 1
                    bucket["prompt"] += prompt
                    bucket["completion"] += completion
                else:  # 汇总
                    s = sessions[date]
                    s["sessions"] += 1
                    s["prompt"] += prompt
                    s["completion"] += completion
                    s["rounds"] += int(kv.get("rounds", 0))
                    s["hits"] += int(kv.get("hits", 0))
    return calls, sessions


def cost_usd(prompt: int, completion: int) -> float:
    return prompt / 1e6 * PRICE_PROMPT_PER_1M + completion / 1e6 * PRICE_COMPLETION_PER_1M


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    calls, sessions = parse_files(sys.argv[1:])
    if not sessions:
        print("\n没解析到任何 usage 行（日志里还没有对话记录，或传的不是 AI 服务日志）")
        return
    total_cost = 0.0
    for day in sorted(sessions):
        s = sessions[day]
        c = cost_usd(s["prompt"], s["completion"])
        total_cost += c
        avg_p = s["prompt"] // max(s["sessions"], 1)
        avg_c = s["completion"] // max(s["sessions"], 1)
        print(f"\n== {day} == 会话 {s['sessions']} 次 | "
              f"prompt {s['prompt']:,} / completion {s['completion']:,} tokens | "
              f"≈${c:.4f}")
        print(f"   平均每会话 {avg_p:,} / {avg_c:,} tokens | "
              f"工具轮共 {s['rounds']} | 检索命中共 {s['hits']}")
        print(f"   按用途（调用明细）:")
        for purpose in sorted(calls.get(day, {})):
            b = calls[day][purpose]
            print(f"     {purpose:8s} 调用 {b['calls']:3d} 次 | "
                  f"prompt {b['prompt']:>8,} / completion {b['completion']:>8,}")
    print(f"\n合计 ≈${total_cost:.4f}（按非高峰价估算，高峰时段约翻倍）")


if __name__ == "__main__":
    main()

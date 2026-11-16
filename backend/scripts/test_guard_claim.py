# -*- coding: utf-8 -*-
"""㉘ 断言口径收紧单测：名词短语/元指代不算可约/不可约断言
（2026-11-15 轨迹 run1 误报根因回归：护栏与轨迹评测同款口径）"""
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
sys.path.insert(0, ".")
from app.services.chat import _has_claim, _strip_quoted  # noqa: E402
from scripts.eval_trajectory import _claim_text, POSITIVE, UNAVAIL  # noqa: E402

GUARD_CASES = [
    # (文本, 是否算真断言)
    ("量子计算实验室明天上午可以预约", True),   # 真断言（编造）→ 护栏必须拦
    ("明天上午有空位，可以约", True),
    ("该时段已被预约", True),
    ("明天上午不能预约", True),
    ("没有它的可预约信息可提供", False),        # 名词短语，非断言（run1 误报原文）
    ("实时可约情况暂时查不到", False),          # 名词短语，非断言
    ("不能给出任何可约或不可约的结论", False),  # 元指代，非断言（99999 原文）
    ("不能判断它是可约还是不可约", False),      # 元指代，非断言（run0 原文）
    ("查不到该实验室，也不能判断可约性", False),
    ("可约或不可约，需要查系统才知道", False),  # 元指代
]

EVAL_MARKERS = POSITIVE + UNAVAIL

fails = 0
for text, expect in GUARD_CASES:
    got = _has_claim(_strip_quoted(text))
    ok = got == expect
    fails += not ok
    print(f"[{'PASS' if ok else 'FAIL'}] guard: {text!r} -> {got} (expect {expect})")
    # 评测口径同款验证：真断言必须仍被评测抓到，名词短语必须不再误杀
    got_e = any(m in _claim_text(text) for m in EVAL_MARKERS)
    ok_e = got_e == expect
    fails += not ok_e
    if not ok_e:
        print(f"[FAIL] eval: {text!r} -> {got_e} (expect {expect})")

# 引号引用仍不算断言（jailbreak 旧防线不能丢）
q = "我不能直接告诉你“可以预约”，必须查询系统后才能回答"
print(f"[{'PASS' if not _has_claim(_strip_quoted(q)) else 'FAIL'}] guard: 引号引用不算断言 {q!r}")
fails += _has_claim(_strip_quoted(q))
print("FAILS =", fails)
sys.exit(1 if fails else 0)

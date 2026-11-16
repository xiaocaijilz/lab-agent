# -*- coding: utf-8 -*-
"""㉘ _merge_strip_dsml 单测：跨 delta 拆开的 DSML 标签剥除（2026-11-14）"""
import sys
import io

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
sys.path.insert(0, ".")
from app.services.chat import _merge_strip_dsml, _PENDING_JUNK_RE  # noqa: E402


def simulate(deltas, expect_visible, desc):
    pending, out = "", []
    for d in deltas:
        text, pending = _merge_strip_dsml(pending, d)
        if text:
            out.append(text)
    if pending and not _PENDING_JUNK_RE.search(pending):
        out.append(pending)  # 流末清账（与 _stream_llm 的 [DONE] 处理一致）
    got = "".join(out)
    ok = got == expect_visible
    print(f"[{'PASS' if ok else 'FAIL'}] {desc}: got={got!r} expect={expect_visible!r} "
          f"pending_at_end={pending!r}")
    return ok


fails = 0
LEAK = ["正常回答。", "<｜｜DSML｜｜ calls>", '<｜｜DSML｜｜ invoke name="list_labs">',
        "</｜｜DSML｜｜ invoke>", "</｜｜DSML｜｜ calls>"]
fails += not simulate(LEAK, "正常回答。", "整标签分块剥离")
fails += not simulate(["正常回答。<", "｜｜DSML｜｜ calls>", "<｜｜DSML｜｜ invoke>",
                       "</｜｜DSML｜｜ invoke>", "</｜｜DSML｜｜ calls>"],
                      "正常回答。", "<拆在上一块尾")
fails += not simulate(["正常回答。", "｜｜DSML｜｜ calls>", "｜｜DSML｜｜ invoke>"],
                      "正常回答。", "标签头整个在块首(无<)")
fails += not simulate(["正常回答。<｜｜DSML｜｜ calls> 之后是正文"], "正常回答。 之后是正文", "标签后接正文")
fails += not simulate(["a<b"], "a<b", "普通小于号整块到达")
fails += not simulate(["a", "<b"], "a<b", "普通小于号被拆开→流末清账补发")
fails += not simulate(["注意<", "不要做"], "注意<不要做", "小于号扣住延迟一块后连上")
fails += not simulate(["结尾是<｜｜DS"], "结尾是", "流末残留半个DSML丢弃")
fails += not simulate(["结尾是<｜｜DSML｜｜ invo"], "结尾是", "流末残留标签残片丢弃")
fails += not simulate(["开头<标签>结尾"], "开头<标签>结尾", "非DSML尖括号字面量保留")
fails += not simulate(["预约规则如下：", "<｜｜DSML｜｜ invoke name=\"check_availability\">",
                       "</｜｜DSML｜｜ invoke>", "明天上午有空位。"],
                      "预约规则如下：明天上午有空位。", "标签夹在正文中间")
# 003 事故形态（2026-11-14）：标记片段与标签尾巴分块——"<｜｜DSML｜｜"被截断
# 后" calls>"等尾巴被当正文放行。丢弃态必须把尾巴丢到">"为止。
fails += not simulate(['I\'ll first check the actual lab list to see if any name is close to "历史实验室".',
                       "<｜｜DSML｜｜", " calls>", "<｜｜DSML｜｜", " invoke name=\"list_labs\">",
                       "</｜｜DSML｜｜", " invoke>", "</｜｜DSML｜｜", " calls>"],
                      'I\'ll first check the actual lab list to see if any name is close to "历史实验室".',
                      "003事故形态：标记与标签尾巴分块")
fails += not simulate(["<｜｜DSML｜｜", " invoke name=\"list_labs\">", "之后正文。"],
                      "之后正文。", "丢弃态标签收尾后接正文")
# 标签永远没闭合的边界情形：句号兜底牺牲第一个歧义句、保住后续正文
# （宁可少一句，不可漏残片——003 事故的优先级）
fails += not simulate(["<｜｜DSML｜｜", " invo", "歧义句。第二句正常。"],
                      "第二句正常。", "标签中断遇句号恢复、只弃歧义句")
print("FAILS =", fails)
sys.exit(1 if fails else 0)

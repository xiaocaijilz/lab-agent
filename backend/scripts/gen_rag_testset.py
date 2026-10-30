"""RAG 检索评测黄金测试集生成器（⑤ 阶段）

从数据库读真实实验室/设备数据，按确定性模板批量生成「问题 → 应命中的
知识文档 id」标注对，写 eval_data/rag_testset.json。文档 id 方案是确定性的
（labs_{id}/hours_{id}/equip_{id}/safety_{id}/overview/rules/guide），
所以标注可靠；换种子数据后 id 会跟着变，跑 --verify 校验测试集是否过期。

用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/gen_rag_testset.py
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/gen_rag_testset.py --force   # 覆盖重生成
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/gen_rag_testset.py --verify  # 校验现有测试集

策略：
  - 自动生成：每个实验室/设备按模板出题，期望文档 id 由模板唯一确定；
  - 手工槽位：15 条硬案例（口语化/多意图/反例等）预填真实名称和可确定的
    期望 id，标注"可人工微调"，人工改完即成为正式测试集；
  - 防覆盖：测试集已存在且不带 --force 时，新生成内容写到 *_fresh 文件，
    由人 diff 后决定是否采纳——绝不覆盖人工标注。
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import SessionLocal
from app.knowledge import builders
from app.models import Equipment, Lab

EVAL_DATA_DIR = Path(__file__).resolve().parent / "eval_data"
TESTSET_PATH = EVAL_DATA_DIR / "rag_testset.json"

# 硬案例里的错字：把实验室名中的一个字替换成形近字，考察语义召回的容错
TYPO_MAP = {"验": "睑", "学": "字", "心": "芯"}


def _typo(name: str) -> str | None:
    """把名称里第一个可替换的字换成形近字；没有可替换的字返回 None"""
    for i, ch in enumerate(name):
        if ch in TYPO_MAP:
            return name[:i] + TYPO_MAP[ch] + name[i + 1 :]
    return None


def _build_auto_items(labs: list[Lab], equipment: list[Equipment]) -> list[dict]:
    """确定性模板出题：每个实验室/设备若干条 + 聚合/规则类"""
    items = []
    for lab in labs:
        name = lab.name
        items += [
            {"id": f"auto_hours_{lab.id}", "query": f"{name}开放时间是几点",
             "relevant_doc_ids": [f"hours_{lab.id}"], "category": "hours", "note": "自动生成"},
            {"id": f"auto_hours_close_{lab.id}", "query": f"{name}几点关门",
             "relevant_doc_ids": [f"hours_{lab.id}"], "category": "hours", "note": "自动生成"},
            {"id": f"auto_lab_loc_{lab.id}", "query": f"{name}在哪个位置",
             "relevant_doc_ids": [f"labs_{lab.id}", f"hours_{lab.id}"],
             "category": "lab", "note": "自动生成（概况与开放时间文档都含位置）"},
            {"id": f"auto_lab_cap_{lab.id}", "query": f"{name}能坐多少人",
             "relevant_doc_ids": [f"labs_{lab.id}"], "category": "lab", "note": "自动生成"},
            {"id": f"auto_safety_{lab.id}", "query": f"{name}的安全规范是什么",
             "relevant_doc_ids": [f"safety_{lab.id}"], "category": "safety", "note": "自动生成"},
        ]
    for equip in equipment:
        items.append(
            {"id": f"auto_equip_{equip.id}", "query": f"{equip.name}的使用注意事项",
             "relevant_doc_ids": [f"equip_{equip.id}"], "category": "equip", "note": "自动生成"}
        )
    items += [
        {"id": "auto_overview_count", "query": "一共有几个实验室",
         "relevant_doc_ids": ["overview"], "category": "overview", "note": "自动生成（聚合关键词 boost）"},
        {"id": "auto_overview_list", "query": "学校有哪些实验室",
         "relevant_doc_ids": ["overview"], "category": "overview", "note": "自动生成（聚合关键词 boost）"},
        {"id": "auto_rules_cancel", "query": "预约后能取消吗",
         "relevant_doc_ids": ["rules", "guide"], "category": "rules", "note": "自动生成（人工文档恒追加）"},
        {"id": "auto_rules_flow", "query": "预约流程是什么",
         "relevant_doc_ids": ["guide", "rules"], "category": "rules", "note": "自动生成（人工文档恒追加）"},
    ]
    return items


def _build_hard_slots(labs: list[Lab], equipment: list[Equipment]) -> list[dict]:
    """15 条手工硬案例槽位：预填真实名称与可确定的期望 id，人可微调"""
    if not labs:
        return []
    lab1, lab2 = labs[0], labs[1] if len(labs) > 1 else labs[0]
    lab1_equips = [e for e in equipment if e.lab_id == lab1.id]
    equip1 = lab1_equips[0] if lab1_equips else None
    equip2 = equipment[0] if equipment else None
    typo1 = _typo(lab1.name)

    slots = [
        {"id": "hard_01", "query": f"晚自习去{lab1.name}，几点关门",
         "relevant_doc_ids": [f"hours_{lab1.id}"], "category": "口语化改写", "note": "手工案例"},
        {"id": "hard_02", "query": f"{lab1.name}的开放时间和安全规范",
         "relevant_doc_ids": [f"hours_{lab1.id}", f"safety_{lab1.id}"],
         "category": "多意图", "note": "手工案例"},
        {"id": "hard_03", "query": f"{lab1.name}和{lab2.name}哪个关门晚",
         "relevant_doc_ids": [f"hours_{lab1.id}", f"hours_{lab2.id}"],
         "category": "双实体", "note": "手工案例"},
        {"id": "hard_04", "query": "预约被拒了还能重新约吗",
         "relevant_doc_ids": ["rules", "guide"], "category": "规则细节", "note": "手工案例"},
        {"id": "hard_05", "query": f"{equip1.name}怎么用" if equip1 else "这个设备怎么用",
         "relevant_doc_ids": [f"equip_{equip1.id}"] if equip1 else [],
         "category": "设备别名", "note": "手工案例（名称在标题里）"},
        {"id": "hard_06", "query": "学校有哪些实验场所",
         "relevant_doc_ids": ["overview"], "category": "聚合变体", "note": "手工案例（验证聚合关键词 boost）"},
        {"id": "hard_07", "query": "能不能约今天已经过去的时间",
         "relevant_doc_ids": ["rules"], "category": "规则边界", "note": "手工案例"},
        {"id": "hard_08", "query": f"{typo1}几点开门" if typo1 else f"{lab1.name}几点开门（无错字版）",
         "relevant_doc_ids": [f"hours_{lab1.id}"], "category": "错字容忍", "note": "手工案例（错字可能检索不到，人工裁决）"},
        {"id": "hard_09", "query": f"我明天下午想去{lab1.name}做实验，一般开到几点啊",
         "relevant_doc_ids": [f"hours_{lab1.id}"], "category": "长口语", "note": "手工案例"},
        {"id": "hard_10", "query": f"{lab1.name}今天关门了吗",
         "relevant_doc_ids": [f"hours_{lab1.id}"], "category": "实体+状态", "note": "手工案例（名称触发名字 boost）"},
        {"id": "hard_11", "query": f"预约{lab1.name}需要审核吗",
         "relevant_doc_ids": ["rules", "guide"], "category": "规则+实体干扰", "note": "手工案例（实体名会 boost 实验室文档，属噪声）"},
        {"id": "hard_12", "query": f"使用{equip2.name}要注意什么" if equip2 else "使用设备要注意什么",
         "relevant_doc_ids": ([f"equip_{equip2.id}"] + ([f"safety_{equip2.lab_id}"] if equip2 else [])),
         "category": "设备安全", "note": "手工案例"},
        {"id": "hard_13", "query": f"{lab1.name}最多能进多少人",
         "relevant_doc_ids": [f"labs_{lab1.id}"], "category": "容量口语化", "note": "手工案例"},
        {"id": "hard_14", "query": "食堂几点开门",
         "relevant_doc_ids": [], "category": "negative", "note": "手工反例（知识库外，应无相关文档）"},
        {"id": "hard_15", "query": "图书馆怎么预约",
         "relevant_doc_ids": [], "category": "negative", "note": "手工反例（知识库外，应无相关文档）"},
        # ⑥ 多轮指代：history 模拟前几轮对话，检索前需查询改写才能命中。
        # history 不参与检索（线上检索只用末条消息），只喂给改写器。
        {"id": "hard_16", "query": "它明天几点开门",
         "relevant_doc_ids": [f"hours_{lab1.id}"], "category": "多轮指代",
         "history": [
             {"role": "user", "content": f"{lab1.name}开放时间是几点"},
             {"role": "assistant", "content": f"{lab1.name}每天 08:00-21:00 开放。"},
         ],
         "note": "手工案例（有历史指代，改写后名字 boost 必中）"},
        {"id": "hard_17", "query": "那后天呢",
         "relevant_doc_ids": [f"hours_{lab1.id}"], "category": "多轮指代",
         "history": [
             {"role": "user", "content": f"{lab1.name}明天几点开门"},
             {"role": "assistant", "content": f"{lab1.name}明天 08:00 开门。"},
         ],
         "note": "手工案例（无实体纯指代，改写难度最高）"},
        {"id": "hard_18", "query": "那里能坐多少人",
         "relevant_doc_ids": [f"labs_{lab1.id}"], "category": "多轮指代",
         "history": [
             {"role": "user", "content": f"{lab1.name}在哪个位置"},
             {"role": "assistant", "content": f"{lab1.name}位于实验楼，具体楼层见实验室列表。"},
         ],
         "note": "手工案例（指代地点，期望概况文档）"},
        {"id": "hard_19", "query": "那个规则是什么",
         "relevant_doc_ids": ["rules", "guide"], "category": "多轮指代",
         "note": "手工案例（无历史、指代模糊：不应触发改写，rules/guide 恒追加保证命中）"},
        # 简称/别名：名字 boost 是子串匹配，用户不敲全名就静默失效
        {"id": "hard_20", "query": "计组实验室几点关门",
         "relevant_doc_ids": [f"hours_{lab1.id}"], "category": "简称别名",
         "note": "手工案例（课程俗称'计组'，非全名，boost 子串匹配失效）"},
        {"id": "hard_21", "query": "计算机组成原理几点关门",
         "relevant_doc_ids": [f"hours_{lab1.id}"], "category": "简称别名",
         "note": "手工案例（省略'实验室'后缀，boost 子串匹配失效）"},
        # 最高级聚合：'最X'不在聚合关键词表，总览文档又缺时间/容量数据
        {"id": "hard_22", "query": "哪个实验室关门最晚",
         "relevant_doc_ids": ["overview"], "category": "最高级聚合",
         "note": "手工案例（需总览含各实验室开放时间才能答）"},
        {"id": "hard_23", "query": "容量最大的实验室是哪个",
         "relevant_doc_ids": ["overview"], "category": "最高级聚合",
         "note": "手工案例（需总览含各实验室容量才能答）"},
        # 否定/确认句式：检索应照常命中（生成侧能否答对由 eval_generation 判）
        {"id": "hard_24", "query": f"{lab1.name}周末不开门吗",
         "relevant_doc_ids": [f"hours_{lab1.id}"], "category": "否定句式",
         "note": "手工案例（否定疑问，语义向量对否定不敏感）"},
        {"id": "hard_25", "query": f"晚上十点{lab1.name}还开门吗",
         "relevant_doc_ids": [f"hours_{lab1.id}"], "category": "否定句式",
         "note": "手工案例（时间边界+确认句式）"},
    ]
    return slots


def _build_testset() -> dict:
    db = SessionLocal()
    try:
        labs = db.query(Lab).all()
        equipment = db.query(Equipment).all()
    finally:
        db.close()
    docs = builders.build_all_docs(labs, equipment)
    valid_ids = {d.id for d in docs}
    items = _build_auto_items(labs, equipment) + _build_hard_slots(labs, equipment)
    # 防御：预填的期望 id 必须在活库文档里存在（不存在的置空并标注）
    for item in items:
        bad = [i for i in item["relevant_doc_ids"] if i not in valid_ids]
        if bad:
            item["relevant_doc_ids"] = [i for i in item["relevant_doc_ids"] if i not in bad]
            item["note"] += f"（生成时剔除不存在 id：{bad}）"
    return {
        "meta": {
            "doc_scheme": builders.SCHEMA_VERSION,
            "top_k": 5,
            "generated_by": "scripts/gen_rag_testset.py",
            "generated_at": date.today().isoformat(),
            "item_count": len(items),
            "note": "硬案例（hard_*/手工反例）可人工微调 relevant_doc_ids 后提交",
        },
        "items": items,
    }


def cmd_verify() -> int:
    """校验现有测试集：期望 doc id 必须存在于活库渲染出的文档里"""
    if not TESTSET_PATH.is_file():
        print(f"FAIL 测试集不存在：{TESTSET_PATH}（先跑 gen_rag_testset.py）")
        return 1
    data = json.loads(TESTSET_PATH.read_text(encoding="utf-8"))
    db = SessionLocal()
    try:
        labs = db.query(Lab).all()
        equipment = db.query(Equipment).all()
    finally:
        db.close()
    valid_ids = {d.id for d in builders.build_all_docs(labs, equipment)}
    ok = True
    for item in data["items"]:
        missing = [i for i in item["relevant_doc_ids"] if i not in valid_ids]
        if not item["query"].strip():
            print(f"FAIL {item['id']}：query 为空")
            ok = False
        if missing:
            print(f"FAIL {item['id']}：期望文档 id 不在活库：{missing}")
            ok = False
    print(f"VERIFY {'通过' if ok else '失败'}：{len(data['items'])} 条，"
          f"活库文档 {len(valid_ids)} 份")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="生成/校验 RAG 评测黄金测试集")
    ap.add_argument("--force", action="store_true", help="覆盖现有测试集（默认防覆盖）")
    ap.add_argument("--verify", action="store_true", help="校验现有测试集是否与活库一致")
    args = ap.parse_args()
    if args.verify:
        return cmd_verify()

    data = _build_testset()
    EVAL_DATA_DIR.mkdir(parents=True, exist_ok=True)
    if TESTSET_PATH.is_file() and not args.force:
        out = TESTSET_PATH.with_name("rag_testset_fresh.json")
        out.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"测试集已存在，新生成内容写入 {out.name}（人工 diff 后决定是否采纳）。")
        print("确认要覆盖的话用 --force。")
        return 0
    TESTSET_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"已生成测试集：{TESTSET_PATH}（{data['meta']['item_count']} 条）")
    print("提示：硬案例可人工微调后提交；之后用 --verify 校验是否与活库一致。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

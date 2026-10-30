"""知识文档构建：把数据库里的真实数据渲染成 markdown 文档

RAG 的"文档"分两类：
    生成文档（generated/）—— 从 MySQL 的 lab / equipment 表实时渲染，
        每份一个 md 文件落盘，人类可以直接打开检查内容对不对；
    人工文档（manual/）—— 预约规则、预约流程指南等与代码逻辑绑定的说明，
        手写维护，文件头有注释和代码互相指引（见 manual/ 目录）。

为什么"安全规范"直接聚合设备的 description 而不是做 NLP 分类？
    种子数据里设备的 description 本来就写的是使用/安全注意（"禁止运行
    挖矿程序"、"必须在指导教师陪同下使用"），按实验室聚合原样引用即可
    保证 RAG 能检索到这些真实要求，比让模型分类更可靠、零成本。
"""

import logging
import re
from dataclasses import dataclass

from app.config import KNOWLEDGE_DIR
from app.models import Equipment, Lab

logger = logging.getLogger(__name__)

# 文档结构版本：生成格式变了就 bump 一下，指纹跟着变，触发全量重建
SCHEMA_VERSION = "v6"

MANUAL_DIR = KNOWLEDGE_DIR / "manual"
GENERATED_DIR = KNOWLEDGE_DIR / "generated"

# 通用安全守则模板：每个实验室的安全规范 = 本模板 + 该实验室设备的注意事项聚合
SAFETY_BOILERPLATE = """进入实验室请遵守以下通用安全守则：
- 听从指导教师和实验室管理人员的安排，不擅自操作不了解的设备。
- 严禁在实验室内饮食、吸烟或使用明火。
- 发现设备异常、异味、异响时立即停止使用并报告管理人员。
- 离开实验室前关闭设备电源、整理台面、带走个人物品。
- 发生紧急情况时按应急预案撤离，并第一时间报告。"""

# 人工文档文件名 → Chroma 稳定 id 的映射：没列到的文件退化成 manual_<文件名>
MANUAL_IDS = {"预约规则": "rules", "预约流程指南": "guide", "设备通用操作流程": "equip_guide"}


@dataclass
class KnowledgeDoc:
    """一条知识文档：一个 doc = Chroma 里的一个 chunk

    语料很小（每份 100~400 字），一条文档不再二次切分；
    id 是 Chroma 里的唯一标识，必须跨次重建保持稳定（不然会残留旧条目）。
    """

    id: str
    title: str   # 文档标题（对应 md 的 # 一级标题），检索命中后展示给大模型
    body: str    # 文档正文
    source: str  # "generated"（数据库生成）或 "manual"（人工维护）


def _lab_status_text(status: int) -> str:
    return "开放" if status == 1 else "停用（不可预约）"


def _equip_status_text(status: int) -> str:
    return "正常" if status == 1 else "停用（不可借）"


def build_lab_docs(labs: list[Lab]) -> list[KnowledgeDoc]:
    """实验室概况：每实验室一份（名称/位置/容量/简介/开放时间/状态）"""
    docs = []
    for lab in labs:
        lines = [
            f"- 位置：{lab.location}",
            f"- 容纳人数：{lab.capacity} 人",
            f"- 开放时间：{lab.open_time} - {lab.close_time}",
        ]
        if lab.description:
            lines.append(f"- 简介：{lab.description}")
        lines.append(f"- 状态：{_lab_status_text(lab.status)}")
        docs.append(
            KnowledgeDoc(
                id=f"labs_{lab.id}",
                title=f"实验室概况：{lab.name}",
                body="\n".join(lines),
                source="generated",
            )
        )
    return docs


def build_overview_doc(labs: list[Lab]) -> KnowledgeDoc:
    """实验室总览：全量清单一条文档

    为什么需要它？概况/时间/安全都是"每实验室一条"的粒度，任何单条
    都不含全量清单；而向量召回只给 top-5，"一共有几个实验室/有哪些
    实验室"这类聚合问题召回再多条也拼不出完整列表。一条总览文档
    （含"共 N 个"+ 每个名称各出现一次）让聚合问题一次召回就能答对。

    每行还带上开放时间与容纳人数：最高级聚合问题（"哪个实验室关门
    最晚/容量最大"）同样需要跨实验室比较，单条召回拼不出来，数据
    放在总览里这类问题一次召回就能答。
    """
    lines = [f"- 共 {len(labs)} 个实验室："]
    for lab in labs:
        lines.append(
            f"- {lab.name}（{lab.location}，每天 {lab.open_time} 开门、"
            f"{lab.close_time} 关门，容纳 {lab.capacity} 人）— {_lab_status_text(lab.status)}"
        )
    return KnowledgeDoc(
        id="overview",
        title="实验室总览",
        body="\n".join(lines),
        source="generated",
    )


def build_hours_docs(labs: list[Lab]) -> list[KnowledgeDoc]:
    """开放时间：每实验室一份

    实验室名写在标题里（标题参与向量化，见 store.rebuild），正文补上
    "开门/关门"和"开放时间"两种说法：用户口语常问"几点关门"，正文里
    没有"关门"这个词的话，语义召回的命中率会明显变差。
    """
    docs = []
    for lab in labs:
        docs.append(
            KnowledgeDoc(
                id=f"hours_{lab.id}",
                title=f"{lab.name} 开放时间",
                body="\n".join(
                    [
                        f"- 开放时间：{lab.open_time} - {lab.close_time}（每天 {lab.open_time} 开门，{lab.close_time} 关门）",
                        f"- 位置：{lab.location}",
                        f"- 状态：{_lab_status_text(lab.status)}",
                    ]
                ),
                source="generated",
            )
        )
    return docs


def build_equip_docs(equipment: list[Equipment], lab_map: dict[int, Lab]) -> list[KnowledgeDoc]:
    """设备使用：每设备一份（规格/数量/使用须知/所属实验室）"""
    docs = []
    for equip in equipment:
        lab = lab_map.get(equip.lab_id)
        lines = []
        if lab:
            lines.append(f"- 所属实验室：{lab.name}（{lab.location}）")
        lines.append(f"- 规格型号：{equip.spec}")
        quantity_text = f"{equip.quantity} 台"
        if equip.quantity == 0:
            quantity_text += "（暂无库存）"
        lines.append(f"- 数量：{quantity_text}")
        lines.append(
            f"- 使用说明与注意事项：{equip.description}"
            if equip.description
            else "- 使用说明与注意事项：暂无说明"
        )
        lines.append(f"- 状态：{_equip_status_text(equip.status)}")
        title = f"设备使用：{equip.name}"
        if lab:
            title += f"（所属实验室：{lab.name}）"
        docs.append(
            KnowledgeDoc(
                id=f"equip_{equip.id}",
                title=title,
                body="\n".join(lines),
                source="generated",
            )
        )
    return docs


def build_safety_docs(equipment: list[Equipment], lab_map: dict[int, Lab]) -> list[KnowledgeDoc]:
    """安全规范：每实验室一份 = 通用守则模板 + 该实验室全部设备的注意事项原文

    按 lab_id 聚合：设备的 description 在种子里本来就写着安全/使用注意
    （"禁止运行挖矿程序"、"急停按钮随时可用"），原样聚合进安全规范文档，
    保证"安全规范"类问题检索到的都是数据库里的真实要求。
    """
    grouped: dict[int, list[Equipment]] = {}
    for equip in equipment:
        grouped.setdefault(equip.lab_id, []).append(equip)

    docs = []
    for lab_id, lab in lab_map.items():
        lines = [SAFETY_BOILERPLATE]
        items = grouped.get(lab_id, [])
        if items:
            lines.append("本实验室设备注意事项：")
            for equip in items:
                lines.append(f"- {equip.name}：{equip.description or '暂无说明'}")
        docs.append(
            KnowledgeDoc(
                id=f"safety_{lab.id}",
                title=f"安全规范：{lab.name}",
                body="\n".join(lines),
                source="generated",
            )
        )
    return docs


def load_manual_docs() -> list[KnowledgeDoc]:
    """加载人工维护的文档：第一行 "# 标题" 当 title，其余全文当 body

    HTML 注释（<!-- -->）会整段剔除——它们是给维护者看的"和代码互相指引"
    的说明，不是给大模型的知识内容。文件缺失/损坏只记日志，不影响生成文档。
    """
    docs = []
    if not MANUAL_DIR.is_dir():
        logger.warning("RAG: 人工文档目录不存在：%s", MANUAL_DIR)
        return docs
    for path in sorted(MANUAL_DIR.glob("*.md")):
        try:
            text = re.sub(
                r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.DOTALL
            ).strip()
        except Exception:
            logger.exception("RAG: 人工文档读取失败：%s", path)
            continue
        if not text:
            continue
        lines = text.splitlines()
        if lines[0].startswith("# "):
            title = lines[0][2:].strip()
            body = "\n".join(lines[1:]).strip()
        else:
            title = path.stem
            body = text
        docs.append(
            KnowledgeDoc(
                id=MANUAL_IDS.get(path.stem, f"manual_{path.stem}"),
                title=title,
                body=body,
                source="manual",
            )
        )
    return docs


def write_generated_docs(docs: list[KnowledgeDoc]) -> None:
    """把生成文档落盘到 generated/（每份一个 md），方便人工检查内容是否正确

    总是整体重写（先清后写）：数据库里删掉的实验室/设备，对应的旧 md 不能残留。
    """
    GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    for old in GENERATED_DIR.glob("*.md"):
        old.unlink()
    for doc in docs:
        if doc.source != "generated":
            continue
        (GENERATED_DIR / f"{doc.id}.md").write_text(
            f"# {doc.title}\n\n{doc.body}\n", encoding="utf-8"
        )


def build_all_docs(labs: list[Lab], equipment: list[Equipment]) -> list[KnowledgeDoc]:
    """生成文档 + 人工文档合并成一份清单，是同步流程（sync.py）的唯一切入点"""
    lab_map = {lab.id: lab for lab in labs}
    docs = []
    docs.append(build_overview_doc(labs))
    docs += build_lab_docs(labs)
    docs += build_hours_docs(labs)
    docs += build_equip_docs(equipment, lab_map)
    docs += build_safety_docs(equipment, lab_map)
    docs += load_manual_docs()
    return docs

"""向量存储与检索：Chroma（嵌入式模式）+ 本地 bge 中文向量模型

关键设计——所有重库都在函数里懒加载（不写在模块顶部 import）：
  1. torch / chromadb import 就要几秒，顶部 import 会拖慢 ai_main 启动；
  2. 这两个库没装（换台机器没跑 pip install）时服务也要能正常起，
     /api/chat 退化成纯 LLM 模式；
  3. huggingface_hub 在 import 时就读取 HF_ENDPOINT 环境变量，必须先等
     config.py 把 .env 加载完再 import 它，否则镜像配置不生效。
"""

import logging
import re
import threading

from app.config import CHROMA_DIR, EMBEDDING_MODEL

logger = logging.getLogger(__name__)

# 检索侧指令前缀：bge-v1.5 官方推荐用法——query 侧加前缀，文档侧不加
QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："

# 懒加载单例：None = 还没初始化成功。初始化失败不记忆（下次同步再试），
# 因为模型可能只是还没下载完，十分钟后再试就好了
_client = None
_collection = None
_model = None

# 首次初始化互斥锁（⑧ 排查 RAG 抖动时发现）：sync 线程的 warm_up() 和首个
# chat 请求的 retrieve() 会并发调 _ensure_init——chromadb rust 绑定的懒初始化
# 不是线程安全的，两个线程同时首次建客户端必有一个拿到
# "RustBindingsAPI object has no attribute 'bindings'"（已双线程复现，
# 与线上日志逐字一致）。双重检查锁：锁外先快查已初始化的情况（99.9% 的
# 调用路径），只有首次/失败重试才进临界区。
_init_lock = threading.Lock()

# 人工维护的文档（预约规则/流程指南）：检索时无条件附带，保证规则类问题必中
_manual_docs: list[tuple[str, str]] = []

# 全部文档的内存缓存（id → (title, body)）与实验室名单。
# 语料只有几十条，直接放内存；实验室名单从开放时间文档标题（"{名称} 开放时间"）
# 里提取，给"实验室全名精确命中兜底"用——见 retrieve()
_all_docs: dict[str, tuple[str, str]] = {}
_lab_names: list[str] = []
# 名称匹配模式（模式串, 实验室全名）：全名 + 去"实验室"后缀的简称 + 手工别名。
# 用户只敲"计组"或省掉"实验室"后缀时，全名子串匹配静默失效（向量召回
# 实测只是险进 top-5），这些模式给名字 boost 补充精确信号。
_lab_patterns: list[tuple[str, str]] = []

# 实验室简称别名表：别名 → 全名里含有的词（对应实验室不存在时不生效）。
# 课程俗称（"计组"）是向量模型学不来的，只能手工维护。
LAB_ALIASES = {"计组": "计算机组成原理"}


def _ensure_init() -> bool:
    """懒初始化 Chroma 客户端 + 向量模型，成功返回 True

    必须在函数里 import：见文件头注释。SentenceTransformer 首次创建会触发
    模型下载（约 95MB，走 HF_ENDPOINT 镜像），所以本函数只能在后台线程调。
    """
    global _client, _collection, _model
    if _model is not None and _collection is not None:
        return True
    # 双重检查锁：两个调用方（sync 线程 warm_up / 请求线程 retrieve）会并发
    # 首次初始化，锁内再查一次防止第二个线程重复建客户端/模型
    with _init_lock:
        if _model is not None and _collection is not None:
            return True
        try:
            import chromadb
            from sentence_transformers import SentenceTransformer

            client = chromadb.PersistentClient(path=str(CHROMA_DIR))
            collection = client.get_or_create_collection(
                "lab_kb", metadata={"hnsw:space": "cosine"}
            )
            logger.info("RAG: 正在加载向量模型 %s（首次会先下载）…", EMBEDDING_MODEL)
            model = SentenceTransformer(EMBEDDING_MODEL, device="cpu")
        except Exception as exc:
            logger.warning("RAG: 初始化失败（%s），聊天降级为纯 LLM 模式", exc)
            return False
        _client, _collection, _model = client, collection, model
        return True


def warm_up() -> None:
    """把模型加载好（在后台同步线程里调用），让用户的第一个提问不付模型加载的几秒成本"""
    _ensure_init()


def refresh_cache(docs: list) -> None:
    """刷新内存缓存（文档全文 + 实验室名单 + 人工文档）：检索兜底用，每次同步都调

    独立于 rebuild()：重建只在内容变化时发生，但缓存必须在每轮同步后
    都刷新，否则重启后"跳过重建"的那一次名字兜底会失效。人工文档名单
    也在这里刷——rebuild() 跳过时（指纹没变）恒追加保证不能跟着失效。
    """
    global _all_docs, _lab_names, _lab_patterns, _manual_docs
    _all_docs = {d.id: (d.title, d.body) for d in docs}
    _lab_names = [
        d.title.removesuffix(" 开放时间") for d in docs if d.id.startswith("hours_")
    ]
    _lab_patterns = []
    for name in _lab_names:
        _lab_patterns.append((name, name))
        stem = name.removesuffix("实验室")
        if stem and stem != name:
            _lab_patterns.append((stem, name))
        for alias, stem_key in LAB_ALIASES.items():
            if stem_key in name:
                _lab_patterns.append((alias, name))
    _manual_docs = [(d.title, d.body) for d in docs if d.source == "manual"]


def rebuild(docs: list) -> bool:
    """全量重建索引：嵌入所有文档 + upsert + 删掉已消失的条目

    docs：builders 产出的全部文档（生成 + 人工）。失败返回 False，由调用方
    决定沿用旧索引。embeddings 显式传入，Chroma 自带的默认 ONNX 嵌入函数
    （英文小模型，中文效果差）永远不会被触发。

    向量化文本 = 标题 + 正文：标题必须参与嵌入，否则只在标题里出现的词
    （"实验室总览"、"设备使用"这类）永远检索不到——实测问"实验室总览"
    时总览文档进不了 top-5，就是只嵌正文导致的。Chroma 里存的 documents
    仍是纯正文（标题走 metadata 单独展示，chat.py 会拼【标题】）。
    """
    global _manual_docs
    if not _ensure_init():
        return False
    try:
        ids = [d.id for d in docs]
        embeddings = _model.encode(
            [f"{d.title}\n{d.body}" for d in docs], normalize_embeddings=True
        ).tolist()
        metadatas = [{"title": d.title, "source": d.source} for d in docs]
        existing = set(_collection.get()["ids"])
        _collection.upsert(
            ids=ids,
            documents=[d.body for d in docs],
            embeddings=embeddings,
            metadatas=metadatas,
        )
        stale = existing - set(ids)
        if stale:
            _collection.delete(ids=list(stale))
        _manual_docs = [(d.title, d.body) for d in docs if d.source == "manual"]
        return True
    except Exception:
        logger.exception("RAG: 索引重建失败")
        return False


def retrieve(query: str, top_k: int) -> list[tuple[str, str]]:
    """按语义检索最相关的文档，返回 [(title, body), ...]

    人工文档（预约规则/流程指南）无条件附带（去重后排在末尾）——它们体量小
    且稳定，规则类问题必须保证命中。任何失败都返回 []，让调用方
    （services/chat.py）降级为纯 LLM 模式。
    """
    try:
        if not _ensure_init():
            return []
        # 内存缓存守卫（2026-11-24，代码级根治第三次踩坑）：独立脚本/新进程
        # 直接调 retrieve 时 _all_docs 为空——boost（名字/聚合/人工文档）全部
        # 静默失效，检索名单残缺，评测上下文失真（三次误判"检索漏召回"都源于
        # 此）。空缓存时自动从 DB 重建，脚本不再依赖"记得先 refresh_cache"。
        if not _all_docs:
            try:
                from app.database import SessionLocal
                from app.knowledge import builders
                from app.models import Lab, Equipment
                with SessionLocal() as _s:
                    refresh_cache(builders.build_all_docs(_s.query(Lab).all(),
                                                          _s.query(Equipment).all()))
            except Exception:  # noqa: BLE001
                pass  # 守卫失败不影响向量检索主路径（无 boost 兜底）
        total = _collection.count()
        if total == 0:
            return []
        query_embedding = _model.encode(
            [QUERY_INSTRUCTION + query], normalize_embeddings=True
        ).tolist()
        result = _collection.query(
            query_embeddings=query_embedding, n_results=min(top_k, total)
        )
        documents = result["documents"][0]
        metadatas = result["metadatas"][0]
        hits = [
            ((metadatas[i] or {}).get("title", ""), documents[i])
            for i in range(len(documents))
        ]
        # 兜底：问题里出现实验室名（全名/简称/别名）→ 把该实验室的文档补进结果。
        # 向量召回对"XX实验室几点关门"这类短实体问句不够稳（实测会把
        # 别的实验室概况排到前面），而名字字符串匹配是零成本的精确信号，
        # 补上能保证实体类问题必中。开放时间/概况优先，最多补 4 条防上下文过长。
        boosted: list[tuple[int, str, str]] = []
        for pattern, name in _lab_patterns:
            if pattern and pattern in query:
                for doc_id, (title, body) in _all_docs.items():
                    if name not in title:
                        continue
                    if any(h[0] == title for h in hits) or any(b[1] == title for b in boosted):
                        continue
                    priority = (
                        0 if doc_id.startswith("hours_")
                        else 1 if doc_id.startswith("labs_")
                        else 2
                    )
                    boosted.append((priority, title, body))
        boosted.sort(key=lambda item: (item[0], item[1]))
        hits += [(title, body) for _, title, body in boosted[:4]]
        # 兜底：聚合类问题（"有几个/有哪些实验室"）→ 补总览文档。
        # 语义 top-5 对聚合问题给的是"最相关的 5 条"而不是清单，只靠
        # 召回永远拼不出全量；总览文档含"共 N 个"和全部名称（每行还带
        # 开放时间与容量），关键词触发后直接补上，数量/列表/最高级
        # （"哪个实验室关门最晚"）类问题必中。"最"单独成词是因为
        # 形容词枚举不完，总览文档对任何最高级问题都是正收益的上下文。
        overview = _all_docs.get("overview")
        if overview and any(
            kw in query
            for kw in ("几个", "多少", "哪些", "所有", "全部", "一共", "共有", "有哪些", "总览", "最")
        ):
            if not any(h[0] == overview[0] for h in hits):
                hits.append(overview)
        # 兜底：具体容量数字反查（"容量 36 人的实验室是哪个 / 能坐 36 人的"）。
        # 向量嵌入对数字几乎无语义——实测"容量为36人的实验室是哪个"召回
        # 把 35 人的人工智能实验室排第一，36 人的物联网综合实验室不进 top-8，
        # 线上模型上下文里没有答案只好编造"通信工程实验室"（2026-11-11）。
        # 数字是零成本的精确信号：文档里"容纳 {n} 人 / 容纳人数：{n} 人"
        # 原文命中即补（概况 + 总览都含这两句话式）。
        for num_pat in (r"(\d+)\s*人", r"容量\s*(\d+)", r"能坐\s*(\d+)", r"容纳\s*(\d+)"):
            m = re.search(num_pat, query)
            if not m:
                continue
            num = m.group(1)
            for doc_id, (title, body) in _all_docs.items():
                if doc_id != "overview" and not doc_id.startswith("labs_"):
                    continue
                if f"容纳 {num} 人" in body or f"容纳人数：{num} 人" in body:
                    if not any(h[0] == title for h in hits):
                        hits.append((title, body))
            break
        # 人工文档常驻：可能已被检索命中过，按标题去重后再追加
        for title, body in _manual_docs:
            if not any(h[0] == title for h in hits):
                hits.append((title, body))
        return hits
    except Exception:
        logger.exception("RAG: 检索失败")
        return []

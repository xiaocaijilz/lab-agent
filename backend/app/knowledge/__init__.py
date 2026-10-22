"""知识库（RAG）包：文档构建 → 向量化入库 → 检索 → 后台同步

分工：
    builders.py  把数据库里的真实数据渲染成 markdown 文档（人工文档也在这里加载）
    store.py     Chroma 向量库 + 本地 bge 中文向量模型，负责嵌入和检索
    sync.py      后台定时对比内容指纹，数据变了才重建索引（失败一律降级不抛出）

对外的入口只有两个：services/chat.py 调 retrieve() 拿资料拼提示词，
ai_main.py 的 lifespan 起 sync_loop() 后台同步。其余都是内部实现。
"""

from app.knowledge.store import retrieve, warm_up
from app.knowledge.sync import run_sync, sync_loop

__all__ = ["retrieve", "warm_up", "run_sync", "sync_loop"]

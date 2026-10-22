"""知识库同步：后台定时把数据库内容渲染成文档，变了才重建向量索引

为什么用"内容指纹"而不是 update_time 判断数据有没有变？
    update_time 依赖两端代码自觉维护（Java 的批量过期更新就刻意不刷它），
    不可靠；直接对渲染后的文档全文算 sha256 最稳——内容一样索引就不用动，
    重启后也会打出"索引无变化，跳过重建"。

所有失败都只记日志不抛出：数据库连不上沿用旧索引、模型没下载好下次同步
再试，任何情况下 /api/chat 都能走纯 LLM 兜底，绝不会因为 RAG 而 500。
"""

import asyncio
import hashlib
import json
import logging
import threading

from app.config import CHROMA_DIR, RAG_SYNC_MINUTES
from app.database import SessionLocal
from app.knowledge import builders, store
from app.models import Equipment, Lab

logger = logging.getLogger(__name__)

# 同步状态文件：记录上次建索引时的文档指纹。放在 Chroma 目录里——
# 目录被清空（索引没了）时状态文件跟着没，下次同步必然触发重建
STATE_FILE = CHROMA_DIR / "sync_state.json"

# 互斥锁：定时任务与手动触发的同步不能同时跑（同时 upsert 会把索引搞乱）
_sync_lock = threading.Lock()


def _fingerprint(docs: list) -> str:
    """全部文档的 sha256 指纹：按 id 排序后拼接，与文档顺序无关"""
    payload = "\n".join(f"{d.id}\t{d.body}" for d in sorted(docs, key=lambda d: d.id))
    return hashlib.sha256(
        (builders.SCHEMA_VERSION + "\n" + payload).encode("utf-8")
    ).hexdigest()


def _load_fingerprint() -> str | None:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8")).get("fingerprint")
    except Exception:
        return None


def _save_fingerprint(fingerprint: str) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(
        json.dumps({"fingerprint": fingerprint}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def run_sync() -> None:
    """跑一轮同步：读库 → 渲染文档 → 指纹对比 → 变了才重嵌入（在线程里调用）"""
    if not _sync_lock.acquire(blocking=False):
        logger.info("RAG: 上一轮同步还没结束，跳过本轮")
        return
    try:
        db = SessionLocal()
        try:
            labs = db.query(Lab).all()
            equipment = db.query(Equipment).all()
        finally:
            db.close()

        docs = builders.build_all_docs(labs, equipment)
        # 名字兜底用的内存缓存每轮都刷：重建只在内容变化时发生，
        # 但"跳过重建"的轮次（如重启后）也必须让检索兜底生效
        store.refresh_cache(docs)
        fingerprint = _fingerprint(docs)

        if fingerprint == _load_fingerprint():
            logger.info("RAG: 索引无变化，跳过重建")
            store.warm_up()  # 索引没动也要把模型加载好，首个提问不付加载成本
            return

        logger.info("RAG: 内容有变化，重建索引（共 %d 条文档）…", len(docs))
        if not store.rebuild(docs):
            logger.warning("RAG: 本轮重建失败，沿用旧索引（详见上方日志）")
            return
        builders.write_generated_docs(docs)
        _save_fingerprint(fingerprint)
        logger.info("RAG: 索引构建完成（共 %d 条文档）", len(docs))
    except Exception:
        logger.exception("RAG: 本轮同步失败，沿用旧索引")
    finally:
        _sync_lock.release()


async def sync_loop() -> None:
    """后台同步循环：启动立刻跑一轮（to_thread 里执行，不阻塞服务启动），之后定时跑"""
    while True:
        await asyncio.to_thread(run_sync)
        await asyncio.sleep(RAG_SYNC_MINUTES * 60)

"""AI 对话服务独立入口：只挂 /api/chat（127.0.0.1:8001），供 Java 后端流式代理。

api/chat.py、services/chat.py、schemas/chat.py 与 config/database/models/dependencies
全部保持不变；本文件不复用 main.py（那是 8000 全量 API 的入口）。

RAG 知识库在这里随服务一起拉起：lifespan 启动时起一个后台同步任务
（app/knowledge/sync.py），定时把数据库内容渲染成文档、变化时重建向量索引；
关闭时把任务取消掉。RAG_ENABLED=0 时不起同步任务，聊天自动降级为纯 LLM。
"""
import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress

# 嵌入模型（bge）已缓存在本机：强制 huggingface_hub 离线模式，只读本地缓存。
# 不设的话，每次冷启动后第一次检索会去 HF 镜像做 etag 校验，镜像不可达/慢时
# 首个 /api/chat 请求挂几分钟（④ 评测实测 S1 直接 180s 读超时）。
# 需要下载新模型时用 HF_HUB_OFFLINE=0 启动一次即可（环境变量优先于此默认）。
# 必须在 import app.knowledge 之前设置：huggingface_hub 在 import 时就读该变量。
os.environ.setdefault("HF_HUB_OFFLINE", "1")

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.chat import router as chat_router
from app.common.exceptions import register_exception_handlers
from app.common.trace import TraceIdFilter
from app.config import RAG_ENABLED
from app.knowledge import sync_loop

# uvicorn 默认只配置它自己的日志器，第三方模块（app.*）的 INFO 日志会被吞掉，
# 只能靠 logging 的 lastResort 兜底显示 WARNING 以上。RAG 的进度日志
# （模型下载/索引构建）都是 INFO，不配这一行用户在控制台什么也看不到。
# 这里不用 basicConfig（它把 handler 藏起来），显式建根 handler——
# ⑧ trace_id：格式串里加 [trace=%(trace_id)s]，TraceIdFilter 挂在 handler 上。
# 关键坑：logging 的 record 向上传播时只过"起始 logger"的 filter，
# 祖先 logger 的 filter 不生效——挂在 root logger 上对子 logger
# （httpx/sqlalchemy/chromadb）的日志完全无效，格式化直接 KeyError。
# handler 的 filter 对每一条经它输出的 record 都生效，才是正确挂点。
root = logging.getLogger()
root.setLevel(logging.INFO)
_console = logging.StreamHandler()
_console.setFormatter(logging.Formatter(
    "%(asctime)s %(levelname)s %(name)s [trace=%(trace_id)s]: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"))
_console.addFilter(TraceIdFilter())
root.addHandler(_console)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动时起 RAG 后台同步，关闭时取消

    首轮同步在 sync_loop 内部的 to_thread 里跑，不阻塞服务启动——
    索引还没建好之前，/api/chat 照常可用（走纯 LLM 兜底提示词）。
    """
    task = None
    if RAG_ENABLED:
        task = asyncio.create_task(sync_loop())
    yield  # yield 之前是"启动时"，之后是"关闭时"
    if task is not None:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="智能实验预约系统 AI 服务", version="0.1.0",
              docs_url=None, redoc_url=None, lifespan=lifespan)
register_exception_handlers(app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)
app.include_router(chat_router)

"""⑧ trace_id 轻量链路追踪：跨 Java/Python 日志关联的最小实现

一次对话穿五层：前端 → Java 代理（ChatService）→ Python AI → DeepSeek →
Java 工具接口。本模块只做一件事：每个对话请求一个 trace_id，Python 侧
所有日志行带上它（logging.Filter + ContextVar），SSE 流首帧带 meta 事件，
前端错误提示显示"本次对话 ID：xxx"——用户截图即可复现整条链。

不引入 OpenTelemetry/SkyWalking：单机两服务体量下那是过度设计，这里只有
contextvars + logging.Filter 两个标准库组件（Java 侧是 MDC + logback
pattern，见 backend-java 的 TraceIdFilter），面试被问"为什么不用全量 APM"
时要能答：体量、依赖、本地部署成本。

id 由谁生成：Java 代理（TraceIdFilter，X-Trace-Id 头存在就沿用，不存在
生成）——同一请求在 Java/Python 两侧用同一个值；直连 8001（评测脚本）
没带头的场景由本模块兜底生成。
"""

import contextvars
import logging
import uuid

# 缺省 "-"：没有 trace 的日志行（启动、后台同步任务等）格式也保持合法
trace_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("trace_id", default="-")


def new_trace_id() -> str:
    """生成 trace_id：uuid4 前 12 位十六进制。

    16^12 ≈ 2.8×10^14，对话请求量级下碰撞概率可忽略；比完整 UUID 短，
    日志行和前端提示都不显得臃肿（与 Java 侧同一格式）。
    """
    return uuid.uuid4().hex[:12]


class TraceIdFilter(logging.Filter):
    """把当前上下文的 trace_id 注入每条日志记录，供 %(trace_id)s 格式化。

    必须挂在 handler 上（ai_main.py 已挂）：logging 的 record 向上传播时
    只过起始 logger 的 filter，祖先 logger 的 filter 不生效——挂在 root
    logger 上对 httpx/sqlalchemy 等子 logger 的日志无效，会 KeyError。

    ContextVar 是上下文隔离的：并发对话各带各的 trace_id，日志不会串号；
    asyncio.to_thread / 线程池里（RAG 检索、查询改写）contextvars 自动
    随上下文复制，子线程日志同样能带上。
    """

    def filter(self, record: logging.LogRecord) -> bool:
        record.trace_id = trace_id_var.get()
        return True

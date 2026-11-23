"""配置：把 .env 里的值读进来，拼成数据库连接串

好处是"敏感信息不进代码"：密码写在 .env 里，代码里看不到明文，
以后把项目传到 GitHub 也只要把 .env 排除掉就行。
"""

import os
import secrets
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv

# .env 放在 backend 根目录，也就是本文件所在 app 文件夹的上一级
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(ENV_FILE)

DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = os.getenv("DB_PORT", "3306")
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "lab_booking")

# quote_plus 是给密码做转义：密码里若含 @ : / 这些字符，
# 不转义会拼出一个结构错乱的连接串（SQLAlchemy 会报解析失败）
_USER = f"{DB_USER}:{quote_plus(DB_PASSWORD)}"
_HOST = f"{DB_HOST}:{DB_PORT}"

# 连接串格式：  驱动://用户名:密码@主机:端口/库名?参数
# utf8mb4 必须写：MySQL 的 utf8 只支持 3 字节，存不了 emoji，utf8mb4 才是完整的 UTF-8
DATABASE_URL = f"mysql+pymysql://{_USER}@{_HOST}/{DB_NAME}?charset=utf8mb4"

# ========== JWT 配置 ==========
# SECRET_KEY 是签发/校验 token 用的"钥匙"。
# 没在 .env 里配时，临时生成一个随机值顶上，保证程序能跑起来；
# 代价是每次重启服务都换钥匙，所有已登录用户的 token 全部失效——
# 所以生产环境必须把它固定写进 .env（本项目已写入）。
SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)

# token 有效期（分钟）：超过这个时间 token 作废，前端引导用户重新登录
TOKEN_EXPIRE_MINUTES = int(os.getenv("TOKEN_EXPIRE_MINUTES", "720"))  # 12 小时

# token 签名算法：HS256 = HMAC-SHA256，签发和校验用同一把 SECRET_KEY。
# 关键约束：签发和校验两端必须用同一个算法，否则 token 会全部校验失败，
# 所以统一从这里取，而不是在代码里各写一份。
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")

# ========== 文件上传配置 ==========
# 上传目录：用户上传的文件都落在这个文件夹（已建好，当前为空）。
# 写法模仿上面的 ENV_FILE：app 文件夹的上一级，也就是 backend 根目录。
# 放在 config 里是因为有两个地方要用：
#   services/file.py 把文件写进这里；main.py 把它挂成 /uploads 提供访问
UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"

# ========== AI 对话助手（大模型）配置 ==========
# LLM_API_KEY 默认空串：用户没在 .env 填 key 时后端也能正常启动，
# 只在调用 /api/chat 时返回"未配置"的提示（见 api/chat.py）。
# 默认走 DeepSeek 官方 OpenAI 兼容接口；deepseek-chat 是官方"最新版"别名。
# 具体值在 backend/.env 里配，这里的默认值只在 .env 没写时兜底。
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-chat")

# 交叉裁判（2026-11-23）：第二个模型独立判同一批生成答案，补"DeepSeek 判
# DeepSeek"的自评偏差。豆包（火山方舟）OpenAI 兼容接口；key 在 .env，
# 绝不打印/入库
JUDGE2_API_KEY = os.getenv("JUDGE2_API_KEY", "")
JUDGE2_BASE_URL = os.getenv("JUDGE2_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
JUDGE2_MODEL = os.getenv("JUDGE2_MODEL", "Doubao-Seed-2.1-lite")

# 调大模型接口的超时（秒）：流式回答一个字一个字来，60 秒足够覆盖长回答
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "60"))

# ⑰ Docker：容器里调 DeepSeek 需要走宿主代理（HTTP_PROXY/HTTPS_PROXY env），
# 而本机直连不需要——用开关让 chat.py 的 httpx 客户端跟随环境代理。
# 开 1 时必须同时给 NO_PROXY（java/mysql/redis 内部服务名），否则工具调用
# 会被代理劫持（Clash 劫持 127.0.0.1 回环的 502 老坑，loadtest 实测同款）。
LLM_USE_PROXY = os.getenv("LLM_USE_PROXY", "") == "1"

# LLM 瞬时错误重试：429（限流）/ 5xx（服务端故障）/ 开流前网络错误做指数退避
# 重试（1s → 2s → 4s 封顶）。AI 侧对 DeepSeek 的所有调用都是无副作用操作
# （读回答/起草），重试天然安全；流式回答一旦开始输出就不再重试（避免重复
# 半截内容）。0 = 关闭重试（排查问题时用）
LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "2"))
LLM_RETRY_BASE_S = float(os.getenv("LLM_RETRY_BASE_S", "1.0"))

# ========== RAG 知识库配置 ==========
# 本地中文向量模型：DeepSeek 没有 embedding 接口，向量化用本地 bge 模型（CPU 即可）。
# 首次使用会从 HuggingFace 下载（约 95MB），国内走 .env 里配的 HF_ENDPOINT 镜像
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5")

# 知识库根目录：manual/ 放人工维护的文档（预约规则、流程指南），
# generated/ 放从数据库实时渲染的文档（由同步任务自动重建，可直接打开检查）
KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"

# Chroma 向量库持久化目录：嵌入式模式，进程内直接读写本地 SQLite，不用单独起服务
CHROMA_DIR = KNOWLEDGE_DIR / "chroma"

# 每次提问检索多少条知识文档（语料很小，5 条足够覆盖）
RAG_TOP_K = int(os.getenv("RAG_TOP_K", "5"))

# 知识库同步间隔（分钟）：定时对比数据库渲染出的文档指纹，变了才重建索引
RAG_SYNC_MINUTES = int(os.getenv("RAG_SYNC_MINUTES", "10"))

# RAG 总开关：0 = 关闭（回到纯 LLM 模式，便于排查问题时快速降级），1 = 开启
RAG_ENABLED = os.getenv("RAG_ENABLED", "1") == "1"

# ========== ⑤ 工具调用（实时预约数据）配置 ==========
# Java 主后端地址：工具执行器从这里查实时预约/实验室/设备（只读接口）
JAVA_BASE_URL = os.getenv("JAVA_BASE_URL", "http://127.0.0.1:8000")

# 工具调用总开关：0 = 回到纯 RAG 模式（排查问题时快速降级），1 = 开启
TOOL_ENABLED = os.getenv("TOOL_ENABLED", "1") == "1"

# ========== ⑥ 查询改写（多轮指代消解）配置 ==========
# 多轮对话中最后一条消息含指代词（它/那/这里…）且带历史时，检索前先让
# LLM 把指代改写成完整查询；失败降级为原文。0 = 关闭（每条检索查询都省
# 这一次 LLM 调用，排查问题或省钱时用）
QUERY_REWRITE_ENABLED = os.getenv("QUERY_REWRITE_ENABLED", "1") == "1"

# 单次对话最多跑几轮工具调用（每轮 = 模型发起 N 个 tool_call + 全部执行），
# 超过后强制让模型基于已有信息直接回答
MAX_TOOL_ROUNDS = int(os.getenv("MAX_TOOL_ROUNDS", "3"))

# ========== ⑦ 工具循环健壮性配置 ==========
# 一轮工具调用里只读工具的最大并发数（asyncio.Semaphore 上限）。多工具并发
# 查询比串行少 N-1 个网络往返；4 是"校园体量下够快、又不至于打爆 Java 端
# HikariCP 连接池"的折中。draft_booking 永远串行执行，不受此限制。
TOOL_PARALLEL_LIMIT = int(os.getenv("TOOL_PARALLEL_LIMIT", "4"))

# 工具循环的总 wall-clock 预算（秒）：MAX_TOOL_ROUNDS 只数轮数，一轮卡满
# 60s 读超时 ×3 轮 + 每轮工具 10s ×N，最坏能拖 4 分半——预算一到强制收口，
# 复用"轮次耗尽"那套逻辑让模型基于已有信息直接回答
TOOL_BUDGET_SECONDS = float(os.getenv("TOOL_BUDGET_SECONDS", "90"))

# ========== ④ AI 预约草稿（human-in-the-loop）配置 ==========
# 开启后模型可调用 draft_booking 起草预约（内嵌预检、只起草不写库）；
# 真正写库必须由用户在前端确认框点"确认"后，由前端调 Java 接口完成。
# 0 = 关闭（回到 ⑤ 的"只能查不能约"模式）
BOOKING_DRAFT_ENABLED = os.getenv("BOOKING_DRAFT_ENABLED", "1") == "1"

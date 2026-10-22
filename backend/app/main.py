"""FastAPI 入口

启动命令（必须在 backend 目录下执行，因为要能找到 app 这个包）：
    uvicorn app.main:app --reload
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import models  # noqa: F401 —— 这个 import 看起来没被用到，但必须留着，原因见 models/__init__.py
from app.api import api_router
from app.common.exceptions import register_exception_handlers
from app.config import UPLOAD_DIR
from app.database import Base, engine, get_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用启动 / 关闭时执行的逻辑（FastAPI 推荐的写法，替代已过时的 @app.on_event）

    启动时建表：create_all 会扫描所有"继承了 Base 的模型类"，
    生成对应的 CREATE TABLE。表已存在则跳过，不会删数据；
    也不会修改已有表的结构——以后加字段得手动 ALTER TABLE 或引入迁移工具 Alembic。
    """
    Base.metadata.create_all(bind=engine)
    yield  # yield 之前是"启动时"，之后是"关闭时"（目前没什么要清理的）


app = FastAPI(
    title="智能实验预约系统 API",
    version="0.1.0",
    lifespan=lifespan,
    # docs_url=None：关掉 FastAPI 内置的 /docs。它引用的 JS/CSS 在
    # cdn.jsdelivr.net 上，国内加载不了，页面一片空白。
    # 文件末尾自己注册了一个"用本地资源"的 /docs 代替它。
    # 注意不能只写自己的路由去"覆盖"：内置路由注册得更早，会先匹配走。
    docs_url=None,
    # redoc_url=None 同理：Redoc 文档的 JS 也在国外 CDN 上，暂时关掉
    redoc_url=None,
)

# 全局异常处理器：把 401/404/422/500 等错误也统一成 {code, message, data} 格式。
# 必须在这里（app 创建之后、接口被请求之前）注册一次即可，见 app/common/exceptions.py
register_exception_handlers(app)

# 跨域配置：前端跑在 5173 端口、后端跑在 8000 端口，端口不同浏览器就会拦截请求。
# 这里把前端的地址加进白名单，前端才能正常调用后端接口。
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 挂载所有业务路由（登录、用户……见 app/api/__init__.py）。
# main.py 保持"只做装配"：以后加新模块不用再来这里改。
app.include_router(api_router)

# ========== Swagger 文档改成本地资源 ==========
# FastAPI 内置的 /docs 页面从 cdn.jsdelivr.net 加载样式和脚本，
# 国内网络经常连不上，页面就会一片空白（终端却是 200 OK——
# 因为 HTML 壳返回了，只是壳里引用的 CDN 资源加载失败）。
# 解决办法：把 swagger 前端资源下载到本地 static/ 目录（离线也能用），
# 再用 get_swagger_ui_html 自己拼一个指向本地资源的 /docs 页面。

# 挂载静态目录：访问 /static/xxx 会直接返回 backend/static/xxx 这个文件
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# 挂载上传目录：访问 /uploads/xxx 会直接返回 backend/uploads/xxx 这个文件。
# 为什么用"无鉴权"的静态挂载，而不写一个要 token 的下载接口？
#   因为上传的头像要放进 <img src> 里显示，而 <img> 是浏览器自己发起的请求，
#   带不上 Authorization 头——需要 token 的接口在这里根本用不了。
# 安全性：存储名是 32 位随机 uuid，别人猜不到具体地址；头像本身也是
# 公开程度可接受的数据。以后若要传"私密文件"，必须改成带 token 的下载接口。
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")


@app.get("/docs", include_in_schema=False)
def local_swagger_docs():
    """覆盖内置的 /docs：把页面引用的 JS/CSS 换成 localhost 上的本地文件"""
    return get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title=app.title + " - Swagger UI",
        swagger_js_url="/static/swagger-ui/swagger-ui-bundle.js",
        swagger_css_url="/static/swagger-ui/swagger-ui.css",
    )


@app.get("/")
def read_root():
    """根路径：浏览器直接访问 http://127.0.0.1:8000 时看到的欢迎信息"""
    return {"message": "智能实验预约系统后端已启动"}


@app.get("/api/health")
def health():
    """健康检查：不看数据库，只确认服务活着"""
    return {"status": "ok"}


@app.get("/api/db-test")
def db_test(db: Session = Depends(get_db)):
    """数据库连接测试：真的发一条 SQL 给 MySQL，能返回结果就说明 .env 配对了

    db: Session = Depends(get_db) 是 FastAPI 的"依赖注入"：
    你不用自己创建 Session，FastAPI 会在调用这个函数前先执行 get_db() 并把结果塞进来。
    """
    mysql_version = db.execute(text("SELECT VERSION()")).scalar()
    current_db = db.execute(text("SELECT DATABASE()")).scalar()
    return {
        "message": "数据库连接成功",
        "mysql_version": mysql_version,
        "current_database": current_db,
    }

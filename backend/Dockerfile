# ⑰ 部署工程化：AI 服务镜像（torch + sentence-transformers + chromadb）
# 嵌入模型（bge-small-zh-v1.5，约 92MB）随镜像 COPY 进去 + HF_HUB_OFFLINE=1：
# 容器内绝不联网下模型（HF 镜像不可达时首请求挂几分钟的老坑，见计划文档）。
# 模型文件由本机 HF 缓存复制到 backend/models（.gitignore 不入库），
# 换机器构建前先跑 scripts/prepare_model_dir.py（或手工复制 HF 缓存目录）。
FROM python:3.12-slim
WORKDIR /app

# 重依赖层放最前：requirements 不变时 torch 层复用缓存
# 依赖从宿主机预下载的 linux 轮子本地安装（构建容器里 PyPI 实测 14-21 kB/s，
# 宿主机 1.6 MB/s 快百倍；wheels 由宿主机 pip download 全量闭包 110 个包）。
# 换机器构建前重跑预下载（backend 目录下）：
#   ./.venv/Scripts/python.exe -m pip download -r requirements.txt \
#     --platform manylinux_2_28_x86_64 --python-version 3.12 \
#     --only-binary :all: --no-deps -d wheels   （传递依赖闭包另需 dry-run report 名单）
COPY wheels ./wheels
# 全量闭包名单 + --no-deps 直装：wheels/requirements-full.txt 是宿主机
# pip dry-run 解析出的 109 个包（含全部传递依赖），一个不少、零在线解析——
# 避开两个坑：① PyPI 的 torch 2.6.0 是 CUDA 版，其 nvidia-* 依赖带 Linux
# 平台标记（约 2.5GB，本服务只用 CPU）；② pip 解析器对直接声明的要求仍会
# 重查已装包依赖树，装两次也绕不开。uvloop 等 Linux-only 可选加速包未入
# 名单（Windows 上解析不出），uvicorn 自动回退 asyncio 事件循环，无碍。
RUN pip install --no-index --find-links wheels --no-deps -r wheels/requirements-full.txt

COPY app ./app
COPY ai_main.py .
COPY models /models

ENV HF_HOME=/models \
    HF_HUB_OFFLINE=1 \
    PYTHONIOENCODING=utf-8
EXPOSE 8001
# 日志 tee 到 /logs/ai-8001.log：Java trace 下钻（㉙）跨容器读这个文件，
# stdout 同时进 docker logs
CMD ["sh", "-c", "exec python -m uvicorn ai_main:app --host 0.0.0.0 --port 8001 2>&1 | tee -a /logs/ai-8001.log"]

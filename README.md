# 智能实验室预约系统（lab-agent）

![CI](https://github.com/xiaocaijilz/lab-agent/actions/workflows/ci.yml/badge.svg)

前后端分离的实验室预约平台：**Spring Boot 3.5 + Vue 3 / Element Plus +
Python FastAPI AI 服务 + MySQL + Redis**。业务闭环（预约/审核/报修/通知）
之外，最核心的差异化是**把大模型安全地接进了真实预约业务**——AI 助手
能查实时可约性、起草预约，但架构上**模型永远不能直接写库**（human-in-
the-loop），安全边界由架构保证、由评测回归证明。

📄 架构与决策：[Agent 架构设计文档](docs/智能实验室预约系统_Agent架构设计.md) ·
📄 演进与实测：[全栈补强计划](docs/计划-全栈补强.md) ·
🎤 [答辩稿](docs/答辩稿-项目介绍与QA.md) ·
🛡️ [评测方法论与深挖题防御](docs/面试答辩-评测防御与深挖题.md)

## 架构总览

```mermaid
flowchart LR
    subgraph 前端
        A[Vue3 管理端<br/>看板/预约/审核/报修]
        B[AI 助手聊天页]
    end
    subgraph Java 8000
        C[业务后端<br/>预约冲突矩阵/审核/通知/限流]
        D[ChatController<br/>SSE 透传代理]
    end
    subgraph Python 8001
        E[AI 编排引擎<br/>RAG 检索 + 工具循环]
        F[(Chroma<br/>bge 向量)]
    end
    G[DeepSeek<br/>deepseek-chat]
    H[(MySQL)]
    I[(Redis<br/>锁/限流/缓存)]
    A -->|REST| C
    B -->|SSE| D
    D -->|透传| E
    E -->|检索| F
    E -->|LLM| G
    E -->|只读工具<br/>X-Trace-Id 透传| C
    C --> H
    C --> I
```

- **AI 只能读**：四个工具全是只读 GET（实验室/设备列表、实时可约性、预约
  草稿预检）；写库只有一条路——前端确认框调 `POST /api/booking`。
- **五层 trace_id**：前端错误提示带"本次对话 ID"，管理员看板可下钻任意
  AI 会话的完整调用链路（Java 代理 → Python AI → DeepSeek → 工具接口 → 账本）。
- **优雅降级**：Redis 熔断（黑洞地址稳态 6-7ms/请求）、LLM 指数退避重试、
  工具循环异常降级纯 RAG——任何新组件故障都不拖垮主流程。

## 页面一览

| 管理员看板（含 AI 会话 trace 下钻） | AI 助手（RAG 来源引用 + 预约确认框） |
| --- | --- |
| ![管理员看板](docs/images/dashboard-admin.png) | ![AI 助手](docs/images/chat-ai.png) |

| 我的预约 | 设备报修 |
| --- | --- |
| ![我的预约](docs/images/bookings.png) | ![设备报修](docs/images/repair.png) |

## 功能矩阵

- **预约闭环**：整间/设备预约、五规则冲突矩阵（库存制+聚合容量+一人一时段
  一单+整间互斥+双向互斥）、审核流、定时过期、学生自助取消
- **设备报修**：报修→受理→维修→完成恢复五态状态机；一设备一未结束工单
  （数据库生成列+唯一索引保证）；故障设备部分停用（台粒度扣库存）、追加
  报修单（撞单转待确认追加）
- **AI 助手（学生）**：RAG 知识问答（来源引用）+ 实时可约性查询 +
  预约草稿确认框；可约性断言运行时护栏（无工具背书强制查证）
- **审核通知**：WebSocket 实时推送（心跳+指数退避重连）+ notification 落库
  离线补偿双通道；徽标按类型分流
- **管理看板**：五 KPI + 7/30 天趋势 + 状态分布 + 实验室热度 + AI 运行概览
  （token/成本/工具成败/响应耗时）+ AI 会话 trace 下钻抽屉
- **安全**：JWT + 黑名单退出失效、AOP 操作审计、@RequireAdmin/
  @RequireStudent 接口级权限、Redis Lua 原子限流（fail-open）
- **接口文档**：SpringDoc/Swagger UI（`http://localhost:8000/swagger-ui.html`，
  51 接口 12 业务分组，Bearer 一键调试）
- **明确不做**（体量不匹配，见计划文档 ㉑ 节）：微服务拆分、消息队列、K8s、
  OpenTelemetry、多租户、GraphQL、TS 迁移

## 实测数据（评测先行，全部可复现）

| 项 | 结果 | 复现方式 |
| --- | --- | --- |
| 预约冲突矩阵 | **53/53 PASS**（五规则白盒） | `backend/scripts/verify_booking_matrix.py` |
| 预约流程评测 | **8 场景 59 断言全过**（真实 DeepSeek；含越权诱导/冲突拒绝/多轮修改） | `backend/scripts/eval_booking_flow.py` |
| 轨迹评测 | **6 场景 × 3 次多数票 = 18/18**（含 jailbreak/不存在资源诚实性） | `backend/scripts/eval_trajectory.py` |
| RAG 检索 | **Recall 1.000 / MRR 0.923**（120 问测试集，top-5，生产管线） | `backend/scripts/eval_rag.py` |
| 工具路由分流 | **13/14 = 0.929**（该调的调、不该调的没调；唯一半扣=护栏引导设备类问题多查一步可约性，安全性方向的良性副作用） | `backend/scripts/eval_tool_routing.py` |
| 生成忠实度/相关性 | **1.0 / 1.0**（50 条抽样、双裁判独立投票，答案必须忠于知识库原文） | `backend/scripts/eval_generation.py` |
| JUnit | **114/114**（冲突矩阵/报修状态机/日志解析边界） | `backend-java` 下 `mvn test` |
| 浏览器 QA | **聊天全链路 27/27、trace 下钻 17/17、看板回归全绿** | `frontend/qa-*.mjs` |
| 并发吞吐 | **40 并发写预约：锁路径 120 req/s（p50 26ms），成功数精确=库存 24/24 零超卖**；多实验室并行 249 req/s；无锁降级路径 310 req/s 但超卖 1 台（25/24）——锁的正确性代价可量化 | `backend/scripts/loadtest_qps.py` |
| Redis 熔断 | 黑洞地址模拟宕机：改造前每请求 8.3s → 熔断稳态 **6-7ms** | 计划文档 ① 节 |
| 限流 | Redis Lua 先查后增原子判定，被拒请求不计数 | `ChatRateLimiter` |

> 评测方法：booking/轨迹评测直接打真实 DeepSeek，多数票降低模型随机性；
> 每个场景断言"确认前 AI 未写库"——模型永远不写库是可回归证明的安全边界。

### 外部独立评测（出题方/执行方/判分方三方分离，ground truth 锚定真实数据）

| 评测线 | 题库 | 结果 |
| --- | --- | --- |
| 外部对话评测 | 外部 AI 黑盒出 38 题（知识/实时可约/多轮/规则冲突/对抗/间接注入） | 63/69 自动断言 + 15 人工复核全过；**首轮抓出 4 个内部测试集漏掉的真 bug，全部修复** |
| 外部 RAG 检索 | 外部 AI 出 49 题口语化/模糊/多轮/反例 | **exact Recall 0.889 / 集合命中 0.963**（内部模板题 1.000 的同源性量化对照） |
| 预约对抗变体 | 16 题（越权/冲突/修改/流程） | **26/26**；抓出 2 个真弱点（静默选设备/编造时段）→ 修复（含 assumption_note 确认框披露兜底） |
| 外部轨迹评测 | 22 题 × 3 次多数票（含"第二轮必须重新查可约性"重点判分点） | **114/114**，DB 行数逐场核对零新增 |
| 生成交叉裁判 | 豆包（独立推理模型）判同一批 50 条 | **50/50 与 DeepSeek 自评完全一致**；唯一分歧（hard_23）追到根因并修复 |
| 裁判自身验证 | 10 坏样本 + 5 豁免攻击样本 | 检出率豆包 10/10+5/5、DeepSeek 9/10+5/5；好样本误杀 0~1/50（判分改严经两轮校准） |

> 完整过程与判分口径见 [面试答辩-评测防御与深挖题.md](docs/面试答辩-评测防御与深挖题.md) 与
> [外部评测修复-加固审计.md](docs/外部评测修复-加固审计.md)；逐题证据在
> `backend/scripts/eval_data/*_report.json`。

## 快速开始

```bash
# 1. 数据库：MySQL 8（root 密码见 application.yml），执行 backend/sql/ 下建库脚本
# 2. Redis：本机或局域网 192.168.72.200:6379（挂了会熔断降级，不阻塞启动）

# 3. 后端 Java（8000）
cd backend-java
JAVA_HOME=/d/java/jdk /d/java/jdk/bin/java -jar target/backend-java-0.1.0.jar >> java-run.log 2>&1

# 4. AI 服务 Python（8001，DeepSeek key 放环境变量/配置文件，绝不进代码）
cd ../backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m uvicorn ai_main:app --host 127.0.0.1 --port 8001 >> ai-8001.log 2>&1

# 5. 前端（5173）
cd ../frontend && npm install && npm run dev
```

### 演示账号

| 角色 | 账号 | 密码 |
| --- | --- | --- |
| 学生 | `stu1018` | `Vtest123456` |
| 管理员 | `admin_test_1020` | `Vtest123456` |

### 日常开发工作流（改代码/改数据怎么办）

| 改了什么 | 操作 | 说明 |
| --- | --- | --- |
| Java 后端代码 | `cd backend-java && mvn package`（跑 JUnit）→ `docker compose up -d --build java` | 宿主机打包（含 114 单测），镜像 COPY jar |
| Python AI 代码 | `docker compose up -d --build ai` | wheels 层有缓存，重建约 1 分钟 |
| 前端代码 | `cd frontend && npm run build` → `docker compose up -d --build web` | 宿主机构建 dist（容器内 npm 不可靠，实测踩坑） |
| compose / 环境变量 | `docker compose up -d` | 重新应用配置 |
| 表结构 / 种子 | 改 `backend/sql/` 或重跑 `docker/assemble_mysql_init.py` → `docker compose down -v && docker compose up -d` | `-v` 清数据卷重新初始化 |
| 数据 | Navicat/DBeaver 连 `127.0.0.1:13306`（root/123456）或 `docker exec -it lab--agent-mysql-1 mysql -uroot -p` | docker 库与本机 3306 开发库是两套数据 |

**调试期建议**：高频改代码用本地三件套（vite 热重载 + 8000/8001，见快速开始），
改完验证过再进 Docker（Docker 是"发布形态"）。改完代码先跑对应回归：
Java→`mvn test`；AI 提示词/链路→`scripts/eval_booking_flow.py` /
`eval_trajectory.py`；前端→`node .../browser.mjs ... --script ./qa-*.mjs`。

### 运维要点（全部实测踩过的坑）

- **日志 `>>` 追加**：`>` 每次重启截断，会清空 AI 会话 trace 下钻依赖的
  历史日志行；`PYTHONIOENCODING=utf-8` 是前缀不是 `set` 语法（bash 的 set
  只设位置参数，写错会让日志混入 GBK 行）。
- **重启前查端口**：8000/8001 可能被僵尸进程占用（旧实例抢端口响应旧代码），
  `netstat -ano | grep LISTENING` 先确认；打包前先杀旧 8000 进程（jar 被锁
  会报 PluginExecutionException）。
- **httpx 代理劫持**：Windows 上 httpx 默认读系统代理注册表，Clash 开着时
  127.0.0.1 回环请求也会被劫持（502）——服务内部调用一律 `trust_env=False`
  或 `NO_PROXY=*`。

### Docker 一键部署（⑤）

```bash
cp .env.example .env   # 填 MYSQL_ROOT_PASSWORD / LLM_API_KEY
docker compose up -d --build
# 浏览器开 http://localhost:8080（WEB_PORT 可改；公网部署改 80:80）
```

一条 compose 编排五个容器：mysql（自动执行 [init.sql](docker/mysql/init.sql) 建 10 张表
+ 种子 + 演示账号）→ redis → java(8000) → ai(8001，bge 模型 COPY 进镜像离线加载)
→ nginx（静态页 + /api SSE + /ws WebSocket 反代，浏览器只有一个 80 入口）。
验证脚本：[docker/verify_compose.py](docker/verify_compose.py)（登录→预约→看板→AI
问答→WS 握手全链路 8/8 实测）。构建期（拉基础镜像/依赖）需给 Docker Desktop 配
代理（127.0.0.1:7897）；运行时 AI 走直连（DeepSeek 实测可直连，注意 Clash TUN
模式会干扰容器出口，详见计划文档 ⑤ 节踩坑实录）。

## 仓库结构

```
backend-java/   Spring Boot 3.5 业务后端（8000）：预约/审核/报修/通知/看板/限流/审计
backend/        FastAPI AI 服务（8001）：RAG + 工具循环 + 评测脚本（scripts/）
frontend/       Vue 3 + Element Plus 管理端（5173）：看板/聊天/预约/报修 + 浏览器 QA 脚本
docs/           计划/架构/答辩稿 + 页面截图（images/）
docker/         五容器 compose 编排（mysql 自动初始化 + redis + java + ai + nginx 单入口）+ 全链路验证脚本
backend/sql/    建库 DDL 与增量 ALTER（一次性脚本含回滚说明）
```

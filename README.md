# lab-agent

智能实验室预约系统（Spring Boot 3.5 + Vue 3 / Element Plus + FastAPI AI 服务 + MySQL + Redis）。

## 本地启动

| 服务 | 端口 | 目录 | 启动命令 |
| ---- | ---- | ---- | -------- |
| 后端 Java | 8000 | `backend-java/` | `JAVA_HOME=/d/java/jdk /d/java/jdk/bin/java -jar target/backend-java-0.1.0.jar >> java-run.log 2>&1` |
| AI 服务 Python | 8001 | `backend/` | `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m uvicorn ai_main:app --host 127.0.0.1 --port 8001 >> ai-8001.log 2>&1` |
| 前端 Vite | 5173 | `frontend/` | `npm run dev` |

运维要点（都是实测踩过的坑）：

- **日志必须 `>>` 追加**：`>` 每次重启截断日志，会把 AI 会话 trace 下钻（㉙）依赖的
  历史行清空。
- **重启前先查端口**：8000/8001 可能被僵尸进程占用（多次启动后旧实例抢端口响应旧代码），
  `netstat -ano | grep LISTENING` 确认再杀。
- **打包前先杀旧 8000 进程**：运行中的 jar 被锁，`mvn package` 报
  PluginExecutionException。
- **环境变量编码**：bash 里 `set PYTHONIOENCODING=utf-8` 是 cmd 语法（bash 的 set 只设
  位置参数），正确写法是 `PYTHONIOENCODING=utf-8` 前缀——写错会让日志混入 GBK 行。

更多架构与演进记录见 `docs/计划-全栈补强.md`。

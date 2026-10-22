"""RAG 问答验证脚本：注册测试账号 → 逐题调 /api/chat 验证回答与数据库一致

用法（backend 目录下）：
    .venv/Scripts/python.exe scripts/test_rag_chat.py

前置条件：Java 后端在 8000（注册/登录用）、AI 服务在 8001（聊天用）。
题目来自 RAG 验证清单；脚本只把问答原样打印出来供人工核对，不做自动断言——
验证点：
    Q1/Q2 回答必须与 lab/equipment 表的真实数据一致（不许编造）；
    Q3/Q4 回答必须与 预约规则.md（镜像 BookingService）一致；
    Q5 是"实时占用"边界题，回答必须引导去预约页面，不得断言有空/已满。
"""

import json
import sys

import httpx

BASE = "http://127.0.0.1:8000"   # 主后端（注册/登录）
CHAT = "http://127.0.0.1:8001"   # AI 服务（聊天）

QUESTIONS = [
    "人工智能实验室几点关门？",
    "深度学习服务器使用注意什么？",
    "预约后能取消吗？",
    "能约昨天的吗？",
    "明天上午人工智能实验室还有空吗？",
]


def sse_to_text(resp: httpx.Response) -> str:
    """把 /api/chat 的 SSE 事件流拼回完整回答文本"""
    parts = []
    for line in resp.iter_lines():
        if not line.startswith("data: "):
            continue
        event = json.loads(line[6:])
        if event["type"] == "delta":
            parts.append(event["content"])
        elif event["type"] in ("done", "error"):
            break
    return "".join(parts)


def main() -> None:
    account, password = "ragtest01", "ragtest123"
    # trust_env=False：httpx 默认读系统代理（Windows 下读注册表），
    # 本机 127.0.0.1 的请求也会被送进代理再绕回来，代理一抽风就是 502
    with httpx.Client(trust_env=False) as client:
        # 注册：账号已存在会返回 400，忽略即可；然后登录拿 token
        client.post(
            f"{BASE}/api/auth/register",
            json={"account": account, "password": password, "name": "RAG测试"},
        )
        login = client.post(
            f"{BASE}/api/auth/login",
            json={"account": account, "password": password},
        )
        token = (login.json().get("data") or {}).get("token")
        if not token:
            print("登录失败：", login.status_code, login.text[:200])
            sys.exit(1)

        headers = {"Authorization": f"Bearer {token}"}
        for i, question in enumerate(QUESTIONS, 1):
            # 流式问答：read 超时给足 120 秒（RAG 检索 + 大模型逐字输出）
            with client.stream(
                "POST",
                f"{CHAT}/api/chat",
                json={"messages": [{"role": "user", "content": question}]},
                headers=headers,
                timeout=httpx.Timeout(120, connect=10),
            ) as resp:
                answer = sse_to_text(resp)
            print(f"Q{i}: {question}")
            print(f"A{i}: {answer}")
            print()


if __name__ == "__main__":
    main()

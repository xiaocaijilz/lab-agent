"""一次性调试：'实验室总览'类问题的召回与聊天回答"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from app.knowledge import store

store.warm_up()
for q in ["一共有几个实验室？", "实验室总览"]:
    print("=" * 30, q)
    hits = store.retrieve(q, 5)
    for t, b in hits:
        print("-", t)

with httpx.Client(trust_env=False) as client:
    client.post(
        "http://127.0.0.1:8000/api/auth/register",
        json={"account": "ragtest01", "password": "ragtest123", "name": "RAG测试"},
    )
    login = client.post(
        "http://127.0.0.1:8000/api/auth/login",
        json={"account": "ragtest01", "password": "ragtest123"},
    )
    token = (login.json().get("data") or {}).get("token")
    if token:
        for q in ["实验室总览", "实验室总览", "怎么预约实验室"]:
            with client.stream(
                "POST",
                "http://127.0.0.1:8001/api/chat",
                json={"messages": [{"role": "user", "content": q}]},
                headers={"Authorization": f"Bearer {token}"},
                timeout=httpx.Timeout(120, connect=10),
            ) as resp:
                parts = []
                for line in resp.iter_lines():
                    if line.startswith("data: "):
                        event = json.loads(line[6:])
                        if event["type"] == "delta":
                            parts.append(event["content"])
                        elif event["type"] in ("done", "error"):
                            break
                print("=" * 30, f"chat 实际回答（{q}）")
                print("".join(parts))

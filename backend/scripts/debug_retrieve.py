"""一次性调试：查库、查索引、打印"有几个实验室"类问题的召回结果"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

from app.database import SessionLocal
from app.knowledge import store
from app.models import Lab

db = SessionLocal()
try:
    labs = db.query(Lab).all()
    print("DB lab count:", len(labs))
finally:
    db.close()

store.warm_up()
print("chroma collection count:", store._collection.count())

for q in ["一共有几个实验室？", "有哪些实验室？", "学校有几个实验室"]:
    print("=" * 30, q)
    hits = store.retrieve(q, 5)
    for t, b in hits:
        print("-", t)

# 再实际问一遍聊天接口，复现"回答6个"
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
        with client.stream(
            "POST",
            "http://127.0.0.1:8001/api/chat",
            json={"messages": [{"role": "user", "content": "一共有几个实验室？"}]},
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
            print("=" * 30, "chat 实际回答")
            print("".join(parts))
    else:
        print("登录失败，跳过聊天复现")

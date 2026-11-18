# -*- coding: utf-8 -*-
"""⑤ compose 部署全链路验证：注册→登录→预约→看板→AI 问答（SSE）→清理

前置：docker compose up -d 且容器全部健康（脚本开头自带等待）。
全部请求走 nginx 的 8080 入口（与浏览器同源路径），证明"一条 nginx 通吃
静态页 + API 反代 + SSE + WebSocket"的部署形态。
用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe docker/verify_compose.py
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# httpx 不读系统代理（Clash 会把 127.0.0.1 回环劫持到代理，loadtest 实测坑）
os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

import httpx

BASE = "http://127.0.0.1:8080"  # nginx 入口
ADMIN = ("admin_test_1020", "Vtest123456")
STUDENT = ("stu1018", "Vtest123456")

checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = ""):
    checks.append((name, ok, detail))
    print(("  PASS " if ok else "  FAIL ") + name + (f"  [{detail}]" if detail else ""))


def login(client: httpx.Client, account: str, pw: str) -> str:
    r = client.post(f"{BASE}/api/auth/login", json={"account": account, "password": pw})
    return r.json()["data"]["token"]


def main() -> None:
    # Origin 头模拟浏览器：httpx/curl 不带 Origin，浏览器必带——Java CORS 白名单
    # 的坑只有带 Origin 才测得出来（2026-11-18 实测：不带 Origin 8/8 全绿，
    # 浏览器登录照样 403）
    client = httpx.Client(timeout=30, headers={"Origin": "http://localhost:8080"})

    # 0. 等 nginx 起来（java 健康检查通过后 web 才启动）
    print("等待 nginx 入口就绪（最多 180s）…")
    for _ in range(90):
        try:
            if client.get(f"{BASE}/api/health").status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(2)
    else:
        print("nginx 入口未就绪，请先 docker compose up -d 并查看容器状态")
        return

    # 1. 前端页面（SPA 入口）
    r = client.get(f"{BASE}/")
    page_ok = r.status_code == 200 and ("lab-agent" in r.text.lower() or "app" in r.text.lower())
    check("nginx 返回前端页面", page_ok, f"status={r.status_code}")

    # 2. 登录（init.sql 种的演示账号，bcrypt $2a$ 与 Java 兼容的实测证明）
    try:
        admin_token = login(client, *ADMIN)
        stu_token = login(client, *STUDENT)
        check("演示账号登录（admin+student）", bool(admin_token and stu_token))
    except Exception as e:
        check("演示账号登录（admin+student）", False, repr(e))
        return
    ah = {"Authorization": f"Bearer {admin_token}"}
    sh = {"Authorization": f"Bearer {stu_token}"}

    # 3. 种子数据（实验室 id 必须落 8~17）
    labs = client.get(f"{BASE}/api/lab/student", params={"page": 1, "page_size": 100}, headers=sh).json()["data"]["items"]
    ids = sorted(l["id"] for l in labs)
    check("实验室种子 10 间且 id=8~17", len(labs) == 10 and ids == list(range(8, 18)), f"ids={ids[:3]}…")
    # 中文内容断言：init.sql 导入通道字符集若错（latin1），id/数量全对但中文
    # 全 mojibake（2026-11-18 实测踩坑：8/8 全绿但用户看到整页乱码）——
    # 断言必须覆盖数据内容而不只是结构
    lab_names = [l["name"] for l in labs]
    check("实验室中文名正确（非 mojibake）",
          "计算机组成原理实验室" in lab_names and "软件工程实验室" in lab_names,
          f"样例={lab_names[0][:10]}")

    # 4. 学生预约 → 管理员看板可见（预约闭环）
    lab0 = labs[0]
    body = {"lab_id": lab0["id"], "equipment_id": None, "book_date": "2026-12-20",
            "start_time": "10:00", "end_time": "11:00", "remark": "docker验证"}
    r = client.post(f"{BASE}/api/booking", headers=sh, json=body).json()
    ok = r.get("code") == 200
    booking_id = r.get("data", {}).get("id")
    check("学生创建预约", ok, f"resp={r.get('message')}")
    ov = client.get(f"{BASE}/api/stats/overview", headers=ah).json()
    check("管理员看板 KPI 返回", ov.get("code") == 200 and "data" in ov)

    # 5. AI 问答（SSE 经 nginx → java → ai → DeepSeek 全链）
    r = client.post(f"{BASE}/api/chat", headers=sh,
                    json={"messages": [{"role": "user", "content": "实验室预约有什么规则需要注意吗？"}]})
    body_text = r.text
    has_meta = '"type": "meta"' in body_text or '"type":"meta"' in body_text
    has_delta = '"type": "delta"' in body_text or '"type":"delta"' in body_text
    check("AI 聊天 SSE 全链（meta+delta）", r.status_code == 200 and has_meta and has_delta,
          f"status={r.status_code} len={len(body_text)}")

    # 6. WebSocket 反代（只验握手可达性——nginx Upgrade 配置正确时握手返回 400
    #    （缺 token 参数被 Java 拒），而不是 404/502 反代错误）
    try:
        import socket
        s = socket.create_connection(("127.0.0.1", 8080), timeout=5)
        s.sendall(b"GET /ws/notify HTTP/1.1\r\nHost: 127.0.0.1:8080\r\nUpgrade: websocket\r\n"
                  b"Connection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                  b"Sec-WebSocket-Version: 13\r\n\r\n")
        resp = s.recv(200).decode(errors="replace")
        s.close()
        check("WebSocket /ws/ 反代可达（非 404/502）",
              resp.startswith("HTTP/1.1 101") or resp.startswith("HTTP/1.1 400") or resp.startswith("HTTP/1.1 401"),
              resp.splitlines()[0] if resp else "no resp")
    except Exception as e:
        check("WebSocket /ws/ 反代可达（非 404/502）", False, repr(e))

    # 7. 清理验证预约
    if booking_id:
        r = client.post(f"{BASE}/api/booking/{booking_id}/cancel", headers=sh).json()
        check("验证预约清理", r.get("code") == 200, f"id={booking_id}")

    print(f"\n==== 通过 {sum(1 for _, ok, _ in checks if ok)}/{len(checks)} ====")
    failed = [(n, d) for n, ok, d in checks if not ok]
    if failed:
        for n, d in failed:
            print(f"FAILED: {n} {d}")
        sys.exit(1)


if __name__ == "__main__":
    main()

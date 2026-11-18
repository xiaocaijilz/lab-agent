"""③ 附带 QPS 测试：量化 Redis 锁的吞吐代价（同实验室排队 vs 跨实验室并行 vs 串行天花板）

三个场景（全部约明天，lt_ 前缀账号，开头预清理 + 跑完清理）：
  1. 单实验室最坏情况：40 线程 × 25 次 = 1000 请求打同一个（实验室, 设备, 时段），
     全部排队同一把 lab 锁 → 这是锁的串行化代价上限
  2. 多实验室并行：10 个实验室 × 4 线程 × 25 次 = 1000 请求各打各的，
     锁互不阻塞 → 证明系统没有全局排队（只有同实验室同时段才排）
  3. 串行天花板：单线程 180 次全部成功（3 个日期 × 10 实验室 × 6 时段各约一次，
     每请求换用户——各实验室开门时间不同、时段不对齐，同一用户会被"一人一
     时段一单"正确拦截，所以必须每请求换用户）→ 无并发时单请求耗时 = 吞吐上限

每个请求单独计时，输出 QPS + p50/p95/p99 延迟 + 成功/失败数。
对比基线（② 无锁改造前的突发吞吐，同一批 API）：A 30 并发 0.10s ≈ 300 req/s，
D 80 并发 0.35s ≈ 228 req/s。

用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/loadtest_qps.py
"""
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os

# Windows 下 httpx 默认读系统代理（注册表）：Clash 开着时 127.0.0.1 回环
# 也会被劫持到代理 → 502 空响应（2026-11-16 实测复现，register/login 全 502）。
# 压测直连本机，绝不走代理——chat.py 的 trust_env=False 是同款原因。
os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

import httpx
from sqlalchemy import text

from app.database import engine

BASE = "http://127.0.0.1:8000"
USER_PW = "Lt123456"
N_USERS = 40       # 场景 1/2 各 40 线程（40 个用户）
N_LABS = 10        # 并行场景的实验室数
ITERS = 25         # 每线程请求数
SERIAL_ITERS = 180  # 串行天花板请求数（3 个日期 × 60 个 (lab,slot) 组合，全部成功）


def slots(lab):
    """开放时间内最多 6 个互不相交的整点时段"""
    oh, ch = int(lab["open_time"][:2]), int(lab["close_time"][:2])
    out = []
    for i in range(6):
        s, e = oh + 1 + i, oh + 2 + i
        if e > ch:
            break
        out.append((f"{s:02d}:00", f"{e:02d}:00"))
    return out


def pct(sorted_ms, p):
    if not sorted_ms:
        return 0
    return sorted_ms[int(len(sorted_ms) * p / 100)]


def report(name, lat_ms, n_ok, elapsed):
    lat_ms.sort()
    print(f"[{name}] 请求 {len(lat_ms)} 个  成功 {n_ok}  失败 {len(lat_ms) - n_ok}  耗时 {elapsed:.2f}s")
    print(f"         QPS={len(lat_ms) / elapsed:.1f}  "
          f"延迟 p50={pct(lat_ms, 50):.0f}ms  p95={pct(lat_ms, 95):.0f}ms  p99={pct(lat_ms, 99):.0f}ms")


def run_parallel(name, payloads_fn, n_threads, n_iters, tokens):
    """n_threads 个线程各打 n_iters 个请求，统计吞吐与延迟"""
    lat, n_ok = [], 0
    lock = threading.Lock()

    def worker(i):
        nonlocal n_ok
        tok = tokens[i % N_USERS]
        with httpx.Client(trust_env=False, timeout=60) as c:
            for _ in range(n_iters):
                t0 = time.perf_counter()
                r = c.post(f"{BASE}/api/booking", headers=tok, json=payloads_fn(i))
                dt = (time.perf_counter() - t0) * 1000
                with lock:
                    lat.append(dt)
                    if r.json().get("code") == 200:
                        n_ok += 1

    t0 = time.perf_counter()
    ts = [threading.Thread(target=worker, args=(i,)) for i in range(n_threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    report(name, lat, n_ok, time.perf_counter() - t0)


def main():
    d_tomorrow = (date.today() + timedelta(days=1)).isoformat()
    print(f"目标日期：{d_tomorrow}\n")

    # ---------- 预清理 + 注册 40 个压测账号 ----------
    with engine.connect() as c:
        c.execute(text(
            "DELETE b FROM booking b JOIN `user` u ON b.user_id = u.id "
            "WHERE u.account LIKE 'lt_user%'"))
        c.execute(text("DELETE FROM `user` WHERE account LIKE 'lt_user%'"))
        c.commit()
    tokens = []
    for i in range(1, N_USERS + 1):
        account = f"lt_user{i:03d}"
        httpx.post(f"{BASE}/api/auth/register", timeout=30,
                   json={"account": account, "password": USER_PW, "name": f"压测{i}"})
        r = httpx.post(f"{BASE}/api/auth/login", timeout=30,
                       json={"account": account, "password": USER_PW})
        tokens.append({"Authorization": f"Bearer {r.json()['data']['token']}"})
    print(f"[setup] {N_USERS} 个压测账号就绪")

    # ---------- 夹具：10 个实验室，各挑一台库存 ≥2 的设备 ----------
    labs = httpx.get(f"{BASE}/api/lab/student", params={"page": 1, "page_size": 100},
                     headers=tokens[0], timeout=30).json()["data"]["items"]
    labs_by_id = {l["id"]: l for l in labs}
    equips = []
    page = 1
    while True:
        batch = httpx.get(f"{BASE}/api/equipment/list",
                          params={"page": page, "page_size": 100},
                          headers=tokens[0], timeout=30).json()["data"]["items"]
        if not batch:
            break
        equips += batch
        page += 1
    pairs = []  # [(lab, equ, [(s,e)...], free_slot)]
    for lab in labs:
        if len(pairs) >= N_LABS:
            break
        candidates = [e for e in equips if e["lab_id"] == lab["id"] and e["quantity"] >= 2]
        ss = slots(lab)
        if candidates and len(ss) >= 2:
            pairs.append((lab, max(candidates, key=lambda e: e["quantity"]), ss, None))
    print(f"[setup] 夹具：{len(pairs)} 个实验室\n")

    def first_free_slot(lab, equ, date_):
        """挑第一个当前空闲的时段。固定首时段会撞真实预约（2026-11-16 实测：
        lab17 首时段被真实整间预约占用，场景 1 的 1000 请求全部被正确拒绝、
        成功数恒 0——夹具要测的是锁竞争路径，时段必须真的可约才有意义）"""
        for s, e in slots(lab):
            r = httpx.get(f"{BASE}/api/booking/availability", headers=tokens[0], timeout=30,
                          params={"lab_id": lab["id"], "equipment_id": equ["id"],
                                  "date": date_, "start_time": s, "end_time": e})
            try:
                if r.json().get("data", {}).get("available"):
                    return (s, e)
            except ValueError:
                continue
        return None

    for i, (lab, equ, ss, _) in enumerate(pairs):
        free = first_free_slot(lab, equ, d_tomorrow)
        if free is None:
            print(f"[setup] 警告：{lab['name']} 明天所有时段都被占用，跳过该夹具")
            pairs[i] = None
        else:
            pairs[i] = (lab, equ, ss, free)
    pairs = [p for p in pairs if p is not None]
    if not pairs:
        raise SystemExit("[setup] 明天没有任何可用时段，环境无法压测（真实预约占满）")

    # ---------- 场景 1：单实验室最坏情况 ----------
    lab0, equ0, ss0, free0 = pairs[0]
    s, e = free0
    print(f"[1] 单实验室最坏情况：{lab0['name']} / {equ0['name']} / {s}-{e}，40 线程 × 25 次")
    body = {"lab_id": lab0["id"], "equipment_id": equ0["id"],
            "book_date": d_tomorrow, "start_time": s, "end_time": e, "remark": None}
    run_parallel("单实验室", lambda i: body, 40, ITERS, tokens)

    # ---------- 场景 2：多实验室并行 ----------
    print(f"\n[2] 多实验室并行：{len(pairs)} 个实验室 × 4 线程 × {ITERS} 次，各打各的")
    bodies = []
    for lab, equ, ss, free in pairs:
        s, e = free
        bodies.append({"lab_id": lab["id"], "equipment_id": equ["id"],
                       "book_date": d_tomorrow, "start_time": s, "end_time": e, "remark": None})
    run_parallel("多实验室", lambda i: bodies[i % len(bodies)], 40, ITERS, tokens)

    # ---------- 场景 3：串行天花板（全部成功） ----------
    print(f"\n[3] 串行天花板：单线程 {SERIAL_ITERS} 次，轮换 10 实验室 × 时段（全部成功路径）")
    lat = []
    n_ok = 0
    t_start = time.perf_counter()
    with httpx.Client(trust_env=False, timeout=60) as c:
        for i in range(SERIAL_ITERS):
            lab, equ, ss, _free = pairs[i % len(pairs)]
            s, e = ss[(i // N_LABS) % len(ss)]
            tok = tokens[i % N_USERS]  # 每请求换用户：各实验室时段不对齐，
            # 同一用户会被一人一时段一单拦下（这是正确行为，不是后端 bug）
            # 每 60 个组合换一个日期，保证每个 (日期, lab, slot) 只约一次；
            # 从 D+4 起，避开场景 1/2 在明天各实验室首时段留下的占位残留
            d_book = (date.today() + timedelta(days=4 + i // 60)).isoformat()
            body = {"lab_id": lab["id"], "equipment_id": equ["id"],
                    "book_date": d_book, "start_time": s, "end_time": e, "remark": None}
            t0 = time.perf_counter()
            r = c.post(f"{BASE}/api/booking", headers=tok, json=body)
            lat.append((time.perf_counter() - t0) * 1000)
            if r.json().get("code") == 200:
                n_ok += 1
    report("串行天花板", lat, n_ok, time.perf_counter() - t_start)

    # ---------- 清理 ----------
    with engine.connect() as c:
        c.execute(text(
            "DELETE b FROM booking b JOIN `user` u ON b.user_id = u.id "
            "WHERE u.account LIKE 'lt_user%'"))
        c.execute(text("DELETE FROM `user` WHERE account LIKE 'lt_user%'"))
        c.commit()
        left = c.execute(text(
            "SELECT COUNT(*) FROM booking b JOIN `user` u ON b.user_id = u.id "
            "WHERE u.account LIKE 'lt_user%'")).scalar()
    print(f"\n[cleanup] 压测账号与预约已删除，残留：{left}")


if __name__ == "__main__":
    main()

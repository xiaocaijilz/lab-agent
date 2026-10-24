"""② 压测复现超卖：用线程屏障同时放行 N 个预约请求，复现"先查后插、无锁"的竞态

四个场景（全部约明天；每场景跑多轮、轮次用互不相交的时段互不污染；
开头先预清理 + 跑完再清理，防止上次崩溃残留的行把库存占满、掩盖竞态）：
  A 设备库存超卖：库存 2 台的设备，30 并发（30 个不同用户）×3 轮 → 期望 DB 行数 > 2
  B 一人一时段一单被绕过：同一用户 25 并发同一条 ×3 轮 → 期望该用户该时段行数 > 1
    （选库存 ≥25 的设备，c1 不会先拦，用户级规则是唯一上限，信号干净）
  C 整间互斥被绕过：25 并发整间同一实验室同时段 ×3 轮 → 期望行数 > 1
  D 聚合容量超卖：容量 30 的实验室，80 并发约同一设备 → 期望行数 > 30

为什么线程 + threading.Barrier 就够（不需要 JMeter）：
  复现竞态的关键是"所有请求同时通过 SELECT 检查、再一起 INSERT"，
  Barrier 保证同一时刻发枪；结果以数据库实际行数为准，和压测工具无关。
  连接必须在 barrier 前建好并预热（否则 TCP 握手把到达时间摊开几十毫秒，
  前面的请求整个跑完了后面的还没到——竞态被串行化，就复现不出来了）。

用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/loadtest_oversell.py
"""
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from sqlalchemy import text

from app.database import engine

BASE = "http://127.0.0.1:8000"
USER_PW = "Lt123456"
N_USERS = 140  # A 30 + B 1 + C 25 + D 80，留余量


def slots(lab, n=6):
    """从开放时间算出 n 个互不相交的整点时段：open+1 起每小时一段"""
    oh, ch = int(lab["open_time"][:2]), int(lab["close_time"][:2])
    out = []
    for i in range(n):
        s, e = oh + 1 + i, oh + 2 + i
        if e > ch:
            break
        out.append((f"{s:02d}:00", f"{e:02d}:00"))
    return out


def db_rows(book_date, start, end, lab_id, equ_id=None, user_id=None):
    """该时段该维度 status 1/2 的行数（超卖以库内实际行数为准）"""
    cond = ["book_date = :d", "status IN (1,2)", "start_time < :e", "end_time > :s",
            "lab_id = :l"]
    params = {"d": book_date, "e": end, "s": start, "l": lab_id}
    if equ_id is not None:
        cond.append("equipment_id = :eq")
        params["eq"] = equ_id
    if user_id is not None:
        cond.append("user_id = :u")
        params["u"] = user_id
    with engine.connect() as c:
        return c.execute(text(f"SELECT COUNT(*) FROM booking WHERE {' AND '.join(cond)}"),
                         params).scalar()


def main():
    d_tomorrow = (date.today() + timedelta(days=1)).isoformat()
    print(f"目标日期：{d_tomorrow}\n")

    # ---------- 预清理：上次崩溃可能残留 lt_ 账号和预约（会占满库存，掩盖竞态） ----------
    with engine.connect() as c:
        c.execute(text(
            "DELETE b FROM booking b JOIN `user` u ON b.user_id = u.id "
            "WHERE u.account LIKE 'lt_user%'"))
        c.execute(text("DELETE FROM `user` WHERE account LIKE 'lt_user%'"))
        c.commit()
    print("[setup] 预清理完成（已删除残留的 lt_ 账号与预约）")

    # ---------- 注册/登录测试账号（lt_ 前缀，清理时按前缀删） ----------
    tokens = []
    for i in range(1, N_USERS + 1):
        account = f"lt_user{i:03d}"
        httpx.post(f"{BASE}/api/auth/register", timeout=30,
                   json={"account": account, "password": USER_PW, "name": f"压测{i}"})
        r = httpx.post(f"{BASE}/api/auth/login", timeout=30,
                       json={"account": account, "password": USER_PW})
        tokens.append({"Authorization": f"Bearer {r.json()['data']['token']}"})
    print(f"[setup] {N_USERS} 个压测账号就绪")

    # ---------- 发现夹具 ----------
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

    # A：库存最小的设备（qty=2），所在实验室窗口 ≥ 6 小时（A 用 3 个时段 + C 用 3 个）
    equ_a = next(e for e in sorted(equips, key=lambda x: x["quantity"])
                 if e["quantity"] >= 2 and len(slots(labs_by_id[e["lab_id"]])) >= 6)
    lab_a = labs_by_id[equ_a["lab_id"]]
    # D：容量 30 优先的实验室里"数量 ≥ 容量"的工位设备——c1 不先拦，
    # 聚合容量（=容量）才是唯一上限，超卖信号最干净
    lab_d = equ_d = None
    for lab in sorted(labs, key=lambda l: abs(l["capacity"] - 30)):
        big = [e for e in equips if e["lab_id"] == lab["id"] and e["quantity"] >= lab["capacity"]]
        if big and len(slots(lab)) >= 2:
            lab_d = lab
            equ_d = max(big, key=lambda e: e["quantity"])
            break
    # B：库存 ≥ 25 的设备（25 并发下 c1 不会先拦，用户级规则是唯一上限），
    # 换一个实验室（别和 A/D 混在同一个房间），窗口 ≥ 4 小时
    equ_b = next(e for e in sorted(equips, key=lambda x: -x["quantity"])
                 if e["quantity"] >= 25
                 and e["lab_id"] not in (lab_a["id"], lab_d["id"])
                 and len(slots(labs_by_id[e["lab_id"]])) >= 4)
    lab_b = labs_by_id[equ_b["lab_id"]]
    sa, sb, sd = slots(lab_a), slots(lab_b), slots(lab_d)
    print(f"[setup] A 设备={equ_a['name']}（库存 {equ_a['quantity']}，{lab_a['name']}）")
    print(f"[setup] B 设备={equ_b['name']}（库存 {equ_b['quantity']}，{lab_b['name']}）")
    print(f"[setup] D 设备={equ_d['name']}（库存 {equ_d['quantity']}，{lab_d['name']} 容量 {lab_d['capacity']}）\n")

    # ---------- 并发 helper：连接预热 + barrier 同时发枪 ----------
    def fire(n_workers, payloads):
        """n_workers 个请求同时发出；payloads 按线程序号给 (token, body)。返回 (200数, 400数, 耗时秒)

        关键：httpx.Client 必须在 barrier 之前建好并预热（先打一个 GET 把 TCP
        连接建立起来），否则发枪后各线程才做 TCP 握手，到达时间被摊开几十毫秒，
        前面的请求整个跑完了后面的还没到——竞态就复现不出来了。
        """
        barrier = threading.Barrier(n_workers)
        results = [None] * n_workers
        clients = [httpx.Client(trust_env=False, timeout=60) for _ in range(n_workers)]

        def worker(i):
            tok, body = payloads[i]
            # 预热连接（响应内容不关心，只为完成 TCP + HTTP 握手）
            try:
                clients[i].get(f"{BASE}/api/lab/student", params={"page": 1, "page_size": 1},
                               headers=tok)
            except Exception:
                pass  # 预热失败也照样发枪，别把 barrier 卡死
            barrier.wait()  # 全部就位后同时发枪
            r = clients[i].post(f"{BASE}/api/booking", headers=tok, json=body)
            results[i] = r.json().get("code")

        t0 = time.perf_counter()
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(n_workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - t0
        for cl in clients:
            cl.close()
        ok = sum(1 for c in results if c == 200)
        bad = sum(1 for c in results if c == 400)
        return ok, bad, elapsed

    summary = {}

    # ========== A. 设备库存超卖 ==========
    a_max = 0
    for attempt, (sA, eA) in enumerate(sa[:3]):
        print(f"[A{attempt + 1}] 设备库存：{equ_a['name']}（库存 {equ_a['quantity']}）30 并发，时段 {sA}-{eA}")
        payloads = [(tokens[i], {"lab_id": lab_a["id"], "equipment_id": equ_a["id"],
                                 "book_date": d_tomorrow, "start_time": sA, "end_time": eA,
                                 "remark": None}) for i in range(30)]
        ok, bad, el = fire(30, payloads)
        rows = db_rows(d_tomorrow, sA, eA, lab_a["id"], equ_a["id"])
        oversell = rows - equ_a["quantity"]
        a_max = max(a_max, oversell)
        print(f"  200={ok}  400={bad}  耗时 {el:.2f}s  DB 行数={rows}（库存上限 {equ_a['quantity']}）"
              + (f"  ⚠ 超卖 {oversell} 条" if oversell > 0 else "  未超卖"))
    summary["A 设备库存"] = a_max

    # ========== B. 一人一时段一单被绕过 ==========
    with engine.connect() as c:
        uid = c.execute(text("SELECT id FROM `user` WHERE account = 'lt_user031'")).scalar()
    b_max = 0
    for attempt, (sB, eB) in enumerate(sb[:3]):
        print(f"\n[B{attempt + 1}] 一人一时段一单：用户 lt_user031 25 并发，时段 {sB}-{eB}")
        payloads = [(tokens[30], {"lab_id": lab_b["id"], "equipment_id": equ_b["id"],
                                  "book_date": d_tomorrow, "start_time": sB, "end_time": eB,
                                  "remark": None}) for _ in range(25)]
        ok, bad, el = fire(25, payloads)
        rows = db_rows(d_tomorrow, sB, eB, lab_b["id"], equ_b["id"], user_id=uid)
        b_max = max(b_max, rows - 1)
        print(f"  200={ok}  400={bad}  耗时 {el:.2f}s  该用户该时段行数={rows}（上限 1）"
              + (f"  ⚠ 超卖 {rows - 1} 条" if rows > 1 else "  未超卖"))
    summary["B 一人一时段一单"] = b_max

    # ========== C. 整间互斥被绕过 ==========
    c_max = 0
    for attempt, (sC, eC) in enumerate(sa[3:6]):
        print(f"\n[C{attempt + 1}] 整间互斥：{lab_a['name']} 25 并发整间，时段 {sC}-{eC}")
        payloads = [(tokens[31 + i], {"lab_id": lab_a["id"], "equipment_id": None,
                                      "book_date": d_tomorrow, "start_time": sC, "end_time": eC,
                                      "remark": None}) for i in range(25)]
        ok, bad, el = fire(25, payloads)
        rows = db_rows(d_tomorrow, sC, eC, lab_a["id"], equ_id=None)
        c_max = max(c_max, rows - 1)
        print(f"  200={ok}  400={bad}  耗时 {el:.2f}s  DB 整间行数={rows}（上限 1）"
              + (f"  ⚠ 超卖 {rows - 1} 条" if rows > 1 else "  未超卖"))
    summary["C 整间互斥"] = c_max

    # ========== D. 聚合容量超卖 ==========
    sD, eD = sd[0]
    print(f"\n[D] 聚合容量：{lab_d['name']}（容量 {lab_d['capacity']}）80 并发约 {equ_d['name']}，时段 {sD}-{eD}")
    payloads = [(tokens[56 + i], {"lab_id": lab_d["id"], "equipment_id": equ_d["id"],
                                  "book_date": d_tomorrow, "start_time": sD, "end_time": eD,
                                  "remark": None}) for i in range(80)]
    ok, bad, el = fire(80, payloads)
    rows = db_rows(d_tomorrow, sD, eD, lab_d["id"], equ_id=None)
    oversell = rows - lab_d["capacity"]
    summary["D 聚合容量"] = oversell
    print(f"  200={ok}  400={bad}  耗时 {el:.2f}s  DB 设备预约行数={rows}（容量上限 {lab_d['capacity']}）"
          + (f"  ⚠ 超卖 {oversell} 条" if oversell > 0 else "  未超卖"))

    # ---------- 汇总 ----------
    print("\n========== 汇总（各场景最大超卖数） ==========")
    for k, v in summary.items():
        print(f"  {k}：{'⚠ 超卖 ' + str(v) + ' 条' if v > 0 else '未复现超卖'}")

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

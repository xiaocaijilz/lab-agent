"""预约冲突矩阵验证脚本（① 阶段验证清单 1~10）

前置条件：Java 后端在 8000（预约/设备/用户 API）；数据库可直连
（本脚本直接插库造临时 admin、结束后直接删库清理测试数据）。

用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/verify_booking_matrix.py

策略：
  - 注册 50 个一次性学生账号 vuser01~50（已存在则直接登录）；
  - 临时 admin（vadmin_tmp）直接插库，bcrypt 12 轮与 Java PasswordUtil 同款，
    跑完连人带预约一起删，不留垃圾数据；
  - 夹具自动发现：equ3 = 库存最小的设备（所在实验室容量 ≥ 库存+1、
    另有其他设备、开放窗口 ≥ 7 小时）；lab24 = 容量 24 且有 ≥2 台库存
    ≥12 设备的实验室；
  - 所有断言自动判定，最后打印汇总；清理放在 finally 里总是执行。
"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bcrypt
import httpx
from sqlalchemy import text

from app.database import engine

BASE = "http://127.0.0.1:8000"
N_USERS = 50
ADMIN_ACCOUNT, ADMIN_PASSWORD = "vadmin_tmp", "Vadmin123456"
USER_PW = "Vtest123456"

PASS = FAIL = SKIP = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


def skip(name, why):
    global SKIP
    SKIP += 1
    print(f"  SKIP {name}  （{why}）")


def slots(lab, n=7):
    """从开放时间算出 n 个互不相交的整点时段：open+1 起每小时一段"""
    oh, ch = int(lab["open_time"][:2]), int(lab["close_time"][:2])
    out = []
    for i in range(n):
        s, e = oh + 1 + i, oh + 2 + i
        if e > ch:
            break
        out.append((f"{s:02d}:00", f"{e:02d}:00"))
    return out


def main():
    global PASS, FAIL, SKIP
    d_tomorrow = (date.today() + timedelta(days=1)).isoformat()
    d_day_after = (date.today() + timedelta(days=2)).isoformat()

    created_bookings = []  # 所有测试预约 id，清理用
    temp_equip_id = None
    admin_id = None

    client = httpx.Client(trust_env=False)  # 别走系统代理（本机代理会绕一圈）

    try:
        # ---------- 0. 造临时 admin（bcrypt 12 轮，对齐 Java PasswordUtil） ----------
        with engine.connect() as conn:
            h = bcrypt.hashpw(ADMIN_PASSWORD.encode(), bcrypt.gensalt(rounds=12)).decode()
            conn.execute(
                text("DELETE FROM `user` WHERE account = :a"), {"a": ADMIN_ACCOUNT}
            )
            conn.execute(
                text(
                    "INSERT INTO `user` (account, password, name, role, status, create_time, update_time) "
                    "VALUES (:a, :p, '临时验证管理员', 'admin', 1, NOW(), NOW())"
                ),
                {"a": ADMIN_ACCOUNT, "p": h},
            )
            conn.commit()
            admin_id = conn.execute(
                text("SELECT id FROM `user` WHERE account = :a"), {"a": ADMIN_ACCOUNT}
            ).scalar()
        print(f"[setup] 临时 admin 已插入（id={admin_id}）")

        # ---------- 1. 注册/登录 50 个学生账号 ----------
        tokens = []
        for i in range(1, N_USERS + 1):
            account = f"vuser{i:02d}"
            client.post(
                f"{BASE}/api/auth/register",
                json={"account": account, "password": USER_PW, "name": f"验证{i}"},
            )  # 已存在返回 400，忽略
            r = client.post(
                f"{BASE}/api/auth/login",
                json={"account": account, "password": USER_PW},
            )
            tokens.append({"Authorization": f"Bearer {r.json()['data']['token']}"})
        print(f"[setup] {N_USERS} 个学生账号就绪")

        admin_login = client.post(
            f"{BASE}/api/auth/login",
            json={"account": ADMIN_ACCOUNT, "password": ADMIN_PASSWORD},
        ).json()["data"]["token"]
        admin_h = {"Authorization": f"Bearer {admin_login}"}
        print("[setup] 临时 admin 登录成功")

        # ---------- 2. 发现夹具 ----------
        labs = client.get(
            f"{BASE}/api/lab/student", params={"page": 1, "page_size": 100}, headers=tokens[0]
        ).json()["data"]["items"]
        labs_by_id = {l["id"]: l for l in labs}
        equips = []
        page = 1
        while True:
            batch = client.get(
                f"{BASE}/api/equipment/list",
                params={"page": page, "page_size": 100},
                headers=tokens[0],
            ).json()["data"]["items"]
            if not batch:
                break
            equips += batch
            page += 1
        eq_by_lab = {}
        for e in equips:
            eq_by_lab.setdefault(e["lab_id"], []).append(e)

        # lab24：容量接近 24 优先，需 ≥2 台库存 ≥12 的设备、窗口 ≥ 7 小时
        lab24 = None
        for lab in sorted(labs, key=lambda l: abs(l["capacity"] - 24)):
            eqs = eq_by_lab.get(lab["id"], [])
            big = sorted((e for e in eqs if e["quantity"] >= 12),
                         key=lambda x: -x["quantity"])
            # 两台设备的可填数（库存-1 各）要凑得出"容量"条预约，否则到不了聚合容量边界
            if (lab["capacity"] >= 20 and len(big) >= 2
                    and big[0]["quantity"] + big[1]["quantity"] >= lab["capacity"] + 2
                    and len(slots(lab)) >= 7):
                lab24 = lab
                equ_x, equ_y = big[0], big[1]
                break
        if not lab24:
            skip("夹具 lab24", "没有容量 ≥20 且含 2 台库存 ≥12 设备的实验室")
            lab24 = None

        # labA：库存最小的设备所在实验室（容量 ≥ 库存+1、另有其他设备、窗口 ≥ 7）
        lab_a = equ_3 = equ_z = None
        for e in sorted(equips, key=lambda x: x["quantity"]):
            lab = labs_by_id.get(e["lab_id"])
            if lab is None:
                continue
            others = [x for x in eq_by_lab.get(e["lab_id"], []) if x["id"] != e["id"]]
            if not others:
                continue
            if lab["capacity"] < e["quantity"] + 1:
                continue
            if len(slots(lab)) < 7:
                continue
            lab_a, equ_3, equ_z = lab, e, others[0]
            break
        print(
            f"[setup] labA={lab_a['name']}（容量 {lab_a['capacity']}）"
            f" equ3={equ_3['name']}（库存 {equ_3['quantity']}） equZ={equ_z['name']}"
            + (f" lab24={lab24['name']}（容量 {lab24['capacity']}）"
               f" equX={equ_x['name']} equY={equ_y['name']}" if lab24 else " lab24=无")
        )

        sa = slots(lab_a)
        s24 = slots(lab24) if lab24 else []

        # ---------- 预约 helper ----------
        def book(tok, lab_id, equ_id, d, s, e):
            r = client.post(
                f"{BASE}/api/booking",
                headers=tok,
                json={
                    "lab_id": lab_id,
                    "equipment_id": equ_id,
                    "book_date": d,
                    "start_time": s,
                    "end_time": e,
                    "remark": None,
                },
            )
            j = r.json()
            return j.get("code"), (j.get("message") or ""), ((j.get("data") or {}).get("id"))

        def expect_ok(tok, lab_id, equ_id, d, s, e, name):
            code, msg, bid = book(tok, lab_id, equ_id, d, s, e)
            check(name, code == 200, f"实际 code={code} msg={msg}")
            if code == 200:
                created_bookings.append(bid)
            return bid

        def expect_fail(tok, lab_id, equ_id, d, s, e, name, frag):
            code, msg, bid = book(tok, lab_id, equ_id, d, s, e)
            check(name, code == 400 and frag in msg, f"实际 code={code} msg={msg}")

        # ========== 1. 设备库存：库存 q 台，第 q+1 条拒绝 ==========
        q = equ_3["quantity"]
        print("\n[1] 设备库存（库存 %d 台）" % q)
        for i in range(q):
            expect_ok(tokens[i], lab_a["id"], equ_3["id"], d_tomorrow, *sa[0],
                      f"第 {i + 1} 条预约 → 200")
        expect_fail(tokens[q], lab_a["id"], equ_3["id"], d_tomorrow, *sa[0],
                    f"第 {q + 1} 条（不同用户）→ 400 已约满",
                    f"已被约满（库存 {q} 台）")

        # ========== 2. 一人一时段一单 ==========
        print("\n[2] 一人一时段一单")
        expect_ok(tokens[0], lab_a["id"], equ_3["id"], d_tomorrow, *sa[1],
                  "u01 约 equ3 @S2 → 200")
        expect_fail(tokens[0], lab_a["id"], equ_3["id"], d_tomorrow, *sa[1],
                    "同用户同设备同 S2 → 400", "同一时段只能有一条有效预约")
        expect_fail(tokens[0], lab_a["id"], equ_z["id"], d_tomorrow, *sa[1],
                    "同用户换一台设备同 S2 → 400", "同一时段只能有一条有效预约")
        expect_fail(tokens[0], lab_a["id"], None, d_tomorrow, *sa[1],
                    "同用户整间 labA 同 S2 → 400", "同一时段只能有一条有效预约")
        if lab24:
            # 用户级校验只看时段重叠、与实验室无关：找一个与 labA S2 重叠的
            # lab24 时段（两实验室开放时间不同时，固定取 s24[1] 可能并不重叠）
            ov = next(((s, e) for s, e in s24 if s < sa[1][1] and e > sa[1][0]), None)
            if ov:
                expect_fail(tokens[0], lab24["id"], None, d_tomorrow, ov[0], ov[1],
                            "同用户换实验室（时段与 S2 重叠）→ 400", "同一时段只能有一条有效预约")
            else:
                skip("同用户换实验室组合", "lab24 没有与 labA S2 重叠的时段")
        expect_ok(tokens[0], lab_a["id"], equ_3["id"], d_tomorrow, *sa[2],
                  "首尾相接 S3（S3.start == S2.end）→ 200")

        # ========== 3. 聚合容量：lab24 设备预约合计 ≤ 容量 ==========
        if lab24:
            cap = lab24["capacity"]
            print("\n[3] 聚合容量（%s，容量 %d）" % (lab24["name"], cap))
            u = q + 1
            # 每台设备的填充数必须 < 自身库存（否则先撞 c1 已约满，到不了 c2 聚合容量），
            # 两台合计恰好填到 cap 条，第 cap+1 条撞聚合容量
            n_x = min(cap // 2, equ_x["quantity"] - 1)
            n_y = min(cap - n_x, equ_y["quantity"] - 1)
            n_x = cap - n_y
            if n_x + n_y >= cap:
                for i in range(n_x):
                    expect_ok(tokens[u + i], lab24["id"], equ_x["id"], d_tomorrow, *s24[3],
                              f"equX 第 {i + 1} 条 → 200")
                for i in range(n_y):
                    expect_ok(tokens[u + n_x + i], lab24["id"], equ_y["id"], d_tomorrow, *s24[3],
                              f"equY 第 {i + 1} 条 → 200")
            else:
                skip("聚合容量填满", "两台设备可填数合计不足容量")
            expect_fail(tokens[u + cap], lab24["id"], equ_x["id"], d_tomorrow, *s24[3],
                        f"合计 {cap} 条后第 {cap + 1} 条 → 400 容量已满",
                        f"可容纳人数已满（容量 {cap} 人）")
            last_item3_user = u + cap
        else:
            last_item3_user = q

        # ========== 4. 互斥 A：整间后不可约设备 ==========
        if lab24:
            print("\n[4] 互斥 A（整间 → 设备）")
            u = last_item3_user + 1
            expect_ok(tokens[u], lab24["id"], None, d_tomorrow, *s24[4],
                      "整间 lab24 @S5 → 200")
            expect_fail(tokens[u + 1], lab24["id"], equ_x["id"], d_tomorrow, *s24[4],
                        "同 S5 约 equX → 400 已被整间", "已被整间预约")
            next_u = u + 2
        else:
            next_u = last_item3_user + 1

        # ========== 5. 互斥 B：设备后不可整间 ==========
        print("\n[5] 互斥 B（设备 → 整间）")
        expect_ok(tokens[next_u], lab_a["id"], equ_3["id"], d_tomorrow, *sa[5],
                  "约 equ3 @S6 → 200")
        expect_fail(tokens[next_u + 1], lab_a["id"], None, d_tomorrow, *sa[5],
                    "同 S6 整间 labA → 400 有设备已被预约", "有设备已被预约")
        u_cancel = next_u  # S6 的 equ3 预约，item 8 用

        # ========== 6. 实验室 vs 实验室（回归原文案） ==========
        if lab24:
            print("\n[6] 实验室 vs 实验室")
            u = next_u + 2
            expect_ok(tokens[u], lab24["id"], None, d_tomorrow, *s24[6],
                      "整间 lab24 @S7 → 200")
            expect_fail(tokens[u + 1], lab24["id"], None, d_tomorrow, *s24[6],
                        "同 S7 再整间 lab24 → 400 原文案", "该时段已被预约")
            next_u = u + 2
        else:
            next_u = next_u + 2

        # ========== 7. 互不影响回归 ==========
        print("\n[7] 互不影响回归")
        expect_ok(tokens[next_u], lab_a["id"], equ_3["id"], d_day_after, *sa[0],
                  "跨天：D+1 同 S1 约 equ3 → 200")
        expect_ok(tokens[next_u + 1], lab_a["id"], None, d_tomorrow, *sa[6],
                  "不同实验室：labA @S7 整间 → 200")
        expect_ok(tokens[next_u + 2], lab_a["id"], equ_z["id"], d_tomorrow, *sa[0],
                  "不同设备独立：equ3 满员后同 S1 约 equZ → 200")
        next_u = next_u + 3

        # ========== 8. 取消释放占位（回归） ==========
        print("\n[8] 取消释放占位")
        # 精确方式：查 u_cancel 自己的列表，找到 S6 那条再取消
        my_list = client.get(
            f"{BASE}/api/booking/my", params={"page": 1, "page_size": 100},
            headers=tokens[u_cancel],
        ).json()["data"]["items"]
        s6_row = next(
            (b for b in my_list
             if b["start_time"] == sa[5][0] and b["end_time"] == sa[5][1]), None)
        check("u_cancel 在 S6 有预约", s6_row is not None, f"实际 {my_list}")
        if s6_row:
            r_c = client.post(
                f"{BASE}/api/booking/{s6_row['id']}/cancel", headers=tokens[u_cancel]
            ).json()
            check("取消 S6 预约 → 200", r_c.get("code") == 200, f"实际 {r_c}")
            created_bookings.remove(s6_row["id"])
            expect_ok(tokens[next_u], lab_a["id"], equ_3["id"], d_tomorrow, *sa[5],
                      "取消后新人约同 S6 equ3 → 200")

        # ========== 9. 设备数量 ≤ 实验室容量（admin） ==========
        print("\n[9] 设备数量校验")
        cap = lab_a["capacity"]
        r = client.post(
            f"{BASE}/api/equipment",
            headers=admin_h,
            json={"lab_id": lab_a["id"], "name": "临时数量校验设备", "spec": "x",
                  "quantity": cap + 1, "description": "", "img": None},
        ).json()
        check("创建 quantity=容量+1 → 400",
              r.get("code") == 400 and f"不能超过实验室容量（{cap} 台）" in (r.get("message") or ""),
              f"实际 {r.get('code')} {r.get('message')}")
        r = client.post(
            f"{BASE}/api/equipment",
            headers=admin_h,
            json={"lab_id": lab_a["id"], "name": "临时数量校验设备", "spec": "x",
                  "quantity": cap, "description": "", "img": None},
        ).json()
        check("创建 quantity=容量 → 200", r.get("code") == 200, f"实际 {r.get('code')} {r.get('message')}")
        temp_equip_id = (r.get("data") or {}).get("id")
        if temp_equip_id:
            r = client.put(
                f"{BASE}/api/equipment/{temp_equip_id}",
                headers=admin_h,
                json={"quantity": cap + 1},
            ).json()
            check("编辑 quantity=容量+1 → 400",
                  r.get("code") == 400 and f"不能超过实验室容量（{cap} 台）" in (r.get("message") or ""),
                  f"实际 {r.get('code')} {r.get('message')}")

        # ========== 10. 审核流回归 + 我的列表 ==========
        print("\n[10] 审核流回归")
        approve_id = created_bookings[0]  # u01 的 S1 equ3 预约
        r = client.post(
            f"{BASE}/api/booking/{approve_id}/approve", headers=admin_h).json()
        check("approve → 200", r.get("code") == 200, f"实际 {r}")
        r = client.get(
            f"{BASE}/api/booking/admin/list",
            params={"page": 1, "page_size": 100, "status": 2}, headers=admin_h).json()
        ids2 = {b["id"] for b in (r.get("data") or {}).get("items", [])}
        check("admin list status=2 含该条", approve_id in ids2, f"实际 {ids2}")
        r = client.post(
            f"{BASE}/api/booking/{approve_id}/cancel", headers=tokens[0]).json()
        check("本人取消已通过预约 → 200", r.get("code") == 200, f"实际 {r}")
        created_bookings.remove(approve_id)
        r = client.post(
            f"{BASE}/api/booking/{created_bookings[1]}/reject", headers=admin_h).json()
        check("reject → 200", r.get("code") == 200, f"实际 {r}")
        r = client.get(
            f"{BASE}/api/booking/my", params={"page": 1, "page_size": 100},
            headers=tokens[0]).json()
        check("我的预约列表 → 200 且非空",
              r.get("code") == 200 and len((r.get("data") or {}).get("items", [])) > 0,
              f"实际 {r.get('code')}")

    except Exception as e:  # noqa: BLE001 —— 异常也要走 finally 清理
        global FAIL
        FAIL += 1
        import traceback
        traceback.print_exc()
    finally:
        # ---------- 清理：删测试预约、测试用户、临时 admin、临时设备 ----------
        # ㉔ 补：审核通过/拒绝会落 notification 表（㉓ 双通道），notification.booking_id
        # 外键 RESTRICT 会挡 booking 删除——必须先删通知再删预约再删用户
        with engine.connect() as conn:
            if temp_equip_id:
                conn.execute(text("DELETE FROM equipment WHERE id = :i"),
                             {"i": temp_equip_id})
            conn.execute(text(
                "DELETE n FROM notification n JOIN booking b ON n.booking_id = b.id "
                "JOIN `user` u ON b.user_id = u.id "
                "WHERE u.account LIKE 'vuser%' OR u.account = :a"),
                {"a": ADMIN_ACCOUNT})
            conn.execute(text(
                "DELETE b FROM booking b JOIN `user` u ON b.user_id = u.id "
                "WHERE u.account LIKE 'vuser%' OR u.account = :a"),
                {"a": ADMIN_ACCOUNT})
            conn.execute(text(
                "DELETE FROM `user` WHERE account LIKE 'vuser%' OR account = :a"),
                {"a": ADMIN_ACCOUNT})
            conn.commit()
            left = conn.execute(text(
                "SELECT COUNT(*) FROM booking b JOIN `user` u ON b.user_id = u.id "
                "WHERE u.account LIKE 'vuser%'")).scalar()
            print(f"\n[cleanup] 测试预约/用户/临时 admin 已删除，残留测试预约：{left}")

        print(f"\n===== 结果：PASS {PASS} / FAIL {FAIL} / SKIP {SKIP} =====")
        sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()

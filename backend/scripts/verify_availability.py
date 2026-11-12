"""可预约性查询接口验证脚本（⑤ GET /api/booking/availability）

前置条件：Java 后端在 8000（新接口 + 预约/设备 API）；数据库可直连
（本脚本直接插库清理测试数据，与 verify_booking_matrix.py 同款策略）。

用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/verify_availability.py

策略：
  - 注册一次性学生账号 avu01~20（已存在则直接登录）；
  - 夹具自动发现：lab = 容量 ≥ 库存+1（equ 能填到 c1 边界）、有第二台设备、
    开放窗口 ≥ 7 小时的实验室；equ = 其中库存最小的设备；
  - 15 个用例覆盖接口的全部 rule 分支：可用/停用边界、时间边界、五规则矩阵、
    错误信封、未登录、报修联动（repair_open）；
  - 所有断言自动判定，最后打印汇总；清理放在 finally 里总是执行。
"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from sqlalchemy import text

from app.database import engine

BASE = "http://127.0.0.1:8000"
N_USERS = 20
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


def find_free_date(conn, lab_id: int, horizon: int = 30):
    """㉖ 夹具自愈：从明天起扫描 horizon 天，找该实验室"当天无任何有效预约
    （status 1/2）"的日期。固定 today+7 会被真实存量预约压住夹具时段
    （2026-11-11 #1654、2026-11-12 #1778/#1658 连续两天打地鼠）；
    保守策略（当天有预约就跳过）换确定性，夹具本来只需要"干净的一天"。"""
    for i in range(1, horizon + 1):
        d = (date.today() + timedelta(days=i)).isoformat()
        n = conn.execute(text(
            "SELECT COUNT(*) FROM booking WHERE lab_id=:l AND book_date=:d"
            " AND status IN (1,2)"), {"l": lab_id, "d": d}).scalar()
        if n == 0:
            return d
    return None


def main():
    global PASS, FAIL, SKIP
    d_yesterday = (date.today() - timedelta(days=1)).isoformat()

    created_bookings = []  # 所有测试预约 id，清理用
    client = httpx.Client(trust_env=False)  # 别走系统代理（本机代理会绕一圈）

    try:
        # ---------- 0. 注册/登录学生账号 ----------
        tokens = []
        for i in range(1, N_USERS + 1):
            account = f"avu{i:02d}"
            client.post(
                f"{BASE}/api/auth/register",
                json={"account": account, "password": USER_PW, "name": f"可用性验证{i}"},
            )  # 已存在返回 400，忽略
            r = client.post(
                f"{BASE}/api/auth/login",
                json={"account": account, "password": USER_PW},
            )
            tokens.append({"Authorization": f"Bearer {r.json()['data']['token']}"})
        print(f"[setup] {N_USERS} 个学生账号就绪")

        # ---------- 1. 发现夹具 ----------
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

        # lab：容量 ≥ 库存+1（equ 能一路约到 c1 库存边界而不先撞 c2 容量）、
        # 有第二台设备（c2 聚合容量测试的补充填充）、开放窗口 ≥ 7 小时、
        # 库存别太大（填充 @S2 需要 q 个用户）
        lab_l = equ_e = equ_z = None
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
            if e["quantity"] + 3 > N_USERS:
                continue
            lab_l, equ_e, equ_z = lab, e, others[0]
            break
        if not lab_l:
            print("[setup] 没有满足条件的夹具，无法继续")
            sys.exit(2)
        print(f"[setup] lab={lab_l['name']}（容量 {lab_l['capacity']}）"
              f" equ={equ_e['name']}（库存 {equ_e['quantity']}） equ2={equ_z['name']}")

        sa = slots(lab_l)
        s1, s2, s3, s4, s5, s6 = sa[0], sa[1], sa[2], sa[3], sa[4], sa[5]
        q = equ_e["quantity"]
        cap = lab_l["capacity"]

        # ㉖ 夹具日期动态发现：避开真实存量预约（固定 today+7 连续两天被打地鼠）
        with engine.connect() as conn:
            d_test = find_free_date(conn, lab_l["id"])
        if not d_test:
            print("[setup] 未来 30 天该实验室每天都有预约，无法继续")
            sys.exit(2)
        print(f"[setup] 夹具日期={d_test}（该实验室当天无有效预约）")

        # ---------- 预约 / 可用性查询 helper ----------
        def book(tok, equ_id, d, s, e):
            r = client.post(
                f"{BASE}/api/booking",
                headers=tok,
                json={
                    "lab_id": lab_l["id"],
                    "equipment_id": equ_id,
                    "book_date": d,
                    "start_time": s,
                    "end_time": e,
                    "remark": None,
                },
            )
            j = r.json()
            return j.get("code"), (j.get("message") or ""), ((j.get("data") or {}).get("id"))

        def book_ok(tok, equ_id, d, s, e, name):
            code, msg, bid = book(tok, equ_id, d, s, e)
            check(name, code == 200, f"实际 code={code} msg={msg}")
            if code == 200:
                created_bookings.append(bid)
            return bid

        def avail(tok, equ_id, d, s, e):
            """调可用性接口，返回 (http_code, body_json)"""
            r = client.get(
                f"{BASE}/api/booking/availability",
                headers=tok,
                params={
                    "lab_id": lab_l["id"],
                    "equipment_id": equ_id,
                    "date": d,
                    "start_time": s,
                    "end_time": e,
                },
            )
            return r.status_code, (r.json() if r.status_code == 200 else None)

        def expect_rule(tok, equ_id, d, s, e, name, rule, frag=None, extra=None):
            """断言 200 + available=false + 指定 rule（+reason 片段 / data 字段）"""
            code, body = avail(tok, equ_id, d, s, e)
            ok = (
                code == 200
                and body is not None
                and body.get("code") == 200
                and (body.get("data") or {}).get("available") is False
                and (body.get("data") or {}).get("rule") == rule
            )
            if ok and frag:
                ok = frag in (body["data"].get("reason") or "")
            if ok and extra:
                ok = all(
                    (body["data"] or {}).get(k) == v for k, v in extra.items()
                )
            check(name, ok, f"实际 {code} {body}")

        # ========== 1. 整间可约（全新时段） ==========
        print("\n[1] 整间可约")
        code, body = avail(tokens[0], None, d_test, *s5)
        check("整间 @S6 → 200 available=true rule=ok",
              code == 200 and (body.get("data") or {}).get("available") is True
              and body["data"]["rule"] == "ok", f"实际 {code} {body}")

        # ========== 2. 超出开放时间 ==========
        print("\n[2] 开放时间边界")
        close_h = int(lab_l["close_time"][:2])
        if close_h < 23:
            expect_rule(tokens[0], None, d_test, lab_l["close_time"],
                        f"{close_h + 1:02d}:00", "整间 关门后时段 → rule=outside_hours",
                        "outside_hours")
        else:
            skip("开放时间边界", f"关门时间 {lab_l['close_time']} 太晚，构造不出合法格式的关门后时段")

        # ========== 3. 昨天 ==========
        print("\n[3] 过去日期")
        expect_rule(tokens[0], None, d_yesterday, *s5, "昨天 → rule=past_date",
                    "past_date")

        # ========== 4. end <= start → 400 信封 ==========
        print("\n[4] 时间顺序")
        r = client.get(
            f"{BASE}/api/booking/availability", headers=tokens[0],
            params={"lab_id": lab_l["id"], "date": d_test,
                    "start_time": "10:00", "end_time": "09:00"})
        j = r.json()
        check("end<=start → 400 信封",
              r.status_code == 400 and "结束时间必须晚于开始时间" in (j.get("message") or ""),
              f"实际 {r.status_code} {j}")

        # ========== 5. 设备不存在 → 404 信封 ==========
        print("\n[5] 设备不存在")
        r = client.get(
            f"{BASE}/api/booking/availability", headers=tokens[0],
            params={"lab_id": lab_l["id"], "equipment_id": 999999, "date": d_test,
                    "start_time": "10:00", "end_time": "11:00"})
        j = r.json()
        check("equipment_id=999999 → 404 信封",
              r.status_code == 404 and "设备不存在或已被删除" in (j.get("message") or ""),
              f"实际 {r.status_code} {j}")

        # ========== 6. 设备与实验室不匹配 → 400 信封 ==========
        print("\n[6] 设备归属")
        foreign = next((e for e in equips if e["lab_id"] != lab_l["id"]), None)
        if foreign:
            r = client.get(
                f"{BASE}/api/booking/availability", headers=tokens[0],
                params={"lab_id": lab_l["id"], "equipment_id": foreign["id"],
                        "date": d_test, "start_time": "10:00", "end_time": "11:00"})
            j = r.json()
            check("别的实验室的设备 → 400 信封",
                  r.status_code == 400 and "设备与实验室不匹配" in (j.get("message") or ""),
                  f"实际 {r.status_code} {j}")
        else:
            skip("设备归属", "库里没有其他实验室的设备")

        # ========== 7. 设备可约（全新时段）→ 剩余 = 库存 ==========
        print("\n[7] 设备可约")
        code, body = avail(tokens[0], equ_e["id"], d_test, *s6)
        check(f"设备 @S7 → 200 available=true remaining_quantity={q}",
              code == 200 and (body.get("data") or {}).get("available") is True
              and body["data"]["remaining_quantity"] == q, f"实际 {code} {body}")

        # ========== 8. 整间占用 → 整间查询 lab_booked ==========
        print("\n[8] 互斥：整间占用")
        book_ok(tokens[1], None, d_test, *s1, "avu02 整间 @S1 → 200")
        expect_rule(tokens[0], None, d_test, *s1, "avu01 查整间 @S1 → rule=lab_booked",
                    "lab_booked", frag="该时段已被预约")

        # ========== 9. 整间占用 → 设备查询 lab_wholly_booked ==========
        print("\n[9] 互斥：整间占用时查设备")
        expect_rule(tokens[0], equ_e["id"], d_test, *s1,
                    "avu01 查设备 @S1 → rule=lab_wholly_booked",
                    "lab_wholly_booked", frag="已被整间预约")

        # ========== 10. 取消整间 → 设备可约，剩余 = 库存-2 ==========
        print("\n[10] 取消释放 + 库存剩余")
        my_list = client.get(
            f"{BASE}/api/booking/my", params={"page": 1, "page_size": 100},
            headers=tokens[1]).json()["data"]["items"]
        s1_row = next((b for b in my_list if b["start_time"] == s1[0]), None)
        if s1_row:
            r_c = client.post(
                f"{BASE}/api/booking/{s1_row['id']}/cancel", headers=tokens[1]).json()
            check("avu02 取消整间 @S1 → 200", r_c.get("code") == 200, f"实际 {r_c}")
            if s1_row["id"] in created_bookings:
                created_bookings.remove(s1_row["id"])
            # 取消后设备从"整间占用"释放：先约 1 台（剩 q-1），再约满（剩 0 → equip_full）
            book_ok(tokens[1], equ_e["id"], d_test, *s1, "avu02 约设备 @S1 → 200")
            code, body = avail(tokens[0], equ_e["id"], d_test, *s1)
            check(f"avu01 查设备 @S1 → available=true remaining={q - 1}",
                  code == 200 and (body.get("data") or {}).get("available") is True
                  and body["data"]["remaining_quantity"] == q - 1, f"实际 {code} {body}")
            book_ok(tokens[2], equ_e["id"], d_test, *s1, "avu03 约设备 @S1 → 200")
            expect_rule(tokens[0], equ_e["id"], d_test, *s1,
                        "avu01 查设备 @S1（已满）→ rule=equip_full", "equip_full",
                        frag=f"已被约满（库存 {q} 台）", extra={"remaining_quantity": 0})
        else:
            check("avu02 在 S1 有整间预约", False, f"实际 {my_list}")
            skip("取消释放", "前置失败")

        # ========== 11. 库存约满 → equip_full ==========
        print(f"\n[11] 库存边界（库存 {q} 台）")
        # @S2 是独立时段，从 0 条填到 q 条才到 c1 边界（容量约束不干扰：cap ≥ q+1）
        for i in range(q):
            book_ok(tokens[3 + i], equ_e["id"], d_test, *s2,
                    f"填充 @S2 第 {i + 1} 条 → 200")
        expect_rule(tokens[0], equ_e["id"], d_test, *s2,
                    "avu01 查设备 @S2 → rule=equip_full", "equip_full",
                    frag=f"已被约满（库存 {q} 台）", extra={"remaining_quantity": 0})

        # ========== 12. 聚合容量 → capacity_full ==========
        print(f"\n[12] 聚合容量（容量 {cap} 人）")
        # @S4 从 0 填到容量：E 占 q 条（c1 上限），E2 再补 cap-q 条，合计 = 容量
        need_z = cap - q
        if cap <= 6 and equ_z["quantity"] >= need_z:
            for i in range(q):
                book_ok(tokens[3 + i], equ_e["id"], d_test, *s4,
                        f"E 填充 @S5 第 {i + 1} 条 → 200")
            for i in range(need_z):
                book_ok(tokens[3 + q + i], equ_z["id"], d_test, *s4,
                        f"equ2 填充 @S5 第 {i + 1} 条 → 200")
            expect_rule(tokens[0], equ_z["id"], d_test, *s4,
                        "avu01 查设备 @S5 → rule=capacity_full", "capacity_full",
                        frag=f"可容纳人数已满（容量 {cap} 人）",
                        extra={"remaining_capacity": 0})
        else:
            skip("聚合容量", f"容量 {cap} > 6 或 equ2 库存不足（需 ≥{need_z}）")

        # ========== 13. 一人一时段一单 → user_conflict ==========
        print("\n[13] 用户级冲突")
        book_ok(tokens[0], equ_e["id"], d_test, *s3, "avu01 自己约 @S4 → 200")
        expect_rule(tokens[0], equ_e["id"], d_test, *s3,
                    "avu01 查自己已约的 @S4 → rule=user_conflict", "user_conflict",
                    frag="同一时段只能有一条有效预约")

        # ========== 14. 未登录 → 401 信封 ==========
        print("\n[14] 未登录")
        r = client.get(
            f"{BASE}/api/booking/availability",
            params={"lab_id": lab_l["id"], "date": d_test,
                    "start_time": "10:00", "end_time": "11:00"})
        check("无 Authorization → 401", r.status_code == 401, f"实际 {r.status_code}")

        # ========== 15. 报修联动：已受理工单 → repair_open ==========
        # ㉖ 边界加固：预约侧必须查 equipment_repair——设备 status 仍=1 但存在
        # 已受理/维修中工单时不可约（规则 repair_open）。夹具直插 status=1 工单，
        # 不碰设备行；修复前该断言 FAIL=暴露"受理不勾停用照样可约"的洞。
        # ㉗ fault_count=q（扣满库存）——整型号不可约；部分停用是场景 16 的事。
        print("\n[15] 报修联动（已受理工单 → repair_open）")
        s7 = sa[6]
        with engine.connect() as conn:
            uid = conn.execute(text(
                "SELECT id FROM `user` WHERE account='avu01'")).scalar()
            conn.execute(text(
                "INSERT INTO equipment_repair (equipment_id, lab_id, reporter_id,"
                " fault_type, description, priority, fault_count, status,"
                " create_time, update_time)"
                " VALUES (:e, :l, :r, '边界加固验证',"
                " 'verify_availability repair_open 夹具', 0, :f, 1, NOW(), NOW())"),
                {"e": equ_e["id"], "l": lab_l["id"], "r": uid, "f": q})
            conn.commit()
        expect_rule(tokens[0], equ_e["id"], d_test, *s7,
                    "已受理工单挂起时查设备 @S8 → rule=repair_open",
                    "repair_open", frag="报修单")

        # ========== 16. 部分停用：fault=1 < 库存 → 剩余台数仍可约 ==========
        # ㉗ 部分停用（用户定案 B）：同型号多台时只坏部分，有效库存 =
        # quantity - fault_count。fault=1 不触发 repair_open（没扣满），
        # 可用性应放行且 remaining_quantity=库存-1。
        print("\n[16] 部分停用（fault_count=1 < 库存）")
        if equ_z["quantity"] < 2:
            skip("部分停用", f"equ2 库存 {equ_z['quantity']} < 2，无法演示部分停用")
        else:
            with engine.connect() as conn:
                uid = conn.execute(text(
                    "SELECT id FROM `user` WHERE account='avu01'")).scalar()
                busy = conn.execute(text(
                    "SELECT COUNT(*) FROM equipment_repair"
                    " WHERE equipment_id=:e AND status IN (0,1,2)"),
                    {"e": equ_z["id"]}).scalar()
                if busy:
                    skip("部分停用", "equ2 已有未结束工单（真实数据），跳过")
                else:
                    conn.execute(text(
                        "INSERT INTO equipment_repair (equipment_id, lab_id,"
                        " reporter_id, fault_type, description, priority,"
                        " fault_count, status, create_time, update_time)"
                        " VALUES (:e, :l, :r, '边界加固验证',"
                        " 'verify_availability partial 夹具', 0, 1, 1,"
                        " NOW(), NOW())"),
                        {"e": equ_z["id"], "l": lab_l["id"], "r": uid})
                    conn.commit()
                    code, body = avail(tokens[0], equ_z["id"], d_test, *s7)
                    data = (body or {}).get("data") or {}
                    ok = (code == 200 and body is not None
                          and body.get("code") == 200
                          and data.get("available") is True
                          and data.get("rule") == "ok"
                          and data.get("remaining_quantity") == equ_z["quantity"] - 1)
                    check("fault=1 部分停用 → @S8 仍可约 remaining=库存-1",
                          ok, f"实际 {code} {body}")

    except Exception as e:  # noqa: BLE001 —— 异常也要走 finally 清理
        global FAIL
        FAIL += 1
        import traceback
        traceback.print_exc()
    finally:
        # ---------- 清理：删测试预约、测试用户 ----------
        # ㉔ 补：审核会落 notification 表，notification.booking_id 外键 RESTRICT
        # 会挡 booking 删除——必须先删通知再删预约再删用户
        # ㉖ 补：报修夹具工单挂在 reporter（avu 用户）上，equipment_repair.reporter_id
        # 与 repair_log.repair_id 外键同样会挡 user 删除——先删工单日志/工单
        with engine.connect() as conn:
            conn.execute(text(
                "DELETE rl FROM repair_log rl JOIN equipment_repair er"
                " ON rl.repair_id = er.id JOIN `user` u ON er.reporter_id = u.id"
                " WHERE u.account LIKE 'avu%'"))
            conn.execute(text(
                "DELETE er FROM equipment_repair er JOIN `user` u"
                " ON er.reporter_id = u.id WHERE u.account LIKE 'avu%'"))
            conn.execute(text(
                "DELETE n FROM notification n JOIN booking b ON n.booking_id = b.id "
                "JOIN `user` u ON b.user_id = u.id WHERE u.account LIKE 'avu%'"))
            conn.execute(text(
                "DELETE b FROM booking b JOIN `user` u ON b.user_id = u.id "
                "WHERE u.account LIKE 'avu%'"))
            conn.execute(text("DELETE FROM `user` WHERE account LIKE 'avu%'"))
            conn.commit()
            left = conn.execute(text(
                "SELECT COUNT(*) FROM booking b JOIN `user` u ON b.user_id = u.id "
                "WHERE u.account LIKE 'avu%'")).scalar()
            print(f"\n[cleanup] 测试预约/用户已删除，残留测试预约：{left}")

        print(f"\n===== 结果：PASS {PASS} / FAIL {FAIL} / SKIP {SKIP} =====")
        sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()

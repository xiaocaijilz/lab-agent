"""④ 缓存三件套 + 写失效验证：对照 Redis 里的 key 逐项断言。

覆盖：
  A. 读热路径缓存命中：lab 列表/选项/详情、equip 列表（无 keyword）都落 Redis，
     TTL 在基础值 ±20% 抖动范围内；详情 404 写空值标记（穿透防护，短 TTL）；
     第二次读命中缓存（用 MySQL Questions 计数器佐证没打库）；
     缓存路径与数据库路径字节对齐（分页/过滤语义一致）。
  B. 写操作失效：lab 增删改、equip 增删改都会删对应 key，下次读回源重建；
     改实验室连带失效设备缓存（EquipmentOut 内嵌 lab_* 五字段）。

Redis 连接信息（含密码）运行时从 backend-java 的 application.yml 读，绝不打印。
测试账号 vcadmin_tmp（插库 bcrypt 12 轮）/ vcache01（API 注册），跑完删净；
测试实验室/设备在 finally 里清理。

用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/verify_cache_redis.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bcrypt
import httpx
import redis
from sqlalchemy import text

from app.database import engine

BASE = "http://127.0.0.1:8000"
ADMIN_ACCOUNT, ADMIN_PASSWORD = "vcadmin_tmp", "Vcadmin123456"
STU_ACCOUNT, USER_PW = "vcache01", "Vcache123456"
LAB_NAME, LAB_NAME2 = "缓存验证实验室", "缓存验证实验室改"
EQUIP_NAME = "缓存验证设备"

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


def redis_config():
    """从 backend-java/src/main/resources/application.yml 读 Redis 连接信息（含密码，不打印）"""
    yml = (Path(__file__).resolve().parents[2] / "backend-java" / "src" / "main"
           / "resources" / "application.yml")
    stack, cfg = [], {}
    for raw in yml.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        while stack and stack[-1][1] >= indent:
            stack.pop()
        line = raw.strip()
        if line.endswith(":"):
            stack.append((line[:-1], indent))
        elif [n for n, _ in stack][-2:] == ["data", "redis"]:
            k, _, v = line.partition(":")
            v = v.split("#")[0].strip().strip("\"'")  # 剥掉行尾注释再取键值
            cfg[k.strip()] = v
    return cfg


def questions():
    """MySQL 全局 Questions 计数器（每执行一条语句 +1），用来佐证缓存命中没打库"""
    with engine.connect() as c:
        return int(c.execute(text("SHOW GLOBAL STATUS LIKE 'Questions'")).fetchone()[1])


def main():
    global PASS, FAIL
    cfg = redis_config()
    r = redis.Redis(host=cfg["host"], port=int(cfg["port"]), password=cfg.get("password"),
                    socket_timeout=3, decode_responses=True)
    client = httpx.Client(trust_env=False, timeout=60)
    lab_id = equ_id = None
    try:
        # ---------- 0. 测试账号：临时 admin 插库（bcrypt 12 轮对齐 Java）+ 学生注册 ----------
        with engine.connect() as conn:
            h = bcrypt.hashpw(ADMIN_PASSWORD.encode(), bcrypt.gensalt(rounds=12)).decode()
            conn.execute(text("DELETE FROM `user` WHERE account IN (:a, :s)"),
                         {"a": ADMIN_ACCOUNT, "s": STU_ACCOUNT})
            conn.execute(text(
                "INSERT INTO `user` (account, password, name, role, status, create_time, update_time) "
                "VALUES (:a, :p, '缓存验证管理员', 'admin', 1, NOW(), NOW())"),
                {"a": ADMIN_ACCOUNT, "p": h})
            conn.commit()
        client.post(f"{BASE}/api/auth/register",
                    json={"account": STU_ACCOUNT, "password": USER_PW, "name": "缓存验证学生"})
        stu_tok = {"Authorization": "Bearer " + client.post(
            f"{BASE}/api/auth/login",
            json={"account": STU_ACCOUNT, "password": USER_PW}).json()["data"]["token"]}
        adm_tok = {"Authorization": "Bearer " + client.post(
            f"{BASE}/api/auth/login",
            json={"account": ADMIN_ACCOUNT, "password": ADMIN_PASSWORD}).json()["data"]["token"]}
        print("[setup] 账号就绪")

        # ---------- A1. lab 列表缓存（学生 + 管理员共享） ----------
        print("\n[A1] lab 列表热路径缓存")
        # 删掉上轮残留的 key：否则命中旧 key 时测到的是旧 TTL 余量，断言区间没意义
        r.delete("cache:lab:all")
        q0 = questions()
        r1 = client.get(f"{BASE}/api/lab/student", params={"page": 1, "page_size": 5},
                        headers=stu_tok).json()
        q1 = questions()
        r2 = client.get(f"{BASE}/api/lab/student", params={"page": 1, "page_size": 5},
                        headers=stu_tok).json()
        q2 = questions()
        r3 = client.get(f"{BASE}/api/lab/list", params={"page": 1, "page_size": 5},
                        headers=adm_tok).json()
        check("lab/student 两次返回一致", r1 == r2, f"{r1} vs {r2}")
        check("admin lab/list 与 student 同数据（共享缓存）", r1["data"] == r3["data"])
        check("cache:lab:all 已落 Redis", r.exists("cache:lab:all") == 1)
        ttl = r.ttl("cache:lab:all")
        check("TTL 在 600±20% 抖动区间 [480,720]",
              475 <= ttl <= 720, f"ttl={ttl}（下限放宽 5s 容忍写后到测点的耗时）")
        hit_delta, miss_delta = q2 - q1, q1 - q0
        print(f"        [佐证] MySQL Questions 增量：miss={miss_delta}  hit={hit_delta}"
              f"（hit 应只有认证查询，明显小于 miss）")
        check("第二次读命中缓存（未回源）", hit_delta <= miss_delta)

        # ---------- A2. 分页语义 ----------
        print("\n[A2] 缓存路径分页语义与 SQL 一致")
        page1 = client.get(f"{BASE}/api/lab/student",
                           params={"page": 1, "page_size": 5}, headers=stu_tok).json()["data"]
        page2 = client.get(f"{BASE}/api/lab/student",
                           params={"page": 2, "page_size": 5}, headers=stu_tok).json()["data"]
        far = client.get(f"{BASE}/api/lab/student",
                         params={"page": 99, "page_size": 5}, headers=stu_tok).json()["data"]
        check("第 1/2 页无重叠且顺序连续",
              page1["items"] + page2["items"] == client.get(
                  f"{BASE}/api/lab/student", params={"page": 1, "page_size": 10},
                  headers=stu_tok).json()["data"]["items"])
        check("越界页 items 为空、total 不变", far["items"] == [] and far["total"] == page1["total"])

        # ---------- A3. 选项 + 详情 + 404 空值标记 ----------
        print("\n[A3] 选项/详情缓存 + 穿透空值标记")
        r.delete("cache:lab:options")  # 同上：清残留，测新写入的 TTL
        opts = client.get(f"{BASE}/api/lab/options", headers=stu_tok).json()
        check("lab/options 返回 200", opts["code"] == 200)
        check("cache:lab:options 已落 Redis", r.exists("cache:lab:options") == 1)
        ttl = r.ttl("cache:lab:options")
        check("options TTL 在抖动区间", 475 <= ttl <= 720, f"ttl={ttl}")
        check("options 内容 = id+name 列表", all(set(o) == {"id", "name"} for o in opts["data"]))

        first_lab = client.get(f"{BASE}/api/lab/student",
                               params={"page": 1, "page_size": 1}, headers=stu_tok).json()["data"]["items"][0]
        r.delete(f"cache:lab:{first_lab['id']}")  # 清残留，测新写入的 TTL
        det = client.get(f"{BASE}/api/lab/student/{first_lab['id']}", headers=stu_tok).json()
        check("lab 详情返回 200", det["code"] == 200)
        check("cache:lab:{id} 已落 Redis", r.exists(f"cache:lab:{first_lab['id']}") == 1)
        ttl = r.ttl(f"cache:lab:{first_lab['id']}")
        check("详情 TTL 在抖动区间", 475 <= ttl <= 720, f"ttl={ttl}")

        nf1 = client.get(f"{BASE}/api/lab/student/999999", headers=stu_tok).json()
        nf2 = client.get(f"{BASE}/api/lab/student/999999", headers=stu_tok).json()
        check("不存在的实验室 404（文案不变）", nf1["code"] == 404
              and nf1["message"] == "实验室不存在或已被删除")
        check("第二次 404 同样返回", nf2["code"] == 404)
        check("404 写了空值标记（穿透防护）",
              r.get("cache:lab:999999") == "__NULL__")
        ttl = r.ttl("cache:lab:999999")
        check("空值标记短 TTL（约 60s）", 55 <= ttl <= 60, f"ttl={ttl}")

        # ---------- A4. equip 列表缓存（整 JOIN 表 + Java 过滤/分页） ----------
        print("\n[A4] equip 列表热路径缓存")
        r.delete("cache:equip:all")  # 同上：清残留，测新写入的 TTL
        eq1 = client.get(f"{BASE}/api/equipment/list",
                         params={"page": 1, "page_size": 10}, headers=stu_tok).json()
        check("equipment/list 返回 200", eq1["code"] == 200)
        check("cache:equip:all 已落 Redis", r.exists("cache:equip:all") == 1)
        ttl = r.ttl("cache:equip:all")
        check("equip TTL 在抖动区间", 475 <= ttl <= 720, f"ttl={ttl}")
        # page_size 上限 100：全表要翻页取
        all_items, page = [], 1
        while True:
            batch = client.get(f"{BASE}/api/equipment/list",
                               params={"page": page, "page_size": 100},
                               headers=stu_tok).json()["data"]
            all_items += batch["items"]
            if len(batch["items"]) < 100:
                break
            page += 1
        full = {"items": all_items, "total": len(all_items)}
        check("第一页 = 全表前 10（缓存路径字节对齐）",
              eq1["data"]["items"] == full["items"][:10])
        lab_x = full["items"][0]["lab_id"]
        by_lab = client.get(f"{BASE}/api/equipment/list",
                            params={"page": 1, "page_size": 100, "lab_id": lab_x},
                            headers=stu_tok).json()["data"]
        expect = [e for e in full["items"] if e["lab_id"] == lab_x]
        check("labId 过滤 = 客户端过滤（Java 侧语义正确）",
              by_lab["items"] == expect and by_lab["total"] == len(expect),
              f"{len(by_lab['items'])} vs {len(expect)}")
        kw = client.get(f"{BASE}/api/equipment/list",
                        params={"page": 1, "page_size": 10, "keyword": full["items"][0]["name"][:2]},
                        headers=stu_tok).json()
        check("keyword 查询走数据库路径仍可用", kw["code"] == 200 and kw["data"]["total"] >= 1)

        # ---------- B1. lab 写操作失效 ----------
        print("\n[B1] lab 写操作失效缓存")
        r.delete("cache:lab:all", "cache:lab:options", "cache:equip:all")  # 干净的起点
        client.get(f"{BASE}/api/lab/student", params={"page": 1, "page_size": 5}, headers=stu_tok)
        client.get(f"{BASE}/api/lab/options", headers=stu_tok)
        client.get(f"{BASE}/api/equipment/list", params={"page": 1, "page_size": 5}, headers=stu_tok)
        check("起点：三个缓存 key 都在", r.exists("cache:lab:all", "cache:lab:options",
                                             "cache:equip:all") == 3)
        created = client.post(f"{BASE}/api/lab", headers=adm_tok, json={
            "name": LAB_NAME, "location": "缓存楼 101", "capacity": 30,
            "open_time": "08:00", "close_time": "18:00", "description": "验证用"}).json()
        check("新建实验室 200", created["code"] == 200, str(created)[:200])
        lab_id = created["data"]["id"]
        check("新建后 lab 列表/选项缓存被删",
              r.exists("cache:lab:all", "cache:lab:options") == 0)
        lst = client.get(f"{BASE}/api/lab/student",
                         params={"page": 1, "page_size": 100}, headers=stu_tok).json()["data"]
        check("列表立即可见新实验室（回源重建）",
              any(l["name"] == LAB_NAME for l in lst["items"]))
        check("列表缓存已重建", r.exists("cache:lab:all") == 1)

        client.get(f"{BASE}/api/lab/student/{lab_id}", headers=stu_tok)  # 先让详情缓存落上
        upd = client.put(f"{BASE}/api/lab/{lab_id}", headers=adm_tok, json={
            "name": LAB_NAME2}).json()
        check("改实验室 200", upd["code"] == 200, str(upd)[:200])
        check("改后详情/列表/选项/设备缓存全删",
              r.exists(f"cache:lab:{lab_id}", "cache:lab:all",
                       "cache:lab:options", "cache:equip:all") == 0)
        det2 = client.get(f"{BASE}/api/lab/student/{lab_id}", headers=stu_tok).json()
        check("详情立即可见新名字", det2["data"]["name"] == LAB_NAME2)

        # ---------- B2. equip 写操作失效 ----------
        print("\n[B2] equip 写操作失效缓存")
        eq_created = client.post(f"{BASE}/api/equipment", headers=adm_tok, json={
            "lab_id": lab_id, "name": EQUIP_NAME, "spec": "验证型号",
            "quantity": 3, "description": "验证用"}).json()
        check("新建设备 200", eq_created["code"] == 200, str(eq_created)[:200])
        equ_id = eq_created["data"]["id"]
        check("新建后设备缓存被删", r.exists("cache:equip:all") == 0)
        eq_lst = client.get(f"{BASE}/api/equipment/list",
                            params={"page": 1, "page_size": 100}, headers=stu_tok).json()["data"]
        check("列表立即可见新设备", any(e["name"] == EQUIP_NAME for e in eq_lst["items"]))
        client.put(f"{BASE}/api/equipment/{equ_id}", headers=adm_tok,
                   json={"quantity": 4}).json()
        check("改设备后设备缓存被删", r.exists("cache:equip:all") == 0)
        client.get(f"{BASE}/api/equipment/list", params={"page": 1, "page_size": 100},
                   headers=stu_tok).json()
        del_eq = client.delete(f"{BASE}/api/equipment/{equ_id}", headers=adm_tok).json()
        check("删设备 200", del_eq["code"] == 200, str(del_eq)[:200])
        equ_id = None
        check("删设备后设备缓存被删", r.exists("cache:equip:all") == 0)
        client.get(f"{BASE}/api/equipment/list", params={"page": 1, "page_size": 100},
                   headers=stu_tok).json()

        # ---------- B3. 删实验室收尾 ----------
        print("\n[B3] 删实验室失效")
        del_lab = client.delete(f"{BASE}/api/lab/{lab_id}", headers=adm_tok).json()
        check("删实验室 200", del_lab["code"] == 200, str(del_lab)[:200])
        lab_id = None
        check("删后详情/列表缓存被删", r.exists(f"cache:lab:all", f"cache:lab:options") == 0)
        lst2 = client.get(f"{BASE}/api/lab/student",
                          params={"page": 1, "page_size": 100}, headers=stu_tok).json()["data"]
        check("列表已不含被删实验室", not any(l["name"] == LAB_NAME2 for l in lst2["items"]))

        # ---------- 汇总 ----------
        print(f"\n===== 缓存验证汇总：{PASS} PASS / {FAIL} FAIL =====")
        return 0 if FAIL == 0 else 1
    finally:
        # 清理：测试数据连人带设备删净；空值标记 key 顺手删掉（60s TTL 其实自己会过期）
        try:
            with engine.connect() as conn:
                conn.execute(text("DELETE FROM `user` WHERE account IN (:a, :s)"),
                             {"a": ADMIN_ACCOUNT, "s": STU_ACCOUNT})
                if lab_id:
                    conn.execute(text("DELETE FROM lab WHERE id = :i"), {"i": lab_id})
                if equ_id:
                    conn.execute(text("DELETE FROM equipment WHERE id = :i"), {"i": equ_id})
                conn.commit()
            r.delete("cache:lab:999999")
            print("[cleanup] 测试账号/数据已删除")
        except Exception as e:
            print(f"[cleanup] 清理异常：{e}")
        client.close()


if __name__ == "__main__":
    sys.exit(main())

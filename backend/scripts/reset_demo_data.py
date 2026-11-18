"""⑱ 演示数据重置脚本：清空业务数据 → 重灌实验室/设备种子 → 保证演示账号存在

给"演示/答辩前 30 秒一键回到干净状态"用的：把业务表清空、实验室与设备按
种子重建（id 对齐 8~17，img 路径才能对上），演示账号缺失时自动创建。
**不删 user 表**——真实注册用户与演示账号都保留，重置的是"数据"不是"人"。

用法（backend 目录下，MySQL 可达即可，不依赖 Java/8000）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/reset_demo_data.py
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/reset_demo_data.py --yes

设计要点：
1. 清理顺序按外键依赖：booking → equipment_repair → repair_log → notification
   → audit_log → ai_usage → equipment → lab。lab/equipment 最后清，AUTO_INCREMENT
   重置到 8（种子 10 间实验室必须落在 id 8~17——labs_seed 的 img 文件名与
   equipment_seed 的 lab_id 都硬绑这批 id，全新库自增从 1 起会整体错位，
   这是种子数据的既有约束，本脚本负责保证它成立）。
2. 演示账号：stu1018（学生）/ admin_test_1020（管理员）不存在则创建，
   密码 Vtest123456 用 bcrypt $2a$ 前缀哈希（与 Java BCryptPasswordEncoder
   完全兼容——Python 默认 $2b$ 前缀 Spring 也能校验，但 $2a$ 零风险）。
3. 事务包裹全部 DDL 前语句：种子执行失败整体回滚，绝不留半截状态。
4. 默认交互确认（打印将要清空的表与行数），--yes 跳过。
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bcrypt
from sqlalchemy import text

from app.database import engine

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"

# 清空顺序：外键依赖从叶到根（booking 引用 lab/equipment/user，
# equipment_repair/repair_log 引用 equipment，故业务表先清）
CLEAR_TABLES = [
    "booking",
    "equipment_repair",
    "repair_log",
    "notification",
    "audit_log",
    "ai_usage",
]

DEMO_USERS = [
    ("stu1018", "学生1018", "student"),
    ("admin_test_1020", "Admin Test", "admin"),
]
DEMO_PW = "Vtest123456"


def load_seed_sql(filename: str) -> list[str]:
    """读种子 SQL：剥掉 -- 注释行与空行，按分号切成语句（种子是一句多行 INSERT）"""
    raw = (SQL_DIR / filename).read_text(encoding="utf-8")
    lines = [l for l in raw.splitlines() if not l.strip().startswith("--") and l.strip()]
    body = "\n".join(lines)
    return [s.strip() for s in body.split(";") if s.strip()]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="跳过确认直接执行")
    args = ap.parse_args()

    with engine.connect() as c:
        counts = {}
        for t in CLEAR_TABLES:
            counts[t] = c.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
        n_lab = c.execute(text("SELECT COUNT(*) FROM lab")).scalar()
        n_equ = c.execute(text("SELECT COUNT(*) FROM equipment")).scalar()

        print("即将重置（user 表保留）：")
        for t, n in counts.items():
            print(f"  {t}: 清空 {n} 行")
        print(f"  lab: 重建 {n_lab} 行 → 10 行（种子，id 对齐 8~17）")
        print(f"  equipment: 重建 {n_equ} 行 → 40 行（种子）")
        print(f"  演示账号：{'stu1018', 'admin_test_1020'} 缺失则创建")

        if not args.yes:
            answer = input("确认执行？输入 yes 继续：")
            if answer.strip().lower() != "yes":
                print("已取消")
                return

        # 关键：先把读连接的事务回滚掉。上面 COUNT(*) 的 SELECT 在 REPEATABLE
        # READ 下把 lab/equipment 的 SHARED_READ 元数据锁一直挂到事务结束，
        # 写连接的 ALTER TABLE 要 EXCLUSIVE 就会无限等（2026-11-16 实测：
        # performance_schema.metadata_locks 抓到凶手是自己脚本的读连接）。
        # 同一连接再 begin() 会 InvalidRequestError（autobegin），所以写事务
        # 另起 engine.begin() 连接。
        c.rollback()
        t0 = time.time()
        with engine.begin() as w:
            for t in CLEAR_TABLES:
                w.execute(text(f"DELETE FROM {t}"))
            w.execute(text("DELETE FROM equipment"))
            w.execute(text("DELETE FROM lab"))
            # 种子硬约束：实验室 id 必须落 8~17（img 文件名 + 设备种子 lab_id 绑定）
            w.execute(text("ALTER TABLE lab AUTO_INCREMENT = 8"))
            w.execute(text("ALTER TABLE equipment AUTO_INCREMENT = 1"))
            for stmt in load_seed_sql("labs_seed.sql"):
                w.execute(text(stmt))
            for stmt in load_seed_sql("equipment_seed.sql"):
                w.execute(text(stmt))

            # 演示账号：不存在才创建（已存在则不动——重置不动用户）
            for account, name, role in DEMO_USERS:
                exists = w.execute(text(
                    "SELECT COUNT(*) FROM `user` WHERE account = :a"), {"a": account}).scalar()
                if not exists:
                    pw_hash = bcrypt.hashpw(DEMO_PW.encode(), bcrypt.gensalt(prefix=b"2a")).decode()
                    w.execute(text(
                        "INSERT INTO `user` (create_time, update_time, account, password,"
                        " name, role, email, phone, avatar, status)"
                        " VALUES (NOW(), NOW(), :a, :p, :n, :r, NULL, NULL, NULL, 1)"),
                        {"a": account, "p": pw_hash, "n": name, "r": role})
                    print(f"  已创建演示账号 {account}（{role}，密码 {DEMO_PW}）")
        # 上下文退出即提交；异常自动回滚——绝不留半截状态

        # 最终统计走读连接：它的旧快照已在写之前回滚，这里新 SELECT 起新事务，
        # 看到的是提交后的数据
        n_after_lab = c.execute(text("SELECT COUNT(*) FROM lab")).scalar()
        n_after_equ = c.execute(text("SELECT COUNT(*) FROM equipment")).scalar()
        n_after_bk = c.execute(text("SELECT COUNT(*) FROM booking")).scalar()
        print(f"\n重置完成（{time.time() - t0:.1f}s）：lab={n_after_lab} 行、"
              f"equipment={n_after_equ} 行、booking={n_after_bk} 行（其余业务表 0 行）")
        print("演示账号：stu1018 / admin_test_1020，密码 Vtest123456")


if __name__ == "__main__":
    main()

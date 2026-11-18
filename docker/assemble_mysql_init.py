# -*- coding: utf-8 -*-
"""组装 docker/mysql/init.sql：从活库 SHOW CREATE TABLE 抽 user/lab/equipment 的
DDL（去掉 AUTO_INCREMENT 现值），按依赖顺序拼上仓库里已有的建表/种子 SQL，
最后插入演示账号（bcrypt 哈希由本地 venv 生成）。

用途：MySQL 容器的 docker-entrypoint-initdb.d 一次性初始化脚本（仅首次建库执行）。
再生成方法：改了表结构/种子后重跑本脚本（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe docker/assemble_mysql_init.py
注意：本脚本只读活库 + 写 init.sql，不碰活库数据。bcrypt 哈希可改 DEMO_PW 后重生成。
"""
import re
import sys
from pathlib import Path

import bcrypt
import pymysql

ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = ROOT / "backend" / "sql"
OUT = Path(__file__).resolve().parent / "mysql" / "init.sql"

DEMO_PW = "Vtest123456"
# 演示账号（与 reset_demo_data.py 同款；init.sql 里是常量哈希，改密码要重新生成）
DEMO_HASH = bcrypt.hashpw(DEMO_PW.encode(), bcrypt.gensalt(rounds=10, prefix=b"2a")).decode()

# 顺序 = 依赖顺序：基础表 → 业务表 → 自增对齐 → 种子 → 演示账号
SEED_FILES = [
    "booking.sql",
    "repair.sql",
    "audit_log.sql",
    "ai_usage.sql",
]
# labs_seed 依赖 lab 表 id 从 8 起（img 文件名 lab_8~17.jpg + equipment_seed 的
# lab_id 8~17 硬绑定），所以种子之前必须把 AUTO_INCREMENT 钉到 8
SEED_TAIL = [
    "labs_seed.sql",
    "equipment_seed.sql",
]


def dump_ddl(conn: pymysql.connections.Connection, table: str) -> str:
    with conn.cursor() as cur:
        cur.execute(f"SHOW CREATE TABLE `{table}`")
        ddl = cur.fetchone()[1]
    # 去 AUTO_INCREMENT 现值（容器里全新库自增从 1 起；lab 由下面的 ALTER 钉到 8）
    ddl = re.sub(r" AUTO_INCREMENT=\d+", "", ddl)
    return ddl + ";"


def main() -> None:
    pw = input("活库 root 密码（仅本机读取 DDL，不写库）: ").strip() if sys.stdin.isatty() else "123456"
    conn = pymysql.connect(host="127.0.0.1", user="root", password=pw,
                           database="lab_booking", charset="utf8mb4")
    parts = [
        "-- ============================================================",
        "-- 智能实验室预约系统 · MySQL 容器一次性初始化脚本（自动生成）",
        f"-- 生成时间：由 docker/assemble_mysql_init.py 产出；演示账号密码 {DEMO_PW}",
        "-- 内容 = 活库 SHOW CREATE TABLE（user/lab/equipment/notification/file）",
        "-- + backend/sql/ 下建表与种子文件按依赖顺序拼接。改表结构/种子后",
        "-- 重跑 assemble 脚本再生成，不要手改本文件。",
        "-- docker-entrypoint-initdb.d 只在数据目录为空时执行。",
        "-- ============================================================",
        "",
        "-- 关键：入口脚本用 mysql 客户端导入，客户端默认字符集可能是 latin1——",
        "-- 本文件全是中文，不先 SET NAMES 会整库乱码（2026-11-18 实测：",
        "-- 实验室名/设备名/学生名全部 mojibake，重灌数据才修好）",
        "SET NAMES utf8mb4;",
        "",
        "-- ---------- 1. 基础表（活库 DDL 快照） ----------",
        dump_ddl(conn, "user"),
        dump_ddl(conn, "lab"),
        dump_ddl(conn, "equipment"),
    ]
    for name in SEED_FILES:
        parts.append("")
        parts.append(f"-- ---------- {name} ----------")
        parts.append((SQL_DIR / name).read_text(encoding="utf-8").strip())
    # notification/file 的 DDL 从未入库（活库手工建），这里从活库快照补齐；
    # 必须放 booking.sql 之后：notification 有 fk_notification_booking 外键
    parts.append("")
    parts.append("-- ---------- notification / file（活库 DDL 快照，尚无分表 SQL 入库） ----------")
    parts.append(dump_ddl(conn, "notification"))
    parts.append(dump_ddl(conn, "file"))
    conn.close()

    parts.append("")
    parts.append("-- 种子硬约束：实验室 id 必须落 8~17（img 文件名 + 设备种子 lab_id 绑定）")
    parts.append("ALTER TABLE lab AUTO_INCREMENT = 8;")
    for name in SEED_TAIL:
        parts.append("")
        parts.append(f"-- ---------- {name} ----------")
        parts.append((SQL_DIR / name).read_text(encoding="utf-8").strip())
    parts.append("")
    parts.append("-- ---------- 演示账号（bcrypt $2a$，与 Java BCryptPasswordEncoder 兼容） ----------")
    parts.append(f"INSERT INTO `user` (create_time, update_time, account, password, name, role, email, phone, avatar, status) VALUES")
    parts.append(f"(NOW(), NOW(), 'stu1018', '{DEMO_HASH}', '学生1018', 'student', NULL, NULL, NULL, 1),")
    parts.append(f"(NOW(), NOW(), 'admin_test_1020', '{DEMO_HASH}', 'Admin Test', 'admin', NULL, NULL, NULL, 1);")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(parts) + "\n", encoding="utf-8")
    print(f"已生成 {OUT}（{len(parts)} 段）")


if __name__ == "__main__":
    main()

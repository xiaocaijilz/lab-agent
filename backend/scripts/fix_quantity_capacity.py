"""一次性执行 sql/fix_equipment_quantity_capacity.sql：把设备库存截到实验室容量。

背景：预约模型改为"设备按库存扣减 + 实验室容量为物理上限"，库存高于
实验室容量没有意义（种子数据里有超标行）。本脚本先打印将被修复的行
（预览），修复后再 SELECT 确认没有超标行。重复执行安全（第二次是空集）。

用法（backend 目录下）：
    ./.venv/Scripts/python.exe scripts/fix_quantity_capacity.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/ 目录

from sqlalchemy import text

from app.database import engine

PREVIEW_SQL = """
SELECT e.id, e.name, e.quantity, l.name AS lab_name, l.capacity
FROM equipment e JOIN lab l ON e.lab_id = l.id
WHERE e.quantity > l.capacity
"""

FIX_SQL = """
UPDATE equipment e JOIN lab l ON e.lab_id = l.id
SET e.quantity = l.capacity
WHERE e.quantity > l.capacity
"""

CHECK_SQL = """
SELECT COUNT(*)
FROM equipment e JOIN lab l ON e.lab_id = l.id
WHERE e.quantity > l.capacity
"""

with engine.connect() as conn:
    before = conn.execute(text(PREVIEW_SQL)).fetchall()
    print(f"超标行数：{len(before)}")
    for row in before:
        print(f"  #{row.id} {row.name}：库存 {row.quantity} -> {row.capacity}（{row.lab_name}）")
    if before:
        conn.execute(text(FIX_SQL))
        conn.commit()
        remaining = conn.execute(text(CHECK_SQL)).scalar()
        print(f"已修复，剩余超标行：{remaining}")
    else:
        print("无需修复")

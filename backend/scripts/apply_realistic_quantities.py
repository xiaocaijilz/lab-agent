"""设备数量真实度重调（一次性，2026-10-22）

背景：种子数量是随机数（1~80）并按容量截顶，出现"激光切割机 24 台、
嵌入式开发板 1 台"这类不真实数据。真实实验室的分层规则：
  - 工位类设备（开发板/示波器/电源/实验箱……）：≈ 实验室容量（一工位一台）；
  - 贵重/专用设备（激光切割机/核心交换机/频谱仪……）：1~8 台（共享使用）。

本脚本按 name → 数量 的映射更新 live 数据库，并校验：
  1. 单台数量 ≤ 所属实验室容量（预约模型的数据约束）；
  2. 全部 40 台设备都在映射里（防止遗漏）。
最后把库里的设备行重新导出为 sql/equipment_seed.sql（含新数量），
保证"种子文件 == 数据库"，新装环境不再漂移。

用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/apply_realistic_quantities.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text

from app.database import engine

# name → 真实数量（工位类 ≈ 容量，贵重专用 1~8 台）
REALISTIC = {
    # 计算机组成原理实验室（容量 40）
    "数字示波器": 40, "示波记录仪": 3,
    # 计算机网络实验室（容量 45）
    "三层交换机": 6, "企业路由器": 8, "千兆交换机": 20, "网络测试仪": 3,
    # 嵌入式系统实验室（容量 30）
    "STM32 实验平台": 30, "嵌入式开发板": 30, "嵌入式仿真器": 30,
    "恒温焊台": 12, "防静电工作台": 15,
    # 人工智能实验室（容量 35）
    "高性能图形工作站": 20, "深度学习服务器": 4,
    # 软件工程实验室（容量 50）
    "开发工作站": 40, "教学投影仪": 3,
    # 物联网综合实验室（容量 36）
    "物联网网关": 18, "温湿度传感器模块": 36, "无线通信模块": 36,
    "智能摄像头": 10, "频谱分析仪": 4,
    # 大数据与云计算实验室（容量 40）
    "机架式服务器": 4, "核心交换机": 2, "存储服务器": 4,
    # 数字电路实验室（容量 48）
    "函数信号发生器": 48, "直流稳压电源": 48, "数字万用表": 48,
    "逻辑分析仪": 6, "FPGA 开发板": 24, "数字电路实验箱": 48, "直流电子负载": 3,
    # 网络安全实验室（容量 30）
    "硬件防火墙": 4, "漏洞靶机服务器": 4, "渗透测试笔记本": 15, "安全审计系统": 2,
    # 机器人与智能控制实验室（容量 24）
    "六轴机械臂": 6, "移动机器人平台": 4, "运动控制器": 8, "工业相机": 8,
    "3D 打印机": 4, "激光切割机": 2,
}

with engine.connect() as conn:
    # 1. 预览 + 校验映射覆盖
    rows = conn.execute(text(
        "SELECT e.id, e.name AS equ_name, e.quantity, l.name AS lab_name, l.capacity "
        "FROM equipment e JOIN lab l ON e.lab_id = l.id ORDER BY l.id, e.id"
    )).fetchall()
    missing = [r.equ_name for r in rows if r.equ_name not in REALISTIC]
    if missing:
        print(f"映射里缺这些设备（先补映射再重跑）：{missing}")
        sys.exit(1)

    # 2. 应用
    for r in rows:
        new_q = REALISTIC[r.equ_name]
        if new_q > r.capacity:
            print(f"  违规跳过：{r.equ_name} 新数量 {new_q} > 实验室容量 {r.capacity}")
            sys.exit(1)
        if new_q != r.quantity:
            conn.execute(text("UPDATE equipment SET quantity = :q, update_time = NOW() WHERE id = :i"),
                         {"q": new_q, "i": r.id})
            print(f"  {r.lab_name} / {r.equ_name}：{r.quantity} -> {new_q}")
    conn.commit()
    print("已应用。")

    # 3. 导出 seed（库里现状，含新数量）
    fresh = conn.execute(text(
        "SELECT lab_id, name, spec, quantity, description, img, status "
        "FROM equipment ORDER BY lab_id, id"
    )).fetchall()

def esc(s: str | None) -> str:
    return s.replace("'", "''") if s else ""

seed_path = Path(__file__).resolve().parent.parent / "sql" / "equipment_seed.sql"
lines = [
    "-- 设备种子数据：40 台设备，按设备类型与实验室方向的对应关系精确挂靠",
    "--   （示波器 → 计算机组成原理、机械臂 → 机器人、防火墙 → 网络安全……）",
    "-- 说明：img 全部指向 uploads/equ/ 下与设备匹配的分类图片；status 全 1（正常）；",
    "--       数量按真实度分层（2026-10-22 重调）：工位类设备 ≈ 实验室容量（一工位一台），",
    "--       贵重/专用设备 1~8 台（共享使用）；全部满足 数量 ≤ 所属实验室容量。",
    "--       重新执行会再插 40 条（id 自增），清空重来先执行 DELETE FROM equipment;",
    "",
    "INSERT INTO equipment (lab_id, name, spec, quantity, description, img, status, create_time, update_time) VALUES",
]
vals = [
    f"({r.lab_id}, '{esc(r.name)}', '{esc(r.spec)}', {r.quantity}, '{esc(r.description)}', "
    f"'{esc(r.img)}', {r.status}, NOW(), NOW())"
    for r in fresh
]
seed_path.write_text("\n".join(lines + [",\n".join(vals) + ";\n"]), encoding="utf-8")
print(f"已重新导出种子文件：{seed_path}")

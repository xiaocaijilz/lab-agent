"""生成设备种子数据：40 台设备，按"设备类型 ↔ 实验室方向"的对应关系精确挂靠

用法（在 backend 目录下）：
    .venv\\Scripts\\python.exe scripts/gen_equipment_seed.py          # 生成 SQL 并导入数据库
    .venv\\Scripts\\python.exe scripts/gen_equipment_seed.py --sql-only  # 只生成 SQL，不动数据库

产物：
    sql/equipment_seed.sql —— 可直接再导入的 SQL 文件（和本次执行的是同一份）

和旧版（随机把设备挂到实验室）的区别：每台设备的 lab 在 ITEMS 里写死，
设备只挂到"它该在的那间实验室"（示波器 → 计算机组成原理、机械臂 → 机器人、
防火墙 → 网络安全……），不允许随机分配。lab_id 在运行时按实验室名字查出来，
所以只要 lab 表里有对应名字的实验室，种子数据就永远是对的，不依赖 lab 的 id。

再跑一次会再插 40 条（id 自增）。想清空重来先执行 DELETE FROM equipment;
"""

import argparse
import pathlib
import random
import sys

# 脚本直接运行时 sys.path[0] 是 scripts/ 目录，找不到上一级的 app 包；
# 把 backend 目录插到最前面，保证 import app.* 能用（和 uvicorn 在
# backend 目录下启动时等价）
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from sqlalchemy import text

from app.database import engine

# (名称, 规格, 说明, 所属实验室名, 图片文件名) —— 图片放 uploads/equ/ 下，
# 路径前缀在拼 SQL 时统一补成 /uploads/equ/xxx。
# 挂靠依据写在每组的注释里：设备只进和它方向一致的实验室。
ITEMS = [
    # ---- 人工智能实验室：GPU 工作站 + 深度学习训练机（实验室简介里就写着这两样）----
    ("高性能图形工作站", "戴尔 Precision T5820（Xeon W-2245/64GB/RTX A4000）", "用于图形渲染与仿真计算，请勿安装与教学无关的软件", "人工智能实验室", "workstation.jpg"),
    ("深度学习服务器", "浪潮 NF5280M5（2×Xeon 6248R/8×RTX 3090）", "训练任务需提前预约使用时段，禁止运行挖矿程序", "人工智能实验室", "server.jpg"),

    # ---- 计算机网络实验室：组网/路由/布线测试设备（简介：交换机、路由器、协议分析仪）----
    ("三层交换机", "华为 S5735S-L48T4X-A（48 口千兆）", "用于组网实验，配置改动实验后需恢复初始配置", "计算机网络实验室", "switch.jpg"),
    ("企业路由器", "华为 AR6120（多业务网关）", "支持静态路由与动态路由实验，使用后恢复出厂设置", "计算机网络实验室", "router.jpg"),
    ("千兆交换机", "TP-LINK TL-SG1048（48 口）", "普通接入层设备，跳线需按座位编号插接", "计算机网络实验室", "switch.jpg"),
    ("网络测试仪", "福禄克 DSX-6000", "线缆认证测试用，测试完导出报告并归还", "计算机网络实验室", "cabletester.jpg"),

    # ---- 嵌入式系统实验室：开发板 + 调试工具 + 焊接装配（简介：ARM/STM32/仿真器）----
    ("STM32 实验平台", "正点原子战舰 V4（STM32F407）", "集成常用外设模块，支持裸机与 RTOS 实验", "嵌入式系统实验室", "stm32.jpg"),
    ("嵌入式开发板", "树莓派 5（8GB 版）", "支持 Linux 嵌入式开发，SD 卡镜像请勿随意格式化", "嵌入式系统实验室", "rpi.jpg"),
    ("嵌入式仿真器", "J-Link V11", "支持 Cortex-M 全系列调试下载，用完归还至指定位置", "嵌入式系统实验室", "jlink.jpg"),
    ("恒温焊台", "快克 203H（90W 高频）", "使用后调至最低温度并关闭电源，海绵保持湿润", "嵌入式系统实验室", "soldering.jpg"),
    ("防静电工作台", "定制（1800×800mm 带接地）", "焊接与装配操作区，腕带需与接地柱可靠连接", "嵌入式系统实验室", "esdbench.jpg"),

    # ---- 软件工程实验室：一人一机 + 教室投影（简介：每人一台开发工作站）----
    ("开发工作站", "联想 ThinkStation P620（Ryzen 5945WX/64GB）", "每人固定机位，下机时注销账号", "软件工程实验室", "workstation.jpg"),
    ("教学投影仪", "爱普生 CB-2065（5500 流明）", "教师机专属，遥控器在讲台抽屉", "软件工程实验室", "projector.jpg"),

    # ---- 物联网综合实验室：感知层到应用层（简介：传感器、无线通信模块）----
    ("物联网网关", "研华 ECU-1051（4G+以太网）", "用于物联网数据汇聚实验，需配置对应平台账号", "物联网综合实验室", "iot.jpg"),
    ("温湿度传感器模块", "DHT22（数字输出）", "量程 -40~80 摄氏度，接线注意电源极性", "物联网综合实验室", "iot.jpg"),
    ("无线通信模块", "ESP32-S3（WiFi+蓝牙双模）", "支持组网与无线通信实验，天线接口勿弯折", "物联网综合实验室", "iot.jpg"),
    ("智能摄像头", "海康威视 DS-2CD3T46（400 万像素）", "用于图像采集实验，实验数据仅限教学使用", "物联网综合实验室", "camera.jpg"),
    ("频谱分析仪", "鼎阳 SSA3021X（9kHz-2.1GHz）", "输入功率不可超过 +30dBm，防止烧毁前端", "物联网综合实验室", "spectrumanalyzer.jpg"),

    # ---- 大数据与云计算实验室：集群三件套（简介：Hadoop/Spark 集群与虚拟化平台）----
    ("机架式服务器", "戴尔 R750（2×Xeon 6330/256GB）", "虚拟化平台宿主机，重启需提前申请", "大数据与云计算实验室", "server.jpg"),
    ("核心交换机", "华为 S12700E", "集群网络核心设备，配置变更需记录台账", "大数据与云计算实验室", "switch.jpg"),
    ("存储服务器", "浪潮 AS2200G2（24 盘位）", "存放实验数据，每日自动备份", "大数据与云计算实验室", "server.jpg"),

    # ---- 数字电路实验室：全部测量与实验仪器（简介：实验箱、逻辑分析仪、FPGA）----
    ("函数信号发生器", "普源 DG1022Z（25MHz 双通道）", "可输出正弦/方波/三角波，实验后关闭输出", "数字电路实验室", "siggen.jpg"),
    ("直流稳压电源", "固纬 GPS-4303C（双路 0-30V/3A）", "输出端严禁短路，实验前检查限流旋钮", "数字电路实验室", "powersupply.jpg"),
    ("数字万用表", "福禄克 F15B+（四位半）", "测电流后表笔插回电压插孔，避免下次误测烧表", "数字电路实验室", "multimeter.jpg"),
    ("逻辑分析仪", "皇晶 LAP-C Pro（32 通道）", "采样率最高 500MHz，配合协议解码软件使用", "数字电路实验室", "logic.jpg"),
    ("FPGA 开发板", "Xilinx Artix-7 XC7A100T", "烧写程序需在断电状态插拔下载线", "数字电路实验室", "fpga.jpg"),
    ("数字电路实验箱", "天煌 THD-2", "支持组合/时序逻辑实验，芯片缺口朝左插装", "数字电路实验室", "expbox.jpg"),
    ("直流电子负载", "艾德克斯 IT8511A+（150W）", "测试时注意散热，勿覆盖通风口", "数字电路实验室", "eload.jpg"),

    # ---- 网络安全实验室：攻防靶场设备（简介：隔离网段、漏洞靶机、防火墙、渗透工具）----
    ("硬件防火墙", "华为 USG6305E", "安全策略实验用，实验后恢复默认策略", "网络安全实验室", "firewall.jpg"),
    ("漏洞靶机服务器", "戴尔 R740（2×Xeon 4214/128GB）", "靶场环境专用，禁止存放个人数据", "网络安全实验室", "server.jpg"),
    ("渗透测试笔记本", "联想 ThinkPad X1（i7/32GB/2TB）", "仅限在隔离网段内使用，禁止接入外网", "网络安全实验室", "laptop.jpg"),
    ("安全审计系统", "绿盟 NSAS（软硬件一体）", "用于日志审计实验，审计记录仅教学使用", "网络安全实验室", "server.jpg"),

    # ---- 机器人与智能控制实验室：本体 + 运动控制 + 机器视觉 + 加工工具（简介：机器人、机械臂、运动控制、机器视觉）----
    ("六轴机械臂", "越疆 Dobot Magician（教育版）", "操作前确认工作区无人，急停按钮随时可用", "机器人与智能控制实验室", "robotarm.jpg"),
    ("移动机器人平台", "松灵 Scout Mini（差速轮式）", "底盘电量低于 20% 需充电后再实验", "机器人与智能控制实验室", "mobilerobot.jpg"),
    ("运动控制器", "雷赛 SMC304（四轴脉冲型）", "连接电机前确认使能关闭，防止飞车", "机器人与智能控制实验室", "motionctrl.jpg"),
    ("工业相机", "海康 MV-CE050（500 万像素）", "配套镜头与光源使用，镜头请勿用手直接擦拭", "机器人与智能控制实验室", "camera.jpg"),
    ("3D 打印机", "创想三维 CR-10S Pro", "打印前调平热床，打印中勿触碰运动部件", "机器人与智能控制实验室", "printer3d.jpg"),
    ("激光切割机", "大族粤铭 CMA0604（60W）", "必须在指导教师陪同下使用，加工材料需报备", "机器人与智能控制实验室", "lasercutter.jpg"),

    # ---- 计算机组成原理实验室：示波器类观测仪器（简介：组成原理实验箱与示波器）----
    ("数字示波器", "鼎阳 SDS1104X-E（100MHz 四通道）", "使用前先校准探头，测量高压信号需注意安全", "计算机组成原理实验室", "oscilloscope.jpg"),
    ("示波记录仪", "横河 DL350（便携式）", "支持长时间波形记录，存储卡用后清空", "计算机组成原理实验室", "oscilloscope.jpg"),
]

SQL_DIR = pathlib.Path(__file__).resolve().parent.parent / "sql"
OUT_FILE = SQL_DIR / "equipment_seed.sql"


def esc(s: str) -> str:
    """SQL 字符串转义：单引号翻倍（本数据里没有引号，双保险）"""
    return s.replace("'", "''")


def build_rows(lab_ids_by_name: dict[str, int]) -> list[tuple[int, str, str, str, int, str, str]]:
    """把 ITEMS 拼成 (lab_id, name, spec, quantity, desc, img, status) 行

    lab_id 按实验室名查表得到：名字查不到就报错退出——宁可失败也不要
    "随机/瞎挂"。数量保持 1~80 随机，但用固定随机种子，多次运行生成的
    SQL 内容一致（方便 diff）。
    """
    missing = sorted({lab for *_, lab, _img in ITEMS} - set(lab_ids_by_name))
    if missing:
        raise SystemExit(f"lab 表里找不到这些实验室：{', '.join(missing)}，请先核对 labs_seed.sql")

    random.seed(42)
    rows = []
    for name, spec, desc, lab_name, img in ITEMS:
        rows.append(
            (
                lab_ids_by_name[lab_name],
                name,
                spec,
                random.randint(1, 80),
                desc,
                f"/uploads/equ/{img}",
                "1",
            )
        )
    return rows


def render_sql(rows: list[tuple[int, str, str, str, int, str, str]]) -> str:
    values = ",\n".join(
        f"({lab_id}, '{esc(name)}', '{esc(spec)}', {qty}, '{esc(desc)}', '{img}', {status}, NOW(), NOW())"
        for lab_id, name, spec, qty, desc, img, status in rows
    )
    return (
        "-- 设备种子数据：40 台设备，按设备类型与实验室方向的对应关系精确挂靠\n"
        "--   （示波器 → 计算机组成原理、机械臂 → 机器人、防火墙 → 网络安全……）\n"
        "-- 说明：img 全部指向 uploads/equ/ 下与设备匹配的分类图片；status 全 1（正常）；\n"
        "--       数量 1~80（固定随机种子，多次生成结果一致）。\n"
        "--       重新执行会再插 40 条（id 自增），清空重来先执行 DELETE FROM equipment;\n\n"
        "INSERT INTO equipment (lab_id, name, spec, quantity, description, img, status, create_time, update_time) VALUES\n"
        + values
        + ";\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="生成并导入设备种子数据（设备按实验室方向精确挂靠）")
    parser.add_argument(
        "--sql-only",
        action="store_true",
        help="只生成 sql/equipment_seed.sql，不导入数据库",
    )
    args = parser.parse_args()

    # 1. 读现有实验室 id，按名字建索引
    with engine.connect() as conn:
        lab_ids_by_name = {
            r[1]: r[0] for r in conn.execute(text("SELECT id, name FROM lab ORDER BY id"))
        }
    if not lab_ids_by_name:
        raise SystemExit("lab 表是空的：先导入 sql/labs_seed.sql 再跑本脚本")

    # 2. 拼 SQL 写文件
    rows = build_rows(lab_ids_by_name)
    sql = render_sql(rows)
    OUT_FILE.parent.mkdir(exist_ok=True)
    OUT_FILE.write_text(sql, encoding="utf-8")
    print(f"已生成 {OUT_FILE}")

    if args.sql_only:
        return

    # 3. 导入数据库并验证
    stmts = [s for s in sql.split(";") if s.strip() and not s.strip().startswith("--")]
    with engine.begin() as conn:
        for s in stmts:
            conn.execute(text(s))
    with engine.connect() as conn:
        total = conn.execute(text("SELECT COUNT(*) FROM equipment")).scalar()
        print(f"equipment 表总行数: {total}")
        rows = conn.execute(
            text(
                "SELECT l.name, COUNT(*) FROM equipment e "
                "JOIN lab l ON e.lab_id = l.id GROUP BY l.id, l.name ORDER BY l.id"
            )
        ).fetchall()
        for lab_name, cnt in rows:
            print(f"  {lab_name}: {cnt} 台")


if __name__ == "__main__":
    main()

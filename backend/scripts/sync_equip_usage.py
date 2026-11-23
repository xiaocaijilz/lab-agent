# -*- coding: utf-8 -*-
"""把"缺用途句"的设备描述同步进 equipment_seed.sql（一次性维护脚本）
2026-11-22 外部评测 Q04 暴露：设备文档只写注意事项不写用途，检索/回答都会
偏向字面匹配的设备。DB 已手工更新 15 台，本脚本把同一批修正同步进种子文件，
保证 docker 初始化/未来重建拿到同样的数据。用法（backend 目录下）：
    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/sync_equip_usage.py
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FIXES = {
    "数字万用表": "用于电压、电流、电阻等基础电参数的测量；测电流后表笔插回电压插孔，避免下次误测烧表",
    "逻辑分析仪": "用于数字信号时序分析与多通道逻辑状态观测；采样率最高 500MHz，配合协议解码软件使用",
    "FPGA 开发板": "用于可编程逻辑器件开发与 FPGA 入门实验；烧写程序需在断电状态插拔下载线",
    "温湿度传感器模块": "用于环境温湿度数据采集与物联网感知层实验；量程 -40~80 摄氏度，接线注意电源极性",
    "六轴机械臂": "用于机器人运动控制、轨迹规划与示教编程实验；操作前确认工作区无人，急停按钮随时可用",
    "运动控制器": "用于多轴伺服电机联动控制与运动控制实验；连接电机前确认使能关闭，防止飞车",
    "工业相机": "用于机器视觉图像采集与视觉检测实验；配套镜头与光源使用，镜头请勿用手直接擦拭",
    "恒温焊台": "用于电子元器件焊接与维修；使用后调至最低温度并关闭电源，海绵保持湿润",
    "直流电子负载": "用于电源带载测试与负载特性分析；测试时注意散热，勿覆盖通风口",
    "防静电工作台": "用于电子装配、焊接与调试操作；焊接与装配操作区，腕带需与接地柱可靠连接",
    "漏洞靶机服务器": "用于网络安全攻防演练与漏洞复现实训；靶场环境专用，禁止存放个人数据",
    "机架式服务器": "用于大数据平台与虚拟化集群计算节点；虚拟化平台宿主机，重启需提前申请",
    "核心交换机": "用于集群网络核心互联与高速数据交换；集群网络核心设备，配置变更需记录台账",
    "开发工作站": "用于软件开发、编译调试与课程设计；每人固定机位，下机时注销账号",
    "教学投影仪": "用于课堂教学演示与汇报展示；教师机专属，遥控器在讲台抽屉",
}


def main() -> None:
    seed_path = Path(__file__).resolve().parent.parent / "sql" / "equipment_seed.sql"
    text = seed_path.read_text(encoding="utf-8")
    ok = 0
    for name, desc in FIXES.items():
        # 种子行格式： (lab_id, '名称', '规格', 数量, '描述', 'img', 1, NOW(), NOW()),
        pattern = re.compile(
            r"(\(\d+, '" + re.escape(name) + r"', '[^']*', \d+, ')[^']*(')"
        )
        text, cnt = pattern.subn(lambda m: m.group(1) + desc + m.group(2), text)
        ok += cnt
        if cnt == 0:
            print(f"未命中种子行: {name}")
    seed_path.write_text(text, encoding="utf-8")
    print(f"种子文件同步 {ok}/{len(FIXES)} 行")


if __name__ == "__main__":
    main()

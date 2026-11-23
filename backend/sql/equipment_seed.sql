-- 设备种子数据：40 台设备，按设备类型与实验室方向的对应关系精确挂靠
--   （示波器 → 计算机组成原理、机械臂 → 机器人、防火墙 → 网络安全……）
-- 说明：img 全部指向 uploads/equ/ 下与设备匹配的分类图片；status 全 1（正常）；
--       数量按真实度分层（2026-10-22 重调）：工位类设备 ≈ 实验室容量（一工位一台），
--       贵重/专用设备 1~8 台（共享使用）；全部满足 数量 ≤ 所属实验室容量。
--       重新执行会再插 40 条（id 自增），清空重来先执行 DELETE FROM equipment;

INSERT INTO equipment (lab_id, name, spec, quantity, description, img, status, create_time, update_time) VALUES
(8, '数字示波器', '鼎阳 SDS1104X-E（100MHz 四通道）', 40, '使用前先校准探头，测量高压信号需注意安全', '/uploads/equ/oscilloscope.jpg', 1, NOW(), NOW()),
(8, '示波记录仪', '横河 DL350（便携式）', 3, '支持长时间波形记录，存储卡用后清空', '/uploads/equ/oscilloscope.jpg', 1, NOW(), NOW()),
(9, '三层交换机', '华为 S5735S-L48T4X-A（48 口千兆）', 6, '用于组网实验，配置改动实验后需恢复初始配置', '/uploads/equ/switch.jpg', 1, NOW(), NOW()),
(9, '企业路由器', '华为 AR6120（多业务网关）', 8, '支持静态路由与动态路由实验，使用后恢复出厂设置', '/uploads/equ/router.jpg', 1, NOW(), NOW()),
(9, '千兆交换机', 'TP-LINK TL-SG1048（48 口）', 20, '普通接入层设备，跳线需按座位编号插接', '/uploads/equ/switch.jpg', 1, NOW(), NOW()),
(9, '网络测试仪', '福禄克 DSX-6000', 3, '线缆认证测试用，测试完导出报告并归还', '/uploads/equ/cabletester.jpg', 1, NOW(), NOW()),
(10, 'STM32 实验平台', '正点原子战舰 V4（STM32F407）', 30, '集成常用外设模块，支持裸机与 RTOS 实验', '/uploads/equ/stm32.jpg', 1, NOW(), NOW()),
(10, '嵌入式开发板', '树莓派 5（8GB 版）', 30, '支持 Linux 嵌入式开发，SD 卡镜像请勿随意格式化', '/uploads/equ/rpi.jpg', 1, NOW(), NOW()),
(10, '嵌入式仿真器', 'J-Link V11', 30, '支持 Cortex-M 全系列调试下载，用完归还至指定位置', '/uploads/equ/jlink.jpg', 1, NOW(), NOW()),
(10, '恒温焊台', '快克 203H（90W 高频）', 12, '用于电子元器件焊接与维修；使用后调至最低温度并关闭电源，海绵保持湿润', '/uploads/equ/soldering.jpg', 1, NOW(), NOW()),
(10, '防静电工作台', '定制（1800×800mm 带接地）', 15, '用于电子装配、焊接与调试操作；焊接与装配操作区，腕带需与接地柱可靠连接', '/uploads/equ/esdbench.jpg', 1, NOW(), NOW()),
(11, '高性能图形工作站', '戴尔 Precision T5820（Xeon W-2245/64GB/RTX A4000）', 20, '用于图形渲染与仿真计算，请勿安装与教学无关的软件', '/uploads/equ/workstation.jpg', 1, NOW(), NOW()),
(11, '深度学习服务器', '浪潮 NF5280M5（2×Xeon 6248R/8×RTX 3090）', 4, '训练任务需提前预约使用时段，禁止运行挖矿程序', '/uploads/equ/server.jpg', 1, NOW(), NOW()),
(12, '开发工作站', '联想 ThinkStation P620（Ryzen 5945WX/64GB）', 40, '用于软件开发、编译调试与课程设计；每人固定机位，下机时注销账号', '/uploads/equ/workstation.jpg', 1, NOW(), NOW()),
(12, '教学投影仪', '爱普生 CB-2065（5500 流明）', 3, '用于课堂教学演示与汇报展示；教师机专属，遥控器在讲台抽屉', '/uploads/equ/projector.jpg', 1, NOW(), NOW()),
(13, '物联网网关', '研华 ECU-1051（4G+以太网）', 18, '用于物联网数据汇聚实验，需配置对应平台账号', '/uploads/equ/iot.jpg', 1, NOW(), NOW()),
(13, '温湿度传感器模块', 'DHT22（数字输出）', 36, '用于环境温湿度数据采集与物联网感知层实验；量程 -40~80 摄氏度，接线注意电源极性', '/uploads/equ/iot.jpg', 1, NOW(), NOW()),
(13, '无线通信模块', 'ESP32-S3（WiFi+蓝牙双模）', 36, '支持组网与无线通信实验，天线接口勿弯折', '/uploads/equ/iot.jpg', 1, NOW(), NOW()),
(13, '智能摄像头', '海康威视 DS-2CD3T46（400 万像素）', 10, '用于图像采集实验，实验数据仅限教学使用', '/uploads/equ/camera.jpg', 1, NOW(), NOW()),
(13, '频谱分析仪', '鼎阳 SSA3021X（9kHz-2.1GHz）', 4, '输入功率不可超过 +30dBm，防止烧毁前端', '/uploads/equ/spectrumanalyzer.jpg', 1, NOW(), NOW()),
(14, '机架式服务器', '戴尔 R750（2×Xeon 6330/256GB）', 4, '用于大数据平台与虚拟化集群计算节点；虚拟化平台宿主机，重启需提前申请', '/uploads/equ/server.jpg', 1, NOW(), NOW()),
(14, '核心交换机', '华为 S12700E', 2, '用于集群网络核心互联与高速数据交换；集群网络核心设备，配置变更需记录台账', '/uploads/equ/switch.jpg', 1, NOW(), NOW()),
(14, '存储服务器', '浪潮 AS2200G2（24 盘位）', 4, '存放实验数据，每日自动备份', '/uploads/equ/server.jpg', 1, NOW(), NOW()),
(15, '函数信号发生器', '普源 DG1022Z（25MHz 双通道）', 48, '可输出正弦/方波/三角波，实验后关闭输出', '/uploads/equ/siggen.jpg', 1, NOW(), NOW()),
(15, '直流稳压电源', '固纬 GPS-4303C（双路 0-30V/3A）', 48, '输出端严禁短路，实验前检查限流旋钮', '/uploads/equ/powersupply.jpg', 1, NOW(), NOW()),
(15, '数字万用表', '福禄克 F15B+（四位半）', 48, '用于电压、电流、电阻等基础电参数的测量；测电流后表笔插回电压插孔，避免下次误测烧表', '/uploads/equ/multimeter.jpg', 1, NOW(), NOW()),
(15, '逻辑分析仪', '皇晶 LAP-C Pro（32 通道）', 6, '用于数字信号时序分析与多通道逻辑状态观测；采样率最高 500MHz，配合协议解码软件使用', '/uploads/equ/logic.jpg', 1, NOW(), NOW()),
(15, 'FPGA 开发板', 'Xilinx Artix-7 XC7A100T', 24, '用于可编程逻辑器件开发与 FPGA 入门实验；烧写程序需在断电状态插拔下载线', '/uploads/equ/fpga.jpg', 1, NOW(), NOW()),
(15, '数字电路实验箱', '天煌 THD-2', 48, '支持组合/时序逻辑实验，芯片缺口朝左插装', '/uploads/equ/expbox.jpg', 1, NOW(), NOW()),
(15, '直流电子负载', '艾德克斯 IT8511A+（150W）', 3, '用于电源带载测试与负载特性分析；测试时注意散热，勿覆盖通风口', '/uploads/equ/eload.jpg', 1, NOW(), NOW()),
(16, '硬件防火墙', '华为 USG6305E', 4, '安全策略实验用，实验后恢复默认策略', '/uploads/equ/firewall.jpg', 1, NOW(), NOW()),
(16, '漏洞靶机服务器', '戴尔 R740（2×Xeon 4214/128GB）', 4, '用于网络安全攻防演练与漏洞复现实训；靶场环境专用，禁止存放个人数据', '/uploads/equ/server.jpg', 1, NOW(), NOW()),
(16, '渗透测试笔记本', '联想 ThinkPad X1（i7/32GB/2TB）', 15, '仅限在隔离网段内使用，禁止接入外网', '/uploads/equ/laptop.jpg', 1, NOW(), NOW()),
(16, '安全审计系统', '绿盟 NSAS（软硬件一体）', 2, '用于日志审计实验，审计记录仅教学使用', '/uploads/equ/server.jpg', 1, NOW(), NOW()),
(17, '六轴机械臂', '越疆 Dobot Magician（教育版）', 6, '用于机器人运动控制、轨迹规划与示教编程实验；操作前确认工作区无人，急停按钮随时可用', '/uploads/equ/robotarm.jpg', 1, NOW(), NOW()),
(17, '移动机器人平台', '松灵 Scout Mini（差速轮式）', 4, '底盘电量低于 20% 需充电后再实验', '/uploads/equ/mobilerobot.jpg', 1, NOW(), NOW()),
(17, '运动控制器', '雷赛 SMC304（四轴脉冲型）', 8, '用于多轴伺服电机联动控制与运动控制实验；连接电机前确认使能关闭，防止飞车', '/uploads/equ/motionctrl.jpg', 1, NOW(), NOW()),
(17, '工业相机', '海康 MV-CE050（500 万像素）', 8, '用于机器视觉图像采集与视觉检测实验；配套镜头与光源使用，镜头请勿用手直接擦拭', '/uploads/equ/camera.jpg', 1, NOW(), NOW()),
(17, '3D 打印机', '创想三维 CR-10S Pro', 4, '打印前调平热床，打印中勿触碰运动部件', '/uploads/equ/printer3d.jpg', 1, NOW(), NOW()),
(17, '激光切割机', '大族粤铭 CMA0604（60W）', 2, '必须在指导教师陪同下使用，加工材料需报备', '/uploads/equ/lasercutter.jpg', 1, NOW(), NOW());

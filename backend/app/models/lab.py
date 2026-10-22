"""实验室表模型：lab

预约系统的核心实体之一：一个实验室一行，学生预约时挑的就是它。
字段约定和 models/user.py 一脉相承：status 的 0/1 语义、
img 存 /uploads/xxx 相对路径（不存完整域名，换域名不用改库）。
"""

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Lab(Base):
    """实验室信息表"""

    __tablename__ = "lab"

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="实验室名称",
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="实验室简介。用 Text 而不是 String：简介可能上百字，VARCHAR 上限小且要提前定长度",
    )

    img: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="图片：/uploads/xxx 相对路径，约定同 user.avatar（走 vite 代理直接加载）",
    )

    location: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="位置（楼栋/房间号等）",
    )

    capacity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="容纳人数",
    )

    # 时间为什么用 String(5) 而不是 MySQL 的 TIME 类型：
    # 前端 el-time-picker 配 value-format="HH:mm" 产出的就是 "08:00" 这种字符串，
    # 存取两端都不用再在 datetime.time 和字符串之间来回转换；
    # 而且 HH:mm 是定长补零格式，字符串直接比大小 == 按时间比先后
    # （"08:00" < "18:00"），"关闭时间必须晚于开放时间"的校验一行就能写。
    # 格式由 schemas/lab.py 的 TIME_PATTERN 正则兜底，非法值进不了库
    open_time: Mapped[str] = mapped_column(
        String(5),
        nullable=False,
        comment="开放时间，格式 HH:mm（如 08:00）",
    )

    close_time: Mapped[str] = mapped_column(
        String(5),
        nullable=False,
        comment="关闭时间，格式 HH:mm（如 18:00）",
    )

    status: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        comment="状态：0=停用（不可预约），1=开放",
    )

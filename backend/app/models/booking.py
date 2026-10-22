"""预约记录表模型：booking

一行 = 一个学生对一间实验室（或实验室里的某台设备）在某天某个时间段的预约。
预约对象有两种：equipment_id 为 NULL = 约整间实验室，非 NULL = 约这台设备
（设备预约时 lab_id 仍存，= 设备的所属实验室）。
字段约定沿用项目惯例：status 的 0~4 五态语义、时间用 String(5) 存 HH:mm
（理由见 models/lab.py 的注释——定长补零字符串直接比大小 == 按时间比先后，
"时段冲突"的查询条件才能写成 start_time < x AND end_time > y）。

审核流：预约提交后是"待审核"（1），管理员审核通过（2）/拒绝（3）才算结束；
"预约时段（book_date + end_time）已过仍未审核"的单子自动"过期"（4）。
过期不新增列、不存审核人/审核时间，由服务层的 _expire_stale 在查询/审核
入口惰性物化（项目没有定时任务，见 services/booking.py）。

外键和 equipment.lab_id 一样**故意不写 ondelete="CASCADE"**：
实验室/用户被预约引用时删不掉（RESTRICT），由服务层先查一遍给出友好提示
（delete_lab / delete_user 里都有对应检查），而不是悄悄连带删数据。
"""

from datetime import date

from sqlalchemy import Date, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Booking(Base):
    """预约信息表"""

    __tablename__ = "booking"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("user.id"),  # 不写 ON DELETE CASCADE（见文件头注释）
        nullable=False,
        comment="预约人 ID（外键 → user.id）",
    )

    lab_id: Mapped[int] = mapped_column(
        ForeignKey("lab.id"),  # 不写 ON DELETE CASCADE（见文件头注释）
        nullable=False,
        comment="预约的实验室 ID（外键 → lab.id）",
    )

    equipment_id: Mapped[int | None] = mapped_column(
        ForeignKey("equipment.id"),  # 不写 ON DELETE CASCADE（见文件头注释）
        nullable=True,
        comment="预约的设备 ID（外键 → equipment.id）；NULL=预约整间实验室，非 NULL=预约这台设备",
    )

    book_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="预约日期（只存日期，时段看 start_time / end_time）",
    )

    start_time: Mapped[str] = mapped_column(
        String(5),
        nullable=False,
        comment="开始时间 HH:mm（如 09:00）",
    )

    end_time: Mapped[str] = mapped_column(
        String(5),
        nullable=False,
        comment="结束时间 HH:mm（如 10:00）",
    )

    remark: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="备注（实验内容等，可选）",
    )

    status: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        comment="状态：0=已取消，1=待审核，2=已通过，3=已拒绝，4=已过期（审核流见文件头注释）",
    )

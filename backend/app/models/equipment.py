"""设备表模型：equipment

设备挂靠在实验室下面：一行设备永远属于一个实验室（lab_id 外键 NOT NULL）。
字段约定和 models/lab.py 一脉相承：status 的 0/1 语义、
img 存 /uploads/xxx 相对路径、说明用 Text 不用 String。

外键这里**故意不写 ondelete="CASCADE"**：让"实验室下面还有设备"时删实验室
被 MySQL 的外键约束挡下来（RESTRICT），由 services/lab.py 的 delete_lab 先
查一遍给出友好的 400 提示——学生能学到"外键被引用时不能删父行"，而不是
看到 CASCADE 悄悄把设备连带删掉。
"""

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Equipment(Base):
    """设备信息表"""

    __tablename__ = "equipment"

    lab_id: Mapped[int] = mapped_column(
        ForeignKey("lab.id"),  # 外键：不写 ON DELETE CASCADE（见文件头注释）
        nullable=False,
        comment="所属实验室 ID（外键 → lab.id）",
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="设备名称",
    )

    spec: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="规格型号（如 3D 打印机的打印尺寸、显微镜的放大倍数）",
    )

    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="数量：0=无库存（设备登记了但暂无可借的台数），上限由 schema 的 le=10000 约束",
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="设备说明（用途、注意事项等）。用 Text 的理由同 lab.description",
    )

    img: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="图片：/uploads/xxx 相对路径，约定同 user.avatar（走 vite 代理直接加载）",
    )

    status: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        comment="状态：0=停用（不可借），1=正常",
    )

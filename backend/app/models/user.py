"""用户表模型：user

学生和管理员共用这一张表，靠 role 字段区分身份。
"""

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class User(Base):
    """用户信息表"""

    __tablename__ = "user"

    account: Mapped[str] = mapped_column(
        String(50),
        unique=True,  # 账号唯一：登录时靠它查人，两个用户不能重名账号
        nullable=False,
        comment="账号（登录用）",
    )

    password: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="密码。注意：真实项目绝不能存明文，要存哈希（bcrypt 等）；"
        "长度给 255 是因为哈希串比原始密码长得多",
    )

    name: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="名称（姓名或昵称）",
    )

    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="student",  # default 是"代码层面"的默认值：用 ORM 新增记录时自动填
        comment="角色：student=学生，admin=管理员",
    )

    email: Mapped[str | None] = mapped_column(
        String(100),
        unique=True,
        nullable=True,  # 可留空。MySQL 的 unique 索引允许多个 NULL，不会冲突
        comment="邮箱",
    )

    phone: Mapped[str | None] = mapped_column(
        String(20),
        unique=True,
        nullable=True,
        comment="手机号",
    )

    avatar: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="头像：存图片的 URL 或文件路径，前端拿到后直接展示",
    )

    status: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        comment="状态：0=禁用（不能登录/预约），1=正常",
    )

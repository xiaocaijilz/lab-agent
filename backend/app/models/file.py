"""文件表模型：file

记录"用户上传的文件"（本轮用于个人信息里的头像图片，但表本身不挑文件类型）。
一条记录对应磁盘 uploads/ 目录里的一个文件：uploads/<stored_name> ←→ 表里的一行。

两个关键设计（下面字段里还会再提）：
  · 磁盘上的存储名用 uuid 随机串，不用原始文件名——两个用户都传"头像.png"
    会互相覆盖；而且原始名字里可能藏路径（../../xxx），是"路径穿越"攻击的常见入口
  · url 存相对路径 /uploads/xxx，不存 http://127.0.0.1:8000/...
    ——以后换域名、换端口，库里的数据不用动
"""

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class File(Base):
    """上传文件表"""

    __tablename__ = "file"

    filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="原始文件名（用户上传时叫的名字，可以含中文；只存库里，不用于磁盘路径）",
    )

    stored_name: Mapped[str] = mapped_column(
        String(255),
        unique=True,  # 磁盘上不能重名，unique 兜底防止极端情况下 uuid 撞车
        nullable=False,
        comment="磁盘上的存储名：uuid4().hex + 小写扩展名，唯一且不含路径分隔符",
    )

    size: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="文件大小（字节）。INT 最大约 2GB，50MB 的上传上限绰绰有余",
    )

    content_type: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="MIME 类型（来自上传请求头，是客户端自己填的，仅供参考、不做安全判断）",
    )

    url: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="访问地址：/uploads/<stored_name> 这种相对路径。"
        "前端 <img src> 直接用它；以后存进 user.avatar 的也是这个值",
    )

    uploader_id: Mapped[int] = mapped_column(
        ForeignKey("user.id"),  # 外键：这个文件是谁传的，删除时用来校验权限
        nullable=False,
        comment="上传者用户 ID（外键 → user.id）",
    )

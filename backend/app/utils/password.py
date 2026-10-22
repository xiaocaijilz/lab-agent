"""密码工具：明文 → 哈希、比对明文和哈希

这里只放"处理明文密码"的函数，明文本身永远不会被存下来——
数据库里只有哈希串（见 app/models/user.py 的 password 字段注释）。
注册、登录、改密码三个接口共用这一份，改哈希算法只动这一个文件。
"""

import bcrypt


def hash_password(plain: str) -> str:
    """明文密码 → 哈希串（注册、改密码时用）

    bcrypt 的特点：同一个密码每次哈希出来的结果都不一样（自动掺随机盐），
    所以比对密码不能用 ==，必须用下面专门的 checkpw。
    """
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """比对明文和哈希是否匹配（登录时用）"""
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))

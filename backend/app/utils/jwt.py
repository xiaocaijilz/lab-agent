"""JWT 工具：签发 token、解析 token

只做"字符串层面的"编解码，不认识数据库、不认识用户表——
token 里放什么、解析出来之后怎么用，由调用方决定。
这样它才能被任何模块复用（登录签发用，以后做刷新 token、重置密码链接也能用）。
"""

from datetime import datetime, timedelta, timezone

import jwt

from app.config import JWT_ALGORITHM, SECRET_KEY, TOKEN_EXPIRE_MINUTES


def create_access_token(user_id: int, role: str) -> str:
    """给指定用户签发 token（登录成功时用）

    重要概念：JWT 不是加密，是签名。
    任何人拿到 token 都能解开看到里面的内容，只是改任何一个字签名就对不上，
    校验时会被识破。所以 token 里只能放"不怕被人看"的东西（user_id、role），
    绝不能放密码。
    """
    payload = {
        "sub": str(user_id),  # sub 是 JWT 的约定字段名，表示"这个 token 是谁的"
        "role": role,
        # exp = 过期时间；datetime 必须带时区（timezone.utc），否则 pyjwt 会报错
        "exp": datetime.now(timezone.utc) + timedelta(minutes=TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    """解析并校验 token，返回里面的 payload

    能返回就说明：签名对得上（是本服务用 SECRET_KEY 签的）、没过期。
    签名对不上 / 过期 / 格式不对时，抛出 pyjwt 的异常（InvalidTokenError 一族），
    由调用方决定怎么处理——这里只负责验签和解析，
    不判断用户是否存在（那是数据库的事，见 app/dependencies/auth.py）。
    """
    return jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM])

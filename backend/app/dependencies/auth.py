"""认证依赖："当前用户"依赖 + 权限判断

对应 FastAPI 官方教程里 dependencies 文件夹的 auth 部分，
本文件放在 app/dependencies/ 下，import 路径是：
    from app.dependencies.auth import get_current_user

和 utils 包的分工（都跟登录有关，但层次不同）：
    utils/jwt.py      —— 纯工具：签发/解析 token 字符串
    utils/password.py —— 纯工具：密码哈希/比对
    auth.py           —— 业务：把"解析 token → 查库 → 还原用户"串成依赖函数，
                         供所有需要登录态的接口复用
"""

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.utils.jwt import decode_token

# HTTPBearer：负责从请求头 Authorization: Bearer <token> 里把 token 抠出来
# auto_error=False：请求没带 token 时不让它自动报错，我们自己在下面统一返回 401
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """依赖函数：从请求头的 token 还原"当前登录用户"

    流程：抠 token → utils 验签解析 → 按 token 里的 user_id 查库。
    用法：接口参数里写 Depends(get_current_user)，
    接口函数里就能直接拿到登录用户；没登录、token 过期/伪造时自动返回 401。
    """
    if credentials is None:
        raise HTTPException(status_code=401, detail="未登录，请先登录")

    try:
        # utils/jwt.py 只负责验签和解析；用户存不存在是数据库的事，在这里查
        payload = decode_token(credentials.credentials)
    except jwt.ExpiredSignatureError:
        # 注意顺序：ExpiredSignatureError 是 InvalidTokenError 的子类，
        # 必须写在前面单独 catch，否则会被下面那条笼统的提示吞掉
        raise HTTPException(status_code=401, detail="登录已过期，请重新登录")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="登录凭证无效")

    user = db.get(User, int(payload["sub"]))
    if user is None:
        # 可能是 token 还有效但用户已被删除
        raise HTTPException(status_code=401, detail="用户不存在")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    """依赖函数：要求当前用户是管理员，否则 403

    用法：管理员专属接口写 Depends(require_admin)，
    学生调了会被自动拒绝，接口函数里不用再写 if 判断。
    """
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可操作")
    return user

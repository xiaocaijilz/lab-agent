"""认证业务逻辑：登录、注册

api/auth.py 只负责收请求、把业务交给本文件，真正的逻辑都在这：
    登录：查库找到账号对应的用户 → 比对密码哈希 → 状态检查 → 签发 token 返回。
    注册：查重（账号/邮箱/手机号）→ 密码哈希 → 落库 → 返回新用户信息。

这就是"与数据库的数据校验对比"发生的地方——
登录时账号、密码、状态三样东西，都要和数据库里的记录逐一对上；
注册时反过来，要保证写进数据库的记录和库里的都不冲突。
"""

from sqlalchemy.orm import Session

from app.common.response import error, success
from app.models import User
from app.schemas import LoginOut, RegisterOut, UserLogin, UserOut, UserRegister
from app.utils.jwt import create_access_token
from app.utils.password import hash_password, verify_password


def login(data: UserLogin, db: Session):
    """登录业务：校验账号密码，成功返回 token + 用户信息

    成功返回 success(...)、失败返回 error(...)——响应体都是统一格式
    {code, message, data}，error() 还会同步把 HTTP 状态码设成 code。
    """

    # 1. 按账号查用户。密码不能这样查——库里存的是哈希，明文直接比对不了
    user = db.query(User).filter(User.account == data.account).first()

    # 2. 账号不存在、密码不对，返回同一个提示。
    #    故意不区分"账号不存在"和"密码错误"：区分了等于帮攻击者
    #    试探出哪些账号是真实存在的（撞库攻击的第一步）
    if user is None or not verify_password(data.password, user.password):
        return error("账号或密码错误", code=401)

    # 3. 状态检查：被禁用的账号，密码正确也不让登录
    if user.status == 0:
        return error("账号已被禁用，请联系管理员", code=403)

    # 4. 全对上之后：签发 token，把"安全版"用户信息一起返回
    token = create_access_token(user.id, user.role)
    return success(LoginOut(token=token, user=UserOut.model_validate(user)))


def register(data: UserRegister, db: Session):
    """注册业务：学生自助注册账号

    role 不在请求体里（见 schemas/auth.py 的 UserRegister 注释）：
    注册进来的人一律是 student，管理员账号由后台手动创建，
    否则任何人都能注册成管理员，系统就没有"管理"可言了。
    """

    # 1. 查重：account / email / phone 在表里都有唯一约束，
    #    不先查的话，撞了唯一索引时 db.commit() 会抛 IntegrityError，直接变 500
    if db.query(User).filter(User.account == data.account).first():
        return error("该账号已被注册", code=400)
    if data.email is not None:
        taken = db.query(User).filter(User.email == data.email).first()
        if taken:
            return error("该邮箱已被其他账号使用", code=400)
    if data.phone is not None:
        taken = db.query(User).filter(User.phone == data.phone).first()
        if taken:
            return error("该手机号已被其他账号使用", code=400)

    # 2. 明文密码绝不能入库：先哈希成串再存（见 utils/password.py）。
    #    role / status 不用传：User 模型里已定义默认值（student / 1=正常）
    user = User(
        account=data.account,
        password=hash_password(data.password),
        name=data.name,
        email=data.email,
        phone=data.phone,
    )

    # 3. 落库：add 加进会话 → commit 提交事务，改动才真正写进 MySQL
    db.add(user)
    db.commit()
    db.refresh(user)  # 重新读一遍，拿到数据库生成的自增 id 等值
    return success(RegisterOut.model_validate(user))

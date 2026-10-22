"""认证相关的接口数据模型：登录 / 注册的请求体、响应体

和 schemas/user.py 的分工：
    auth.py —— 管"登录 / 注册"的数据形状（认证接口成对定义：进去什么样、出来什么样）
    user.py —— 管"用户资料"的数据形状（改资料、用户信息返回）

两个认证接口的"请求体 → 响应体"在本文件里一眼看全：
    POST /api/auth/login     UserLogin    → LoginOut
    POST /api/auth/register  UserRegister → RegisterOut
"""

from pydantic import BaseModel, Field

from app.schemas.user import UserOut


class UserLogin(BaseModel):
    """登录请求体：前端只发账号 + 密码两个字段"""

    account: str = Field(min_length=1, max_length=50, description="账号")
    password: str = Field(min_length=1, max_length=255, description="密码")


class LoginOut(BaseModel):
    """登录成功响应体：token + 用户信息

    token 的使用约定（前后端协作的关键）：
      前端把 token 存进 localStorage，以后每次请求都在请求头里带
      Authorization: Bearer <token>，后端靠它识别"你是谁"，
      不用每次都重新输账号密码。
    """

    token: str = Field(description="访问令牌")
    user: UserOut = Field(description="登录用户信息（不含密码）")


class UserRegister(BaseModel):
    """注册请求体：学生自助注册用

    注意这里故意没有 role 字段：注册进来的人一律是 student，
    管理员账号由后台手动创建，否则任何人都能注册成管理员。
    """

    account: str = Field(min_length=3, max_length=50, description="账号（3~50 字符）")
    password: str = Field(min_length=6, max_length=255, description="密码（至少 6 位）")
    name: str = Field(min_length=1, max_length=50, description="姓名/昵称")
    email: str | None = Field(default=None, max_length=100, description="邮箱（可选）")
    phone: str | None = Field(default=None, max_length=20, description="手机号（可选）")


class RegisterOut(UserOut):
    """注册成功响应体：新注册用户的信息（不含密码）

    字段直接继承 UserOut，不重复写一遍——注册返回的就是"安全版用户信息"本身。
    单独起这个名字有两个好处：
      1. 语义清楚：Swagger 文档里注册接口的响应模型就叫 RegisterOut
      2. 以后注册响应要加字段（比如"注册赠送的积分"），在这里加即可，
         不影响其它返回 UserOut 的接口

    和 LoginOut 的区别：注册接口本身不发 token。
    前端的"注册并登录"是注册成功后，紧接着用同一份账号密码再调一次登录接口，
    由登录接口签发 token——注册只管把账号建出来，登录只管发 token，各司其职。
    """

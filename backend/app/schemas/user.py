"""接口数据模型：定义"进/出接口的 JSON 长什么样"

和 models/user.py 的分工：
    models  → 定义数据库表长什么样（存 MySQL）
    schemas → 定义接口数据长什么样（走 HTTP）

数据进接口前先过 schema 校验：缺字段、类型不对的请求会在进入接口函数之前
就被 FastAPI 拦下并返回 422，接口函数里拿到的永远是校验过的数据；
数据出接口前先套 schema 过滤：保证 password 这类敏感字段
永远不会出现在响应 JSON 里。
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class UserUpdate(BaseModel):
    """修改个人信息请求体：所有字段都可选，前端传哪个改哪个

    "可选"靠两样东西实现：
      1. 类型写成 str | None —— 允许值是 None
      2. default=None —— 前端没传这个字段时，值就是 None
    后端判断"为 None 就不动这个字段"即可。

    局限：None 表示"不改"，所以暂时没法把已有邮箱"清空成 null"。
    以后真需要时，用 Pydantic 的 model_fields_set 可以区分
    "前端没传这个字段"和"前端明确传了 null"。
    """

    name: str | None = Field(default=None, max_length=50, description="新姓名/昵称")
    email: str | None = Field(default=None, max_length=100, description="新邮箱")
    phone: str | None = Field(default=None, max_length=20, description="新手机号")
    avatar: str | None = Field(default=None, max_length=255, description="新头像 URL")


class UserCreate(BaseModel):
    """管理员新增用户请求体：账号 / 密码 / 姓名必填，角色可选（默认学生）

    和注册请求体（schemas/auth.py 的 UserRegister）的区别：
      1. 多了 role 字段——管理员创建时可以指定创建管理员还是学生；
         注册接口不开放这个字段，否则任何人都能注册成管理员
      2. 没有 avatar 字段——管理员新建的用户统一用默认头像：
         avatar 保持 null，前端 el-avatar 自动回退显示默认图标
      3. 没有 status 字段——新用户一律正常（1），要禁用等创建完再编辑
    """

    account: str = Field(min_length=3, max_length=50, description="账号（3~50 字符，登录用）")
    password: str = Field(min_length=6, max_length=255, description="初始密码（至少 6 位）")
    name: str = Field(min_length=1, max_length=50, description="姓名/昵称")
    role: str = Field(default="student", max_length=20, description="角色：student=学生，admin=管理员")
    email: str | None = Field(default=None, max_length=100, description="邮箱（可选）")
    phone: str | None = Field(default=None, max_length=20, description="手机号（可选）")


class UserAdminUpdate(BaseModel):
    """管理员编辑用户请求体：所有字段可选，前端传哪个改哪个

    和 UserUpdate（个人改自己资料）的区别：
      1. 多了 role / status——管理员可以改角色、启用/禁用账号
      2. 多了 password——传了就重置密码（个人改密码走 /me/password，必须验旧密码）

    字段语义上的两个特例（和 UserUpdate 的纯 "None=不改" 不同，见服务层注释）：
      · email / phone：传了字段就"以传的值为准"，空串表示清空（写回 null）
      · password：None 表示不重置，非 None（至少 6 位）表示重置成新密码
    """

    name: str | None = Field(default=None, max_length=50, description="新姓名/昵称")
    role: str | None = Field(default=None, max_length=20, description="新角色：student / admin")
    email: str | None = Field(default=None, max_length=100, description="新邮箱（空串=清空）")
    phone: str | None = Field(default=None, max_length=20, description="新手机号（空串=清空）")
    status: int | None = Field(default=None, description="新状态：0=禁用，1=正常")
    password: str | None = Field(default=None, min_length=6, max_length=255, description="新密码（传了才重置）")


class UserPasswordUpdate(BaseModel):
    """修改密码请求体：只收新旧两个密码

    confirm_password（"再输一遍新密码"）故意不收：
    "两次输入一致"是纯前端的表单校验，后端收两个字段就够。

    new_password 的长度规则和注册一致（min_length=6，见 schemas/auth.py 的
    UserRegister），保证"注册的密码"和"改出来的密码"同一套下限。
    """

    old_password: str = Field(min_length=1, max_length=255, description="当前密码")
    new_password: str = Field(min_length=6, max_length=255, description="新密码（至少 6 位）")


class UserOut(BaseModel):
    """用户信息响应体：接口返回给前端的"安全版"用户数据

    两个关键设计：
      1. 没有 password 字段——查询结果套上这个类，密码就不会出现在响应里
      2. from_attributes=True——允许直接从 ORM 对象（User 实例）读属性，
         转换时写 UserOut.model_validate(user) 一行即可，不用手动逐字段复制
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    account: str
    name: str
    role: str
    email: str | None
    phone: str | None
    avatar: str | None
    status: int
    create_time: datetime


class UserListData(BaseModel):
    """用户分页列表的响应数据：total + items 两段

    为什么不用"泛型分页类 Page[UserOut]"：教学项目里"具体类型"一眼能看懂，
    Swagger 文档也直接展开成 total / items 两个字段；
    以后列表要带统计（如"本周新增数"）时，直接在这里加字段即可。

    刻意没有 update_time：列表页只展示创建时间，而 UserOut 是 /me、登录、
    注册等多个接口共用的"用户信息"模型，给它加字段会连累其它接口的响应。
    以后列表真需要 update_time 时，再单独定义一个 UserListItem 模型。
    """

    total: int = Field(description="符合条件的总记录数（不是本页条数）")
    items: list[UserOut] = Field(description="当前页的用户列表")

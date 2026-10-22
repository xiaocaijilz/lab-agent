"""接口数据模型：定义实验室接口"进出 JSON 的形状"

分工同 schemas/user.py：数据进接口前先过 schema 校验（不合格 422），
出接口前套 schema 过滤。LabOut 刻意没有 update_time——理由和 UserOut 一样
（它是多个接口共用的模型，加字段会连累其它接口，见 schemas/user.py 注释）。
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

# HH:mm 的正则：00:00 ~ 23:59，小时补零。
# 前端 el-time-picker（value-format="HH:mm"）产出的格式正好满足；
# 手动调接口时也顺便挡掉 "8:00"、"25:00" 这类格式/取值不对的时间。
# 有了它，"关闭时间晚于开放时间"的服务层校验才能放心用字符串比较（见 services/lab.py）
TIME_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"


class LabCreate(BaseModel):
    """新增实验室请求体：名称/位置/容纳人数/开放关闭时间必填，简介和图片可选

    status 不在请求体里：新建的实验室一律开放（1），要停用等创建完再编辑。
    img 是"图片 URL 字符串"而不是文件本身：前端先用 /api/file/upload 把图传上去，
    拿到 /uploads/xxx 地址后填进这个字段（和换头像一样的两段式）。
    """

    name: str = Field(min_length=1, max_length=100, description="实验室名称")
    description: str | None = Field(default=None, max_length=2000, description="简介（可选）")
    img: str | None = Field(default=None, max_length=255, description="图片 URL（可选）")
    location: str = Field(min_length=1, max_length=100, description="位置（楼栋/房间号等）")
    capacity: int = Field(ge=1, le=10000, description="容纳人数（≥1）")
    open_time: str = Field(pattern=TIME_PATTERN, description="开放时间 HH:mm（如 08:00）")
    close_time: str = Field(pattern=TIME_PATTERN, description="关闭时间 HH:mm（如 18:00）")


class LabUpdate(BaseModel):
    """编辑实验室请求体：所有字段可选，None=不改

    和 UserAdminUpdate 同款语义：
      · description / img：传了字段就"以传的值为准"，空串=清空（写回 null）
      · 其余字段：None=不改
    时间合法性（关闭晚于开放）在服务层校验——只改了一个时间字段时，
    要拿"改了的值"和"库里的旧值"合并起来比，schema 层做不了。
    """

    name: str | None = Field(default=None, max_length=100, description="新名称")
    description: str | None = Field(default=None, max_length=2000, description="新简介（空串=清空）")
    img: str | None = Field(default=None, max_length=255, description="新图片 URL（空串=清空）")
    location: str | None = Field(default=None, max_length=100, description="新位置")
    capacity: int | None = Field(default=None, ge=1, le=10000, description="新容纳人数")
    open_time: str | None = Field(default=None, pattern=TIME_PATTERN, description="新开放时间 HH:mm")
    close_time: str | None = Field(default=None, pattern=TIME_PATTERN, description="新关闭时间 HH:mm")
    status: int | None = Field(default=None, description="新状态：0=停用，1=开放")


class LabOut(BaseModel):
    """实验室信息响应体：接口返回给前端的实验室数据

    from_attributes=True：允许直接从 ORM 对象（Lab 实例）读属性，
    转换时写 LabOut.model_validate(lab) 一行即可（同 UserOut）。
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    img: str | None
    location: str
    capacity: int
    open_time: str
    close_time: str
    status: int
    create_time: datetime


class LabListData(BaseModel):
    """实验室分页列表的响应数据：total + items 两段（同 UserListData）"""

    total: int = Field(description="符合条件的总记录数（不是本页条数）")
    items: list[LabOut] = Field(description="当前页的实验室列表")


class LabOption(BaseModel):
    """实验室下拉选项：只带下拉框用得上的两个字段（id + name）

    设备列表页的"按实验室筛选"下拉用。为什么单独开模型 + 接口，而不是
    复用 /api/lab/list：那个接口是管理员专属的（require_admin），而设备
    列表页对学生也开放（学生只读）——学生页面上的下拉框需要"登录即可"
    的轻量接口，且只要 id/name，不用把位置、容量这些字段也拖过来。
    """

    id: int
    name: str

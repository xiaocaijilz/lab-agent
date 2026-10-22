"""接口数据模型：定义设备接口"进出 JSON 的形状"

分工同 schemas/lab.py：数据进接口前先过 schema 校验（不合格 422），
出接口前套 schema 过滤。

EquipmentOut 比 Equipment 表多 lab_* 五个字段：学生端卡片视图要在设备
图片下面展示实验室的名称/位置/容量/开放时间，学生在页面上只认识这些
"人话"字段（lab_id 是给程序用的，对人不友好）。
它们都是服务层 join Lab 查出来填上的，不是设备表的列——所以必须给
默认值，否则 model_validate(equipment) 读不到这些属性会报错。
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class EquipmentCreate(BaseModel):
    """新增设备请求体：所属实验室/名称/规格/数量必填，说明和图片可选

    status 不在请求体里：新建的设备一律正常（1），要停用等创建完再编辑。
    lab_id 指向的实验室存不存在由服务层校验（不存在返回 404）——schema 只
    管"是不是整数"，"存在性"要查库，schema 层做不了。
    img 是"图片 URL 字符串"而不是文件本身：前端先用 /api/file/upload 把图
    传上去，拿到 /uploads/xxx 地址后填进这个字段（和换头像一样的两段式）。
    """

    lab_id: int = Field(description="所属实验室 ID（必须已存在，服务层校验）")
    name: str = Field(min_length=1, max_length=100, description="设备名称")
    spec: str = Field(min_length=1, max_length=100, description="规格型号")
    quantity: int = Field(ge=0, le=10000, description="数量（0=无库存）")
    description: str | None = Field(default=None, max_length=2000, description="设备说明（可选）")
    img: str | None = Field(default=None, max_length=255, description="图片 URL（可选）")


class EquipmentUpdate(BaseModel):
    """编辑设备请求体：所有字段可选，None=不改

    和 LabUpdate 同款语义：
      · description / img：传了字段就"以传的值为准"，空串=清空（写回 null）
      · 其余字段：None=不改
    lab_id 可以改（设备从 A 实验室挪到 B 实验室）——新实验室存在性在服务层
    重新校验；status 的合法取值（0/1）也由服务层把关（schema 只限类型）。
    """

    lab_id: int | None = Field(default=None, description="新的所属实验室 ID")
    name: str | None = Field(default=None, max_length=100, description="新名称")
    spec: str | None = Field(default=None, max_length=100, description="新规格型号")
    quantity: int | None = Field(default=None, ge=0, le=10000, description="新数量（0=无库存）")
    description: str | None = Field(default=None, max_length=2000, description="新说明（空串=清空）")
    img: str | None = Field(default=None, max_length=255, description="新图片 URL（空串=清空）")
    status: int | None = Field(default=None, description="新状态：0=停用，1=正常")


class EquipmentOut(BaseModel):
    """设备信息响应体：接口返回给前端的设备数据

    from_attributes=True：允许直接从 ORM 对象（Equipment 实例）读属性
    （同 LabOut）。lab_* 字段带默认值的原因见文件头注释——它们是
    join 出来的实验室信息，由服务层 model_copy(update=...) 补进响应，
    学生卡片视图的"图片 + 实验室四件套"全靠它们。
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    lab_id: int
    lab_name: str = Field(default="", description="所属实验室名称（join Lab 查出，服务层填入）")
    lab_location: str = Field(default="", description="所属实验室位置（join Lab 查出，服务层填入）")
    lab_capacity: int = Field(default=0, description="所属实验室容量（join Lab 查出，服务层填入）")
    lab_open_time: str = Field(default="", description="所属实验室开放时间 HH:mm（join Lab 查出，服务层填入）")
    lab_close_time: str = Field(default="", description="所属实验室关闭时间 HH:mm（join Lab 查出，服务层填入）")
    name: str
    spec: str
    quantity: int
    description: str | None
    img: str | None
    status: int
    create_time: datetime


class EquipmentListData(BaseModel):
    """设备分页列表的响应数据：total + items 两段（同 LabListData）"""

    total: int = Field(description="符合条件的总记录数（不是本页条数）")
    items: list[EquipmentOut] = Field(description="当前页的设备列表")

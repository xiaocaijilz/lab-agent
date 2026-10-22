"""接口数据模型：定义预约接口"进出 JSON 的形状"

分工同 schemas/equipment.py：数据进接口前先过 schema 校验（不合格 422），
出接口前套 schema 过滤。

预约的对象是实验室或实验室里的设备（equipment_id 为 NULL/非 NULL 区分），
BookingOut 比 Booking 表多 lab_name / lab_location / equipment_name：
学生看预约记录时只认识"实验室叫什么、在哪、约的是哪台设备"，id 是给程序
用的。三个字段都是服务层 join Lab / Equipment 查出来填上的，所以要给默认值，
否则 model_validate(booking) 读不到这些属性会报错（同 EquipmentOut.lab_name）。
"""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

# 复用实验室的 HH:mm 正则（00:00~23:59 补零格式）——预约时段和实验室
# 开放时间是同一个格式，后端才能直接字符串比较（见 services/booking.py）
from app.schemas.lab import TIME_PATTERN


class BookingCreate(BaseModel):
    """预约请求体：实验室/日期/时间段必填，备注可选

    status 不在请求体里：新预约一律"待审核"（1），审核流转走管理端
    approve/reject 接口、取消走 cancel 接口。lab_id 的实验室存不存在、
    停不停用、时段冲不冲突、equipment_id 的设备存不存在/停不停用/
    有没有库存/所属实验室对不对都由服务层校验（要查库，schema 层
    做不了），schema 只把好格式关。
    """

    lab_id: int = Field(description="预约的实验室 ID（必须已存在，服务层校验）")
    equipment_id: int | None = Field(
        default=None,
        description="预约的设备 ID（NULL=预约整间实验室，非 NULL=预约该设备；存在/停用/库存由服务层校验）",
    )
    book_date: date = Field(description="预约日期 YYYY-MM-DD（必须不早于今天，服务层校验）")
    start_time: str = Field(pattern=TIME_PATTERN, description="开始时间 HH:mm（如 09:00）")
    end_time: str = Field(pattern=TIME_PATTERN, description="结束时间 HH:mm（必须晚于开始时间）")
    remark: str | None = Field(default=None, max_length=255, description="备注（可选）")


class BookingOut(BaseModel):
    """预约信息响应体：接口返回给前端的预约数据

    from_attributes=True：允许直接从 ORM 对象（Booking 实例）读属性。
    lab_name / lab_location / equipment_name 带 default 的原因见文件头
    注释——它们是 join 查出来的，由服务层 model_copy(update=...) 补进响应；
    equipment_id 是 Booking 自己的列，model_validate 直接能读到，不用 default。
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    lab_id: int
    lab_name: str = Field(default="", description="实验室名称（join Lab 查出，服务层填入）")
    lab_location: str = Field(default="", description="实验室位置（join Lab 查出，服务层填入）")
    equipment_id: int | None
    equipment_name: str = Field(default="", description="设备名称（join Equipment 查出，服务层填入；实验室预约时为空串）")
    book_date: date
    start_time: str
    end_time: str
    remark: str | None
    status: int
    create_time: datetime


class BookingListData(BaseModel):
    """预约分页列表的响应数据：total + items 两段（同 EquipmentListData）"""

    total: int = Field(description="符合条件的总记录数（不是本页条数）")
    items: list[BookingOut] = Field(description="当前页的预约列表")


class BookingAdminOut(BookingOut):
    """管理员查看的预约信息：BookingOut 全字段 + 预约人姓名

    user_name 不是 Booking 的列（join User 查出来的），带 default 的
    原因同 BookingOut 的 lab_name（见文件头注释）——服务层
    model_copy(update=...) 填入。
    """

    user_name: str = Field(default="", description="预约人姓名（join User 查出，服务层填入）")


class BookingAdminListData(BaseModel):
    """管理员预约分页列表的响应数据：total + items 两段（同 BookingListData）"""

    total: int = Field(description="符合条件的总记录数（不是本页条数）")
    items: list[BookingAdminOut] = Field(description="当前页的预约列表")

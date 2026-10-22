"""实验室的业务逻辑：列表查询 / 新增 / 编辑 / 删除

api/lab.py 只负责收请求，真正的活都在这里。分层约定和 user 模块一致：
api 薄、service 厚（分界是"有没有业务逻辑"，见 services/user.py 顶部注释）。
"""

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.common.response import error, success
from app.models import Booking, Equipment, Lab
from app.schemas import LabCreate, LabListData, LabOption, LabOut, LabUpdate


def list_labs(page: int, page_size: int, keyword: str | None, db: Session):
    """实验室分页列表：关键词模糊匹配 name / location / description 三列

    写法照搬 services/user.py 的 list_users()（同一套"先 count 再取当前页"的
    分页 + 模糊搜索骨架），差异只有匹配的列不同；那条代码里的
    NULL LIKE / 通配符转义 / 分页取舍的注释在这里同样成立，不重复抄。
    """
    conditions = []
    kw = (keyword or "").strip()
    if kw:
        like = f"%{kw}%"
        conditions.append(
            or_(
                Lab.name.like(like),
                Lab.location.like(like),
                Lab.description.like(like),
            )
        )

    total = db.query(func.count(Lab.id)).filter(*conditions).scalar()

    rows = (
        db.query(Lab)
        .filter(*conditions)
        .order_by(Lab.create_time.desc(), Lab.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return success(
        LabListData(total=total, items=[LabOut.model_validate(l) for l in rows])
    )


def list_lab_options(db: Session):
    """实验室下拉选项：全部实验室的 id + name，按名字排序

    给设备列表页的"按实验室筛选"下拉用（为什么不用分页的 list_labs，
    见 schemas/lab.py 的 LabOption 注释）。不分页：下拉框要一次看全
    所有可选项，实验室数量也不会大到需要远程搜索（设备页弹窗里有
    同样的取舍注释）。
    """
    rows = db.query(Lab.id, Lab.name).order_by(Lab.name).all()
    return success([LabOption(id=id_, name=name) for id_, name in rows])


def get_lab(lab_id: int, db: Session):
    """按 id 查单个实验室

    给学生"实验室设备页"（labequ.vue）的头部信息用：页面要显示实验室
    名称/位置/开放时间，而实验室可能一台设备都没有（设备列表为空就拿
    不到 equipment 响应里的 lab_* 字段），所以单独查一次。
    """
    lab = db.get(Lab, lab_id)
    if lab is None:
        return error("实验室不存在或已被删除", code=404)
    return success(LabOut.model_validate(lab))


def _check_time_order(open_time: str, close_time: str) -> bool:
    """开放/关闭时间的合法性：关闭必须晚于开放

    HH:mm 是定长补零格式，"08:00" < "18:00" 的字符串比较结果和时间先后
    完全一致，所以一行字符串比较就能完成校验。前提是格式正确——
    这由 schemas/lab.py 的 TIME_PATTERN 兜底，格式不对的到不了这里。
    """
    return close_time > open_time


def create_lab(data: LabCreate, db: Session):
    """管理员新增实验室：校验时间 → 落库

    查重不需要：lab 表没有唯一约束（同名实验室允许存在，靠 id 区分）。
    """
    if not _check_time_order(data.open_time, data.close_time):
        return error("关闭时间必须晚于开放时间", code=400)

    # data.model_dump() 的键和 Lab 的字段一一对应，直接展开成构造参数；
    # status 请求体里没有，走模型默认值 1=开放
    lab = Lab(**data.model_dump())
    db.add(lab)
    db.commit()
    db.refresh(lab)
    return success(LabOut.model_validate(lab))


def update_lab(lab_id: int, data: LabUpdate, db: Session):
    """管理员编辑实验室：查存在 → 校验状态/时间 → 部分字段更新

    description / img 的"空串=清空"语义和 UserAdminUpdate 的邮箱/手机号同款；
    时间校验要合并新旧值——只改了一个时间字段时，拿"改了的值"和
    "库里的旧值"拼成完整的一对再比，否则会拿新关闭时间去比旧开放时间。
    """
    lab = db.get(Lab, lab_id)
    if lab is None:
        return error("实验室不存在或已被删除", code=404)

    # 状态的合法值校验（schema 只限制了类型，取值在服务层把关）
    if data.status is not None and data.status not in (0, 1):
        return error("状态不合法", code=400)

    # 时间校验：合并新旧值后再比（理由见函数注释）
    new_open = data.open_time if data.open_time is not None else lab.open_time
    new_close = data.close_time if data.close_time is not None else lab.close_time
    if not _check_time_order(new_open, new_close):
        return error("关闭时间必须晚于开放时间", code=400)

    for field, value in data.model_dump().items():
        if value is None:
            continue
        if field in ("description", "img"):
            value = value or None  # 空串 = 清空（写回 null）
        setattr(lab, field, value)

    db.commit()
    db.refresh(lab)
    return success(LabOut.model_validate(lab))


def delete_lab(lab_id: int, db: Session):
    """管理员删除实验室

    已知取舍：img 指向的磁盘文件和 file 表记录本轮不清理。file 记录的
    上传者是管理员本人，和实验室之间没有外键关系，删实验室不会被挡住；
    旧文件留给以后的"文件管理"功能统一回收（和 user.avatar 换头像的取舍一致）。
    """
    lab = db.get(Lab, lab_id)
    if lab is None:
        return error("实验室不存在或已被删除", code=404)

    # 删除前先查有没有设备还挂在这个实验室下（equipment.lab_id 外键关联）：
    # 不查的话，MySQL 外键约束（RESTRICT，见 models/equipment.py 注释）会让
    # db.commit() 抛 IntegrityError，前端只会看到 500。这里明确返回 400，
    # 让管理员先去处理设备（编辑改 lab_id 或直接删除），也顺便讲清楚
    # "外键被引用时不能删父行"这条数据库规则
    equipment_count = (
        db.query(func.count(Equipment.id)).filter(Equipment.lab_id == lab_id).scalar()
    )
    if equipment_count:
        return error("该实验室下还有设备，请先删除设备", code=400)

    # 有预约记录的实验室不让删：booking.lab_id 外键（RESTRICT）同样会
    # 在 commit 时抛 IntegrityError（500），且预约是学生的使用记录，
    # 比设备更应该保留——和设备检查是同一套"被引用就不删"的取舍
    booking_count = (
        db.query(func.count(Booking.id)).filter(Booking.lab_id == lab_id).scalar()
    )
    if booking_count:
        return error("该实验室已有预约记录，暂不可删除", code=400)

    db.delete(lab)
    db.commit()
    return success()  # 删除没有"响应数据"可给：data=null 就是成功标志

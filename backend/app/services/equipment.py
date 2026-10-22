"""设备的业务逻辑：列表查询 / 新增 / 编辑 / 删除

api/equipment.py 只负责收请求，真正的活都在这里。分层约定和 user 模块一致：
api 薄、service 厚（分界是"有没有业务逻辑"，见 services/user.py 顶部注释）。

本模块有两种"查存在"，作用不同：
  · 查设备本身不存在 → 404：操作的对象没了（正常业务情况）
  · 查 lab_id 指向的实验室不存在 → 404：不查的话，落库时 MySQL 外键约束
    会让 commit 抛 IntegrityError，前端只会看到 500——所以入库/改库前先查
"""

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.common.response import error, success
from app.models import Booking, Equipment, Lab
from app.schemas import EquipmentCreate, EquipmentListData, EquipmentOut, EquipmentUpdate


def _to_out(equip: Equipment, lab: Lab | None) -> EquipmentOut:
    """把 ORM 对象转成响应模型，并补上所属实验室的信息

    lab_name / lab_location / lab_capacity / lab_open_time / lab_close_time
    都不是 Equipment 的列（是 join Lab 查出来的），model_validate 只能拿到
    设备自身的字段，所以 validate 完再用 model_copy 补进去。
    lab 传 None 时填空值——update_equipment 末尾的防御性兜底
    （lab_id 是外键且刚校验过存在，正常不可能为 None）。
    """
    return EquipmentOut.model_validate(equip).model_copy(
        update={
            "lab_name": lab.name if lab else "",
            "lab_location": lab.location if lab else "",
            "lab_capacity": lab.capacity if lab else 0,
            "lab_open_time": lab.open_time if lab else "",
            "lab_close_time": lab.close_time if lab else "",
        }
    )


def list_equipment(page: int, page_size: int, keyword: str | None, lab_id: int | None, db: Session):
    """设备分页列表：关键词模糊匹配 name / spec / description / 实验室名 四列，
    外加 lab_id 精确筛选（"按实验室筛选"下拉）

    写法照搬 services/lab.py 的 list_labs()（同一套"先 count 再取当前页"的
    分页 + 模糊搜索骨架），和它有两点差异：
      · 多匹配一列 Lab.name——学生在页面上只认识实验室的名字（lab_id 对
        人不友好），按实验室名搜是最顺手的用法；因此 count 和取数两个
        查询都要 join Lab（不 join 的话 WHERE 里用不了 Lab.name 这一列）
      · 取数时查 (Equipment, Lab) 两列，把所属实验室整行查出来——一次
        查询同时拿到列表行和实验室信息（学生卡片视图要显示实验室的
        名称/位置/容量/开放时间，见 EquipmentOut 的 lab_* 字段），
        不用每条再查一次实验室

    lab_id 和 keyword 是 AND 关系：下拉选 A 实验室 + 关键词搜 "示波器" =
    A 实验室里的示波器。lab_id 走 Equipment.lab_id == 精确匹配（等值
    走索引，比 LIKE 快），keyword 才用 LIKE。

    lab_id 外键 NOT NULL，所以 INNER JOIN 安全（每台设备都有实验室）；
    description 为 NULL 时 LIKE 匹配不到，和 lab/user 列表同一取舍，不特殊处理。
    """
    conditions = []
    if lab_id is not None:
        conditions.append(Equipment.lab_id == lab_id)

    kw = (keyword or "").strip()
    if kw:
        like = f"%{kw}%"
        conditions.append(
            or_(
                Equipment.name.like(like),
                Equipment.spec.like(like),
                Equipment.description.like(like),
                Lab.name.like(like),
            )
        )

    total = (
        db.query(func.count(Equipment.id))
        .join(Lab, Equipment.lab_id == Lab.id)
        .filter(*conditions)
        .scalar()
    )

    rows = (
        db.query(Equipment, Lab)
        .join(Lab, Equipment.lab_id == Lab.id)
        .filter(*conditions)
        .order_by(Equipment.create_time.desc(), Equipment.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return success(
        EquipmentListData(
            total=total,
            items=[_to_out(equip, lab) for equip, lab in rows],
        )
    )


def create_equipment(data: EquipmentCreate, db: Session):
    """管理员新增设备：查实验室存在 → 落库

    查重不需要：equipment 表没有唯一约束（同名设备允许存在，靠 id 区分）。
    lab_id 的存在性检查见文件头注释——外键约束会在 commit 时把
    "实验室不存在"变成 IntegrityError（500），提前查掉转成友好的 404。
    """
    lab = db.get(Lab, data.lab_id)
    if lab is None:
        return error("实验室不存在", code=404)

    # data.model_dump() 的键和 Equipment 的字段一一对应，直接展开成构造参数；
    # status 请求体里没有，走模型默认值 1=正常
    equip = Equipment(**data.model_dump())
    db.add(equip)
    db.commit()
    db.refresh(equip)
    return success(_to_out(equip, lab))


def update_equipment(equip_id: int, data: EquipmentUpdate, db: Session):
    """管理员编辑设备：查存在 → 校验状态/实验室 → 部分字段更新

    description / img 的"空串=清空"语义和 LabUpdate 同款；lab_id 允许改
    （设备从 A 实验室挪到 B 实验室），新实验室同样要查存在（404）。
    """
    equip = db.get(Equipment, equip_id)
    if equip is None:
        return error("设备不存在或已被删除", code=404)

    # 状态的合法值校验（schema 只限制了类型，取值在服务层把关）
    if data.status is not None and data.status not in (0, 1):
        return error("状态不合法", code=400)

    # 改了所属实验室：新实验室必须存在（理由同 create_equipment）。
    # 已有预约记录时不允许换：预约行存的是预约当时的 lab_id，设备挪走后
    # 历史预约记录里显示的实验室会和设备实际所属对不上
    if data.lab_id is not None:
        if db.get(Lab, data.lab_id) is None:
            return error("实验室不存在", code=404)
        if data.lab_id != equip.lab_id:
            booking_count = (
                db.query(func.count(Booking.id))
                .filter(Booking.equipment_id == equip_id)
                .scalar()
            )
            if booking_count:
                return error("该设备已有预约记录，暂不可更换所属实验室", code=400)

    for field, value in data.model_dump().items():
        if value is None:
            continue
        if field in ("description", "img"):
            value = value or None  # 空串 = 清空（写回 null）
        setattr(equip, field, value)

    db.commit()
    db.refresh(equip)

    # 回填实验室信息：上面刚校验过 lab 存在，get 不会落空
    lab = db.get(Lab, equip.lab_id)
    return success(_to_out(equip, lab))


def delete_equipment(equip_id: int, db: Session):
    """管理员删除设备

    预约可以挂在设备上（booking.equipment_id 外键，默认 RESTRICT）：删有
    预约记录的设备会被 MySQL 在 commit 时挡下（IntegrityError，前端只见
    500），所以这里先查一遍给出友好的 400——和 delete_lab 的检查同一套
    取舍。查的是"有没有预约记录"而不是"有没有生效预约"：已取消的预约
    行也占着外键引用，一样会挡住删除。

    已知取舍：img 指向的磁盘文件和 file 表记录本轮不清理。file 记录的
    上传者是管理员本人，和设备之间没有外键关系，删设备不会被挡住；
    旧文件留给以后的"文件管理"功能统一回收（和 delete_lab 的取舍一致）。
    """
    equip = db.get(Equipment, equip_id)
    if equip is None:
        return error("设备不存在或已被删除", code=404)

    booking_count = (
        db.query(func.count(Booking.id))
        .filter(Booking.equipment_id == equip_id)
        .scalar()
    )
    if booking_count:
        return error("该设备已有预约记录，暂不可删除", code=400)

    db.delete(equip)
    db.commit()
    return success()  # 删除没有"响应数据"可给：data=null 就是成功标志

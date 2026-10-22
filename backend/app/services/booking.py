"""预约的业务逻辑：预约实验室/设备 / 我的预约列表 / 取消预约 / 管理员审核

分层约定同其它模块：api 薄、service 厚（分界是"有没有业务逻辑"）。
校验全部在本层做，按"先查存在、再查合法性"的顺序排列，学生操作时
每一条错误都有对应的友好提示，而不是 422/500。

预约的对象是实验室或实验室里的设备（equipment_id 为 NULL/非 NULL 区分）：
一间实验室同一日期同一时段只能有一个生效的实验室预约；一台设备同一日期
同一时段只能有一个生效的设备预约；两个维度互不冲突（同一时段既可以约
整间实验室，也可以约这间实验室里的某台设备）。时间都存成 HH:mm 字符串
（String(5)，见 models/booking.py 注释），所以"结束晚于开始"、"在实验室
开放时间内"、"时段冲突"全部是字符串比较，不需要 datetime 换算。

审核流（status 五态：0=已取消，1=待审核，2=已通过，3=已拒绝，4=已过期）：
预约提交后是"待审核"，管理员 approve/reject 流转成"已通过/已拒绝"；
"已过期"不存审核记录，由 _expire_stale 在查询/审核入口惰性物化——
项目没有定时任务，只能"不查不更新，查了自动补"。
时段占用只认 1/2（待审核先占着，防止同一时段被约两次；取消/拒绝/
过期立即释放）。已知取舍：学生取消与管理员审核并发时"最后写赢"，
单机教学项目接受，不加行锁。
"""

from datetime import date, datetime

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.common.response import error, success
from app.models import Booking, Equipment, Lab, User
from app.schemas import BookingAdminListData, BookingAdminOut, BookingCreate, BookingListData, BookingOut


def _to_out(booking: Booking, lab_name: str, lab_location: str, equipment_name: str = "") -> BookingOut:
    """把 ORM 对象转成响应模型，并补上实验室名称/位置和设备名称

    这三个字段都不是 Booking 的列（是 join Lab / Equipment 查出来的），
    model_validate 只能拿到预约自身的字段，所以 validate 完再用
    model_copy 补进去（同 equipment._to_out 的写法）。
    equipment_name 用 "or ''" 兜底：实验室预约行是 LEFT JOIN 不上设备的，
    查出来是 None，要转成空串。
    """
    return BookingOut.model_validate(booking).model_copy(
        update={
            "lab_name": lab_name,
            "lab_location": lab_location,
            "equipment_name": equipment_name or "",
        }
    )


def _expire_stale(db: Session) -> None:
    """惰性过期：把"预约时段已结束但仍是待审核"的预约批量置 4（已过期）

    过期时点 = book_date + end_time 已过（用户拍板），两种情形：
      · book_date < 今天——整个日期都是过去
      · book_date == 今天 且 end_time <= 当前 HH:mm——当天时段已结束
    HH:mm 定长补零（String(5)），字符串比较即时间比较，前提同
    create_booking 的冲突判断。

    项目没有定时任务，所以只在"读/审"入口调用（我的预约列表、管理
    列表、通过、拒绝、新建预约）：不查不更新，查了自动补过期。
    批量 UPDATE 一次提交，不走逐行 ORM 更新；synchronize_session=False
    是因为本请求后续会重新查询，不需要让 Session 同步这批对象。
    """
    today = date.today()
    now = datetime.now().strftime("%H:%M")
    db.query(Booking).filter(
        Booking.status == 1,
        or_(
            Booking.book_date < today,
            and_(Booking.book_date == today, Booking.end_time <= now),
        ),
    ).update({Booking.status: 4}, synchronize_session=False)
    db.commit()


def create_booking(data: BookingCreate, user: User, db: Session):
    """学生预约实验室/设备：对象存在且开放 → 时间合法 → 时段无冲突 → 落库

    校验清单（按顺序）：
      0. 设备预约时：设备存在（404）、未停用（400）、有库存（400）、
         lab_id 与设备所属实验室一致（400）——实验室维度信息全部以
         设备所属实验室为准，前端传错 lab_id 必须在这里拦下
      1. 实验室存在（404）——预约对象没了
      2. 实验室开放（400）——停用实验室不可预约
      3. 日期不早于今天（400）
      4. 结束时间晚于开始时间（400）
      5. 时段在实验室开放时间内（400）——预约不能约到实验室关门的
         时段；HH:mm 定长补零，字符串比较即时间比较
      6. 同维度时段冲突（400）——实验室预约（equipment_id IS NULL）
         只和同实验室的实验室预约比，设备预约只和同设备的预约比；
         重叠判断用"老开始 < 新结束 且 老结束 > 新开始"（半开区间，
         刚好首尾相接不算冲突，如 09:00-10:00 和 10:00-11:00 可共存）；
         只和"待审核/已通过"（status 1/2）比——待审核先占着时段防止
         被约两次，已取消/已拒绝/已过期的不占
    """
    # 先惰性过期：把"时段已结束但没人审核"的单子清出冲突判断。
    # 不调的话有个缝隙——预约"今天已过去的时段"（日期校验只拦昨天及
    # 以前）会撞上这些本该过期却还没被任何列表查询清理掉的占位单
    _expire_stale(db)
    # 0. 设备预约：先查设备本身（存在/停用/库存），并核对 lab_id。
    #    核对理由：设备预约的"实验室维度"信息（开放时间、时段冲突里的
    #    lab_id）全部以设备所属实验室为准；前端若传错 lab_id，必须在这里
    #    拦下，不能拿 A 实验室的时段去约 B 实验室的设备
    equipment = None
    if data.equipment_id is not None:
        equipment = db.get(Equipment, data.equipment_id)
        if equipment is None:
            return error("设备不存在或已被删除", code=404)
        if equipment.status != 1:
            return error("设备已停用，暂不可预约", code=400)
        if equipment.quantity <= 0:
            return error("该设备暂无库存，暂不可预约", code=400)
        if equipment.lab_id != data.lab_id:
            return error("设备与实验室不匹配，请刷新后重试", code=400)

    # 1. 实验室存在 + 开放
    lab = db.get(Lab, data.lab_id)
    if lab is None:
        return error("实验室不存在或已被删除", code=404)
    if lab.status != 1:
        return error("实验室已停用，暂不可预约", code=400)

    # 2. 时间合法性
    if data.book_date < date.today():
        return error("预约日期不能早于今天", code=400)
    if data.end_time <= data.start_time:
        return error("结束时间必须晚于开始时间", code=400)

    # 3. 在实验室开放时间内
    if data.start_time < lab.open_time or data.end_time > lab.close_time:
        return error(f"预约时段不在实验室开放时间内（{lab.open_time} - {lab.close_time}）", code=400)

    # 4. 同维度时段冲突：实验室预约（equipment_id IS NULL）只和同实验室的
    #    实验室预约比（约的是整间实验室的时段）；设备预约只和同设备的
    #    预约比（约的是这台设备的时段）。两个维度互不占用——同一时段
    #    既可以约整间实验室，也可以约这间实验室里的某台设备。
    #    只和 status 1/2（待审核/已通过）比：待审核先占着时段，防止
    #    同一时段被约两次；已取消/已拒绝/已过期的不占
    if data.equipment_id is None:
        conflict = (
            db.query(Booking.id)
            .filter(
                Booking.lab_id == data.lab_id,
                Booking.equipment_id.is_(None),  # 只和"实验室预约"比
                Booking.book_date == data.book_date,
                Booking.status.in_([1, 2]),
                Booking.start_time < data.end_time,
                Booking.end_time > data.start_time,
            )
            .first()
        )
    else:
        conflict = (
            db.query(Booking.id)
            .filter(
                Booking.equipment_id == data.equipment_id,  # 只和"同设备预约"比（设备只属一间实验室）
                Booking.book_date == data.book_date,
                Booking.status.in_([1, 2]),
                Booking.start_time < data.end_time,
                Booking.end_time > data.start_time,
            )
            .first()
        )
    if conflict is not None:
        return error("该时段已被预约，请换一个时间段", code=400)

    booking = Booking(
        user_id=user.id,
        lab_id=data.lab_id,
        equipment_id=data.equipment_id,
        book_date=data.book_date,
        start_time=data.start_time,
        end_time=data.end_time,
        remark=data.remark,
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return success(_to_out(booking, lab.name, lab.location, equipment.name if equipment else ""))


def list_my_bookings(page: int, page_size: int, user: User, db: Session):
    """我的预约分页列表：只查当前登录用户自己的预约

    写法照搬 services/equipment.py 的 list_equipment()（同一套
    "先 count 再取当前页"骨架），join Lab 把实验室名称和位置、
    outerjoin Equipment 把设备名称一次查出来，学生不用自己拼。
    按创建时间倒序——最新预约排最前，学生进页面第一眼看到刚约的。
    开头先惰性过期：学生直接看到"已过期"，而不是过期的旧数字。
    """
    _expire_stale(db)

    total = (
        db.query(func.count(Booking.id))
        .filter(Booking.user_id == user.id)
        .scalar()
    )

    rows = (
        db.query(Booking, Lab.name, Lab.location, Equipment.name)
        .join(Lab, Booking.lab_id == Lab.id)
        # LEFT JOIN：实验室预约行的 equipment_id 是 NULL，JOIN 不上设备，
        # Equipment.name 查出 None（_to_out 里 "or ''" 兜成空串）。
        # 注意 join 条件只按 equipment_id 匹配——不能把 IS NOT NULL 写进
        # 条件里，否则会把实验室预约行整个过滤掉
        .outerjoin(Equipment, Booking.equipment_id == Equipment.id)
        .filter(Booking.user_id == user.id)
        .order_by(Booking.create_time.desc(), Booking.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return success(
        BookingListData(
            total=total,
            items=[
                _to_out(b, lab_name, lab_location, equipment_name)
                for b, lab_name, lab_location, equipment_name in rows
            ],
        )
    )


def cancel_booking(booking_id: int, user: User, db: Session):
    """取消预约：只有预约人自己能取消，把状态置 0（已取消）

    状态置 0 而不是删行：取消记录留在库里，方便以后查历史、做统计；
    且已取消的预约（status=0）不参与时段冲突判断（见 create_booking），
    所以取消后该时段立刻可以被别人再约。

    审核流下可取消的只有 1（待审核）/ 2（已通过）：已取消/已拒绝/
    已过期都是终态，不可再动。
    """
    booking = db.get(Booking, booking_id)
    if booking is None:
        return error("预约记录不存在", code=404)

    # 只能取消自己的预约：管理员取消别人预约的功能本轮未做，
    # 需要时再开 require_admin 的管理接口
    if booking.user_id != user.id:
        return error("只能取消自己的预约", code=403)

    if booking.status == 0:
        return error("该预约已取消，无需重复操作", code=400)
    if booking.status == 3:
        return error("该预约已被拒绝，无法取消", code=400)
    if booking.status == 4:
        return error("该预约已过期，无法取消", code=400)

    booking.status = 0
    db.commit()
    return success()  # 取消没有"响应数据"可给：data=null 就是成功标志


def list_admin_bookings(page: int, page_size: int, status: int | None, db: Session):
    """管理员的预约分页列表：全部学生的预约 + 预约人姓名，可按审核状态筛选

    先 _expire_stale（列表直接看到最新状态），再按 list_equipment 的
    "conditions 列表 + count + 取当前页"骨架。比 list_my_bookings 多
    join User 拿预约人姓名（user_id 是 NOT NULL 外键，INNER JOIN 安全，
    每行都有预约人）。status 为 None = 不筛选（查全部 0~4）。
    管理员的预约也在这张表里（预约接口登录即可用）——不过滤，一并审核。
    """
    _expire_stale(db)

    conditions = []
    if status is not None:
        conditions.append(Booking.status == status)

    total = db.query(func.count(Booking.id)).filter(*conditions).scalar()

    rows = (
        db.query(Booking, Lab.name, Lab.location, Equipment.name, User.name)
        .join(Lab, Booking.lab_id == Lab.id)
        # LEFT JOIN：实验室预约行的 equipment_id 是 NULL，JOIN 不上设备
        # （Equipment.name 查出 None，"or ''" 兜空串，同 list_my_bookings）
        .outerjoin(Equipment, Booking.equipment_id == Equipment.id)
        .join(User, Booking.user_id == User.id)
        .filter(*conditions)
        .order_by(Booking.create_time.desc(), Booking.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return success(
        BookingAdminListData(
            total=total,
            items=[
                BookingAdminOut.model_validate(b).model_copy(
                    update={
                        "lab_name": lab_name,
                        "lab_location": lab_location,
                        "equipment_name": equipment_name or "",
                        "user_name": user_name,
                    }
                )
                for b, lab_name, lab_location, equipment_name, user_name in rows
            ],
        )
    )


def approve_booking(booking_id: int, db: Session):
    """管理员审核通过：待审核（1）→ 已通过（2）

    先惰性过期再判断——待审核单可能在管理员打开页面之后被时间
    "过期"掉，操作前必须按最新状态判断。只有 status=1 可操作，
    其余状态给专属文案（4 统一叫"无法审核"）。
    """
    _expire_stale(db)

    booking = db.get(Booking, booking_id)
    if booking is None:
        return error("预约记录不存在", code=404)

    if booking.status == 4:
        return error("该预约已过期，无法审核", code=400)
    status_msg = {0: "该预约已取消", 2: "该预约已通过", 3: "该预约已拒绝"}
    if booking.status != 1:
        return error(f"{status_msg[booking.status]}，无法通过", code=400)

    booking.status = 2
    db.commit()
    return success()


def reject_booking(booking_id: int, db: Session):
    """管理员审核拒绝：待审核（1）→ 已拒绝（3）。结构和 approve 对称"""
    _expire_stale(db)

    booking = db.get(Booking, booking_id)
    if booking is None:
        return error("预约记录不存在", code=404)

    if booking.status == 4:
        return error("该预约已过期，无法审核", code=400)
    if booking.status == 3:
        return error("该预约已拒绝，无需重复操作", code=400)
    status_msg = {0: "该预约已取消", 2: "该预约已通过"}
    if booking.status != 1:
        return error(f"{status_msg[booking.status]}，无法拒绝", code=400)

    booking.status = 3
    db.commit()
    return success()

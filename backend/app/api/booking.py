"""预约接口：POST /api/booking（预约实验室/设备）、GET /api/booking/my（我的预约）、
POST /api/booking/{booking_id}/cancel（取消预约）、GET /api/booking/admin/list
（管理员的全部预约列表）、POST /api/booking/{booking_id}/approve（审核通过）、
POST /api/booking/{booking_id}/reject（审核拒绝）

权限设计：学生三个接口都是 get_current_user——预约是学生端的核心功能，
登录即可用；取消接口"只能取消自己的"在服务层校验（别人的预约 403）。
管理员三个接口（admin/list、approve、reject）用 require_admin——
审核流：新预约一律"待审核"，管理员通过/拒绝后流转；时段结束仍未审核
的单子由服务层惰性过期（见 services/booking.py 的 _expire_stale）。

前端配套：学生"实验室列表"页（lablist.vue）每张实验室卡片有"预约"按钮，
"实验室设备"页（labequ.vue）每台设备行有"预约"按钮（预约这台设备），
两处共用公共弹窗组件 ReserveDialog.vue；
"我的预约"菜单页（mybooking.vue）查看/取消自己的预约（含审核状态）；
"审核预约"管理页（bookingadmin.vue）列表/通过/拒绝。
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.common.response import ErrorResponse, Response
from app.database import get_db
from app.dependencies.auth import get_current_user, require_admin
from app.models import User
from app.schemas import BookingAdminListData, BookingCreate, BookingListData, BookingOut
from app.services import booking as booking_service

router = APIRouter(prefix="/api/booking", tags=["booking"])


@router.post(
    "",
    response_model=Response[BookingOut],
    responses={
        400: {"model": ErrorResponse, "description": "实验室停用 / 设备停用 / 设备无库存 / 设备与实验室不匹配 / 日期早于今天 / 时间不合法 / 超出实验室开放时间 / 时段冲突"},
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        404: {"model": ErrorResponse, "description": "实验室不存在或已被删除 / 设备不存在或已被删除"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求（时间格式 / 备注超长）"},
    },
)
def create_booking(
    data: BookingCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """预约实验室/设备（POST /api/booking）

    权限：登录即可（get_current_user）。user 参数是"挂权限依赖"的载体——
    预约人取的是它（user.id），在服务层里用。
    具体校验（实验室/设备存在、开放、时间合法、时段冲突）见
    services/booking.py。
    """
    return booking_service.create_booking(data, user, db)


@router.get(
    "/my",
    response_model=Response[BookingListData],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求（页码/每页条数）"},
    },
)
def my_bookings(
    page: int = Query(1, ge=1, description="页码（从 1 开始）"),
    page_size: int = Query(10, ge=1, le=100, description="每页条数（1~100）"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """我的预约列表（GET /api/booking/my）：只查当前登录用户自己的预约

    join Lab 把实验室名称和位置、outerjoin Equipment 把设备名称一起查
    出来（响应里的 lab_name / lab_location / equipment_name），
    学生不用自己拼。status 是五态审核状态（0~4，见 models/booking.py），
    列表前服务层会先惰性过期。
    """
    return booking_service.list_my_bookings(page, page_size, user, db)


@router.get(
    "/admin/list",
    response_model=Response[BookingAdminListData],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员访问"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求（页码/每页条数/状态值不在 0~4）"},
    },
)
def admin_list_bookings(
    page: int = Query(1, ge=1, description="页码（从 1 开始）"),
    page_size: int = Query(10, ge=1, le=100, description="每页条数（1~100）"),
    status: int | None = Query(
        None,
        ge=0,
        le=4,
        description="按审核状态筛选：0=已取消，1=待审核，2=已通过，3=已拒绝，4=已过期；不传=全部",
    ),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """管理员的预约列表（GET /api/booking/admin/list）：全部预约 + 预约人姓名

    require_admin 依赖会在进函数之前把非管理员挡在门外（403）；
    user 参数本轮在函数体里用不上，纯粹是"挂权限依赖"的载体
    （同 api/user.py 的 list_users）。惰性过期与筛选在服务层的
    list_admin_bookings() 里。
    """
    return booking_service.list_admin_bookings(page, page_size, status, db)


@router.post(
    "/{booking_id}/approve",
    response_model=Response[None],
    responses={
        400: {"model": ErrorResponse, "description": "预约不是待审核状态（已取消/已通过/已拒绝/已过期）"},
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员访问"},
        404: {"model": ErrorResponse, "description": "预约记录不存在"},
    },
)
def approve_booking(
    booking_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """审核通过（POST /api/booking/{booking_id}/approve）：待审核 → 已通过

    只有 status=1（待审核）可操作；时段已结束的单子会先被惰性过期，
    返回"该预约已过期，无法审核"。user 参数同样是挂权限依赖的载体。
    """
    return booking_service.approve_booking(booking_id, db)


@router.post(
    "/{booking_id}/reject",
    response_model=Response[None],
    responses={
        400: {"model": ErrorResponse, "description": "预约不是待审核状态（已取消/已通过/已拒绝/已过期）"},
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员访问"},
        404: {"model": ErrorResponse, "description": "预约记录不存在"},
    },
)
def reject_booking(
    booking_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """审核拒绝（POST /api/booking/{booking_id}/reject）：待审核 → 已拒绝"""
    return booking_service.reject_booking(booking_id, db)


@router.post(
    "/{booking_id}/cancel",
    response_model=Response[None],
    responses={
        400: {"model": ErrorResponse, "description": "该预约已取消"},
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "预约不是当前用户的（不能取消别人的）"},
        404: {"model": ErrorResponse, "description": "预约记录不存在"},
    },
)
def cancel_booking(
    booking_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """取消预约（POST /api/booking/{booking_id}/cancel）：状态置 0（已取消）

    只允许取消自己的预约（服务层校验 user_id），取消后该时段可被再约。
    """
    return booking_service.cancel_booking(booking_id, user, db)

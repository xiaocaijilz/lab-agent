"""用户接口：当前用户信息 / 修改资料 / 修改密码 / 管理员用户管理（列表、增删改）

这个文件是"验证 token"真正发生的地方：接口参数里挂上
Depends(get_current_user) 之后，请求进来时 FastAPI 会先跑
app/dependencies/auth.py 里的验证逻辑，通过了才进接口函数。

前端用法约定：
    登录拿到 token 后，以后每次请求都在请求头里带
    Authorization: Bearer <token>；
    GET /api/user/me 是前端登录后的第一个请求——确认 token 还有效 + 拉取用户资料。

管理员的增删改接口（POST / PUT /api/user/{user_id} / DELETE）都挂在
Depends(require_admin) 上：非管理员请求在进接口函数之前就被 403 挡下。
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.common.response import ErrorResponse, Response, success
from app.database import get_db
from app.dependencies.auth import get_current_user, require_admin
from app.models import User
from app.schemas import (
    UserAdminUpdate,
    UserCreate,
    UserListData,
    UserOut,
    UserPasswordUpdate,
    UserUpdate,
)
from app.services import user as user_service

# prefix="/api/user"：本文件所有接口地址都以 /api/user 开头
router = APIRouter(prefix="/api/user", tags=["user"])


@router.get(
    "/me",
    response_model=Response[UserOut],
    responses={401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"}},
)
def get_me(user: User = Depends(get_current_user)):
    """当前登录用户信息（也顺便验证 token 是否有效）

    token 没带 / 过期 / 伪造时，get_current_user 会自动返回 401，
    这个函数根本不会被执行；能执行到这里，就说明登录态有效。
    """
    return success(UserOut.model_validate(user))


@router.put(
    "/me",
    response_model=Response[UserOut],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        400: {"model": ErrorResponse, "description": "邮箱或手机号已被其他账号使用"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求"},
    },
)
def update_me(
    data: UserUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """修改当前登录用户的资料：前端传哪个字段就改哪个

    具体流程见 services/user.py 的 update_user()：查重 → 部分字段更新 → 落库。
    """
    return user_service.update_user(data, user, db)


@router.put(
    "/me/password",
    response_model=Response[UserOut],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        400: {"model": ErrorResponse, "description": "旧密码错误，或新密码与旧密码相同"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求（如新密码少于 6 位）"},
    },
)
def change_password(
    data: UserPasswordUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """修改当前登录用户的密码：验证旧密码 → 新密码哈希后入库

    具体流程见 services/user.py 的 change_password()：验旧 → 查新 → 哈希落库。
    已知取舍：改密后旧的 token 依然有效（详见 services/user.py）。
    """
    return user_service.change_password(data, user, db)


@router.get(
    "/list",
    response_model=Response[UserListData],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员无权访问"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求（页码/每页条数/关键词超长）"},
    },
)
def list_users(
    page: int = Query(1, ge=1, description="页码（从 1 开始）"),
    page_size: int = Query(10, ge=1, le=100, description="每页条数（1~100）"),
    keyword: str | None = Query(None, max_length=50, description="模糊搜索关键词（匹配账号/姓名/邮箱/手机号）"),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """管理员分页查询用户列表 + 模糊搜索（GET /api/user/list）

    权限：require_admin 依赖会在进函数之前把非管理员挡在门外（403）。
    user 参数本轮在函数体里用不上，纯粹是"挂权限依赖"的载体——
    FastAPI 的依赖必须挂在参数上才会被执行。

    分页和模糊搜索的具体逻辑见 services/user.py 的 list_users()。
    """
    return user_service.list_users(page, page_size, keyword, db)


@router.post(
    "",
    response_model=Response[UserOut],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员无权访问"},
        400: {"model": ErrorResponse, "description": "账号 / 邮箱 / 手机号已被使用，或角色不合法"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求"},
    },
)
def create_user(
    data: UserCreate,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """管理员新增用户（POST /api/user）

    权限：require_admin 依赖在进函数之前把非管理员挡在门外（403）。
    user 参数在函数体里用不上，和 list_users 一样是"挂权限依赖"的载体。

    头像：请求体里没有 avatar 字段——管理员新建的用户统一用默认头像
    （avatar 为 null，前端 el-avatar 回退显示默认图标）。

    具体流程见 services/user.py 的 create_user()：查重 → 哈希 → 落库。
    """
    return user_service.create_user(data, db)


@router.put(
    "/{user_id}",
    response_model=Response[UserOut],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员无权访问"},
        400: {"model": ErrorResponse, "description": "邮箱 / 手机号已被其他账号使用，或角色 / 状态不合法"},
        404: {"model": ErrorResponse, "description": "用户不存在或已被删除"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求"},
    },
)
def admin_update_user(
    user_id: int,
    data: UserAdminUpdate,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """管理员编辑用户（PUT /api/user/{user_id}）：资料 / 角色 / 状态 / 重置密码

    和 /me（个人改自己资料）是两个接口：这个不收旧密码——
    管理员重置密码不需要知道原密码。账号不开放修改（登录凭证）。

    具体流程见 services/user.py 的 admin_update_user()。
    """
    return user_service.admin_update_user(user_id, data, db)


@router.delete(
    "/{user_id}",
    response_model=Response[None],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员无权访问"},
        400: {"model": ErrorResponse, "description": "不能删除当前登录的账号"},
        404: {"model": ErrorResponse, "description": "用户不存在或已被删除"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求"},
    },
)
def admin_delete_user(
    user_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """管理员删除用户（DELETE /api/user/{user_id}）

    权限：require_admin 挡非管理员；"不能删除当前登录账号"的校验在
    services/user.py 的 delete_user() 里（前端置灰按钮只是体验优化，
    真正的约束必须在后端）。

    注意路由顺序：PUT/DELETE /{user_id} 声明在 /me、/list 之后，
    且 user_id 是 int 路径参数，不会抢走字面量路径的请求。
    """
    return user_service.delete_user(user_id, user, db)

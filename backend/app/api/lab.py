"""实验室接口：GET /api/lab/list、POST /api/lab、PUT/DELETE /api/lab/{lab_id}，
以及学生用的只读接口 GET /api/lab/student、GET /api/lab/student/{lab_id}

权限设计：管理接口（list / POST / PUT / DELETE）是"管理员专属"，全部挂
require_admin——非管理员统一 403；学生端需要看实验室（预约入口），
单独开了挂 get_current_user 的只读接口（/student、/student/{lab_id}），
不该让管理接口对学生放开。
前端配套：实验室管理菜单只对管理员显示（Layout.vue），/manager/lab
路由带 requiresAdmin 守卫，这里接口层再兜底——三层拦截；学生的
"实验室列表"卡片页（lablist.vue）和实验室设备页头部（labequ.vue）
走学生只读接口。
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.common.response import ErrorResponse, Response
from app.database import get_db
from app.dependencies.auth import get_current_user, require_admin
from app.models import User
from app.schemas import LabCreate, LabListData, LabOption, LabOut, LabUpdate
from app.services import lab as lab_service

# prefix="/api/lab"：本文件所有接口地址都以 /api/lab 开头
router = APIRouter(prefix="/api/lab", tags=["lab"])


@router.get(
    "/list",
    response_model=Response[LabListData],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员无权访问"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求（页码/每页条数/关键词超长）"},
    },
)
def list_labs(
    page: int = Query(1, ge=1, description="页码（从 1 开始）"),
    page_size: int = Query(10, ge=1, le=100, description="每页条数（1~100）"),
    keyword: str | None = Query(None, max_length=50, description="模糊搜索关键词（匹配名称/位置/简介）"),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """实验室分页列表 + 模糊搜索（GET /api/lab/list）

    权限：管理员专属（require_admin，非管理员 403）。user 参数在函数体里
    用不上，和 user 模块一样是"挂权限依赖"的载体。

    分页和模糊搜索的具体逻辑见 services/lab.py 的 list_labs()。
    """
    return lab_service.list_labs(page, page_size, keyword, db)


@router.get(
    "/options",
    response_model=Response[list[LabOption]],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
    },
)
def lab_options(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """实验室下拉选项（GET /api/lab/options）

    权限：登录即可（get_current_user），和 /student 一样是学生也能调的
    只读接口——设备列表页的"按实验室筛选"下拉需要它，而管理接口
    不该对学生放开（见 schemas/lab.py 的 LabOption 注释）。
    """
    return lab_service.list_lab_options(db)


@router.get(
    "/student",
    response_model=Response[LabListData],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求（页码/每页条数/关键词超长）"},
    },
)
def list_student_labs(
    page: int = Query(1, ge=1, description="页码（从 1 开始）"),
    page_size: int = Query(10, ge=1, le=100, description="每页条数（1~100）"),
    keyword: str | None = Query(None, max_length=50, description="模糊搜索关键词（匹配名称/位置/简介）"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """学生实验室分页列表 + 模糊搜索（GET /api/lab/student）

    权限：登录即可（get_current_user）——学生"实验室列表"页的卡片
    数据源，预约的入口。和管理员的 /api/lab/list 走同一个 service
    （数据、分页、搜索逻辑完全一致），区别只在接口层的权限；
    停用的实验室也返回（卡片上贴"停用"角标、预约按钮禁用）。
    """
    return lab_service.list_labs(page, page_size, keyword, db)


@router.get(
    "/student/{lab_id}",
    response_model=Response[LabOut],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        404: {"model": ErrorResponse, "description": "实验室不存在或已被删除"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求"},
    },
)
def get_student_lab(
    lab_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """学生查单个实验室（GET /api/lab/student/{lab_id}）

    权限：登录即可（get_current_user）。实验室设备页（labequ.vue）的
    头部信息用——实验室可能没有设备，设备列表接口拿不到实验室信息，
    所以单独开一个按 id 查的只读接口。
    """
    return lab_service.get_lab(lab_id, db)


@router.post(
    "",
    response_model=Response[LabOut],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员无权访问"},
        400: {"model": ErrorResponse, "description": "关闭时间必须晚于开放时间"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求（如时间格式不是 HH:mm）"},
    },
)
def create_lab(
    data: LabCreate,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """管理员新增实验室（POST /api/lab）

    权限：require_admin 在进函数之前把非管理员挡在门外（403）；
    user 参数是"挂权限依赖"的载体。
    具体流程见 services/lab.py 的 create_lab()：校验时间 → 落库。
    """
    return lab_service.create_lab(data, db)


@router.put(
    "/{lab_id}",
    response_model=Response[LabOut],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员无权访问"},
        400: {"model": ErrorResponse, "description": "关闭时间必须晚于开放时间，或状态不合法"},
        404: {"model": ErrorResponse, "description": "实验室不存在或已被删除"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求"},
    },
)
def update_lab(
    lab_id: int,
    data: LabUpdate,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """管理员编辑实验室（PUT /api/lab/{lab_id}）：传哪个字段改哪个

    具体流程见 services/lab.py 的 update_lab()：查存在 → 校验 → 部分更新。
    """
    return lab_service.update_lab(lab_id, data, db)


@router.delete(
    "/{lab_id}",
    response_model=Response[None],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员无权访问"},
        400: {"model": ErrorResponse, "description": "该实验室下还有设备，不能删除"},
        404: {"model": ErrorResponse, "description": "实验室不存在或已被删除"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求"},
    },
)
def delete_lab(
    lab_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """管理员删除实验室（DELETE /api/lab/{lab_id}）

    具体流程见 services/lab.py 的 delete_lab()：查存在 → 检查是否还有
    设备挂靠（有则 400，外键约束不允许删被引用的父行）→ 删除。
    """
    return lab_service.delete_lab(lab_id, db)

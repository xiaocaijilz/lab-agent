"""设备接口：GET /api/equipment/list、POST /api/equipment、PUT/DELETE /api/equipment/{equip_id}

权限设计和 lab 模块正好相反（对照着看）：
    读（GET /list）：get_current_user——学生在实验室卡片点"查看设备"
                    跳进的实验室设备页（labequ.vue）要看设备，登录即可
                    访问（支持 lab_id 筛选只看某间实验室的设备）；
    写（POST / PUT / DELETE）：require_admin——"管理"动作只有管理员能做。
前端配套：管理员在"设备列表管理"页（equ.vue）管理设备；学生只读，
接口层权限兜底——前端藏按钮只是体验优化，真正的权限在接口层。
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.common.response import ErrorResponse, Response
from app.database import get_db
from app.dependencies.auth import get_current_user, require_admin
from app.models import User
from app.schemas import EquipmentCreate, EquipmentListData, EquipmentOut, EquipmentUpdate
from app.services import equipment as equipment_service

# prefix="/api/equipment"：本文件所有接口地址都以 /api/equipment 开头
router = APIRouter(prefix="/api/equipment", tags=["equipment"])


@router.get(
    "/list",
    response_model=Response[EquipmentListData],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求（页码/每页条数/关键词超长）"},
        # 故意没有 403：这个接口登录即可访问（学生要看设备列表），
        # 和 lab 模块的列表接口（管理员专属）是相反的设计
    },
)
def list_equipment(
    page: int = Query(1, ge=1, description="页码（从 1 开始）"),
    page_size: int = Query(10, ge=1, le=100, description="每页条数（1~100）"),
    keyword: str | None = Query(None, max_length=50, description="模糊搜索关键词（匹配名称/规格/说明/实验室名）"),
    lab_id: int | None = Query(None, ge=1, description="按所属实验室筛选（实验室 ID，不传=全部）"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """设备分页列表 + 模糊搜索（GET /api/equipment/list）

    权限：登录即可（get_current_user）。user 参数在函数体里用不上，
    和 user 模块一样是"挂权限依赖"的载体。

    lab_id 和 keyword 可同时传（在"某实验室里搜关键词"，是 AND 关系），
    分页和筛选的具体逻辑见 services/equipment.py 的 list_equipment()。
    """
    return equipment_service.list_equipment(page, page_size, keyword, lab_id, db)


@router.post(
    "",
    response_model=Response[EquipmentOut],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员无权访问"},
        404: {"model": ErrorResponse, "description": "lab_id 指向的实验室不存在"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求（如数量超出 0~10000）"},
    },
)
def create_equipment(
    data: EquipmentCreate,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """管理员新增设备（POST /api/equipment）

    权限：require_admin 在进函数之前把非管理员挡在门外（403）；
    user 参数是"挂权限依赖"的载体。
    具体流程见 services/equipment.py 的 create_equipment()：查实验室 → 落库。
    """
    return equipment_service.create_equipment(data, db)


@router.put(
    "/{equip_id}",
    response_model=Response[EquipmentOut],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员无权访问"},
        400: {"model": ErrorResponse, "description": "状态不合法"},
        404: {"model": ErrorResponse, "description": "设备不存在或已被删除，或新的所属实验室不存在"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求"},
    },
)
def update_equipment(
    equip_id: int,
    data: EquipmentUpdate,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """管理员编辑设备（PUT /api/equipment/{equip_id}）：传哪个字段改哪个

    具体流程见 services/equipment.py 的 update_equipment()：查存在 →
    校验状态/实验室 → 部分更新。
    """
    return equipment_service.update_equipment(equip_id, data, db)


@router.delete(
    "/{equip_id}",
    response_model=Response[None],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "非管理员无权访问"},
        404: {"model": ErrorResponse, "description": "设备不存在或已被删除"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求"},
    },
)
def delete_equipment(
    equip_id: int,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """管理员删除设备（DELETE /api/equipment/{equip_id}）

    具体流程见 services/equipment.py 的 delete_equipment()。
    """
    return equipment_service.delete_equipment(equip_id, db)

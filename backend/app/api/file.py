"""文件接口：POST /api/file/upload、DELETE /api/file/{file_id}

上传接口的请求体是 multipart 表单而不是 JSON：文件是二进制数据，JSON 装不住。
表单里的字段名叫 file——前端用 FormData 提交时写
    formData.append("file", 文件对象)
和下面函数签名里 File(...) 的参数名对上即可，名字对不上会返回 422。

和 auth/user 的分工完全一致：这里只声明路由和文档、接收参数，
取名 / 落盘 / 删库等业务逻辑都在 services/file.py。
"""

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.common.response import ErrorResponse, Response
from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models import User
from app.schemas import FileOut
from app.services import file as file_service

# prefix="/api/file"：本文件所有接口地址都以 /api/file 开头
# tags=["file"]：Swagger 文档里单独归到 "file" 一栏
router = APIRouter(prefix="/api/file", tags=["file"])


@router.post(
    "/upload",
    response_model=Response[FileOut],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        413: {"model": ErrorResponse, "description": "文件大小超过限制（最大 50MB）"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求（比如没带 file 字段）"},
    },
)
def upload_file(
    file: UploadFile = File(..., description="要上传的文件（multipart 表单里字段名为 file）"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """上传文件：登录后可用（头像就是这个接口传的）

    具体流程见 services/file.py 的 upload_file()：取名 → 落盘 → 入库。
    """
    return file_service.upload_file(file, user, db)


@router.delete(
    "/{file_id}",
    response_model=Response[None],
    responses={
        401: {"model": ErrorResponse, "description": "未登录 / token 无效或过期"},
        403: {"model": ErrorResponse, "description": "无权删除他人的文件（仅本人或管理员可删）"},
        404: {"model": ErrorResponse, "description": "文件不存在或已被删除"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求"},
    },
)
def delete_file(
    file_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除文件：仅上传者本人或管理员

    具体流程见 services/file.py 的 delete_file()：查记录 → 权限校验 → 删盘 → 删库。
    """
    return file_service.delete_file(file_id, user, db)

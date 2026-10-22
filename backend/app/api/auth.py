"""认证接口：POST /api/auth/login、POST /api/auth/register

接口层只做三件事：声明路由和文档、接收参数、把业务交给 service 层。
登录、注册真正的业务逻辑（查库、比对、哈希、落库）在 services/auth.py。
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.common.response import ErrorResponse, Response
from app.database import get_db
from app.schemas import LoginOut, RegisterOut, UserLogin, UserRegister
from app.services import auth as auth_service

# prefix="/api/auth"：这个文件里所有接口的地址都自动以 /api/auth 开头
# tags=["auth"]：Swagger 文档按 tags 分组展示，同一类接口归到一栏
router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post(
    "/login",
    response_model=Response[LoginOut],
    responses={
        # 失败时返回什么，这里如实写进文档。
        # 运行时这些响应由 common/exceptions.py 的全局处理器返回；
        # 不写 responses 的话，Swagger 里 401/403 不显示、422 显示旧的 detail 格式
        401: {"model": ErrorResponse, "description": "账号或密码错误"},
        403: {"model": ErrorResponse, "description": "账号已被禁用"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求"},
    },
)
def login(data: UserLogin, db: Session = Depends(get_db)):
    """登录：校验账号密码，成功返回 token + 用户信息

    具体流程见 services/auth.py 的 login()：查库比对 → 状态检查 → 签发 token。
    """
    return auth_service.login(data, db)


@router.post(
    "/register",
    response_model=Response[RegisterOut],
    responses={
        # 账号 / 邮箱 / 手机号撞唯一索引时，services 里查重后返回 400；
        # 不查直接插库的话会抛 IntegrityError，变 500
        400: {"model": ErrorResponse, "description": "账号 / 邮箱 / 手机号已被注册"},
        422: {"model": ErrorResponse, "description": "请求参数不符合要求"},
    },
)
def register(data: UserRegister, db: Session = Depends(get_db)):
    """注册：学生自助注册账号

    具体流程见 services/auth.py 的 register()：查重 → 哈希 → 落库。
    """
    return auth_service.register(data, db)

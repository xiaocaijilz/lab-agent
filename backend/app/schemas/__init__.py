"""接口数据模型包

和 models 包不同：schemas 不需要"注册"给任何东西，
这里的 import 纯粹是为了用起来方便——
写 from app.schemas import UserLogin 比 from app.schemas.auth import UserLogin 短一截。
"""

from app.schemas.auth import LoginOut, RegisterOut, UserLogin, UserRegister
from app.schemas.booking import BookingAdminListData, BookingAdminOut, BookingCreate, BookingListData, BookingOut
from app.schemas.chat import ChatMessage, ChatRequest
from app.schemas.equipment import EquipmentCreate, EquipmentListData, EquipmentOut, EquipmentUpdate
from app.schemas.file import FileOut
from app.schemas.lab import LabCreate, LabListData, LabOption, LabOut, LabUpdate
from app.schemas.user import (
    UserAdminUpdate,
    UserCreate,
    UserListData,
    UserOut,
    UserPasswordUpdate,
    UserUpdate,
)

__all__ = [
    "UserLogin",
    "LoginOut",
    "UserRegister",
    "RegisterOut",
    "FileOut",
    "UserUpdate",
    "UserPasswordUpdate",
    "UserCreate",
    "UserAdminUpdate",
    "UserOut",
    "UserListData",
    "ChatMessage",
    "ChatRequest",
    "LabCreate",
    "LabUpdate",
    "LabOut",
    "LabListData",
    "LabOption",
    "EquipmentCreate",
    "EquipmentUpdate",
    "EquipmentOut",
    "EquipmentListData",
    "BookingAdminListData",
    "BookingAdminOut",
    "BookingCreate",
    "BookingOut",
    "BookingListData",
]

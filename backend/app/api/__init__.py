"""api 包：所有接口路由都写在这里，按业务拆文件

main.py 只挂这一个总路由；以后每加一个业务模块（user.py、lab.py……），
在这里 include 一行，不用再回头改 main.py。
"""

from fastapi import APIRouter

from app.api import auth, booking, chat, equipment, file, lab, user

# 总路由：名字起 api_router，表示"API 的总入口"
api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(user.router)
api_router.include_router(lab.router)
api_router.include_router(equipment.router)
api_router.include_router(booking.router)
api_router.include_router(file.router)
api_router.include_router(chat.router)

"""模型包：app/models 下每个文件定义一张表

这里有一个初学者最容易踩的坑——**模型类必须在这里 import 一遍**：
SQLAlchemy 建表靠 Base.metadata 收集"哪些类映射成了表"，
而类只有被 import 到的那一刻，才会往 metadata 里注册自己。
以后每新建一个模型文件，都要记得回到这里补一行 import，
否则 create_all 建表时会静默跳过那张表——不报错，但表就是不建。
"""

from app.models.booking import Booking
from app.models.equipment import Equipment
from app.models.file import File
from app.models.lab import Lab
from app.models.user import User

# __all__ 只是给 from app.models import * 和 IDE 提示用的，可写可不写
__all__ = ["Booking", "Equipment", "File", "Lab", "User"]

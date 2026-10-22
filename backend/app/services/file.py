"""文件上传 / 删除的业务逻辑

api/file.py 只负责收请求，真正的活都在这里：
    上传：防路径穿越地取名 → 读内容 → 大小检查 → 写磁盘 → 记数据库
    删除：查记录 → 校验权限（本人或管理员）→ 删磁盘文件 → 删数据库记录

写入顺序有讲究——先写磁盘、后写数据库：
  · 反过来（先入库、后写盘）的话，写盘失败会留下一条"指向不存在文件"的脏记录，
    还要回头把它删掉；
  · 按现在的顺序，写盘失败直接返回错误，库里干干净净，没有任何半成品。
删除反过来、先删盘再删库，理由写在 delete_file 里。
"""

import os
from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.common.response import error, success
from app.config import UPLOAD_DIR
from app.models import File, User
from app.schemas import FileOut

# 上传大小上限：50MB（字节）。
# 放这里而不是 config.py：这是本模块自己的业务规则；
# config.py 放的是"多个模块都要用"的配置（比如 UPLOAD_DIR，服务和 main 都要用）
MAX_UPLOAD_SIZE = 50 * 1024 * 1024


def upload_file(file: UploadFile, user: User, db: Session):
    """上传文件：每个登录用户都能传，记录里带上传者是谁"""

    # 1. 原始文件名只取"最后一段"。浏览器有时会把完整路径塞进文件名
    #    （比如 C:\fakepath\头像.png），Path(...).name 会把路径部分剥掉，
    #    从源头堵住"路径穿越"。剥完的原始名只进数据库、不进磁盘路径，
    #    所以中文、空格原样保留
    original_name = Path(file.filename or "unnamed").name

    # 2. 磁盘存储名 = 32 位随机十六进制串 + 小写扩展名（扩展名来自"剥过路径"的名字，
    #    里面绝不会有路径分隔符）。两个用户传同名文件不会互相覆盖，别人也猜不到地址
    ext = os.path.splitext(original_name)[1].lower()
    stored_name = uuid4().hex + ext

    # 3. 读内容 + 检查大小。上限只有 50MB，一次性读进内存最直观；
    #    代价是每个上传请求峰值约 50MB 内存，教程规模完全够用。
    #    以后上限放宽到几百 MB 时，这里要改成"边读边写边计数"的流式写法
    content = file.file.read()
    if len(content) > MAX_UPLOAD_SIZE:
        return error("文件大小超过限制（最大 50MB）", code=413)

    # 4. 先写磁盘（wb = 二进制写模式）。写失败（磁盘满、没权限）直接返回 500，
    #    此时数据库里还没有任何记录，不需要做任何清理
    dest = UPLOAD_DIR / stored_name
    try:
        with open(dest, "wb") as f:
            f.write(content)
    except OSError:
        return error("文件保存失败，请稍后重试", code=500)

    # 5. 再记数据库。URL 统一用 "/" 分隔的相对路径：
    #    Web 里正斜杠通用，前端 <img src>、以后存进 user.avatar 的都是这个值
    record = File(
        filename=original_name,
        stored_name=stored_name,
        size=len(content),
        content_type=file.content_type,
        url=f"/uploads/{stored_name}",
        uploader_id=user.id,
    )
    db.add(record)
    try:
        db.commit()
    except Exception:
        # 入库失败（比如撞了唯一索引，概率极低）：回滚会话 + 把刚写的磁盘文件
        # 删掉，不留"孤儿文件"，然后交给全局异常处理器统一返回 500 并记日志
        db.rollback()
        dest.unlink(missing_ok=True)
        raise
    db.refresh(record)  # 重新读一遍，拿到数据库生成的自增 id 等值
    return success(FileOut.model_validate(record))


def delete_file(file_id: int, user: User, db: Session):
    """删除文件：只有上传者本人和管理员能删"""

    record = db.get(File, file_id)
    if record is None:
        return error("文件不存在或已被删除", code=404)

    # 权限检查：不是本人传的文件，只有 admin 能动
    if record.uploader_id != user.id and user.role != "admin":
        return error("无权删除他人的文件", code=403)

    # 先删磁盘文件、再删数据库记录：
    # 反过来删了记录、文件却删不掉（Windows 上文件被其它程序占用是常事），
    # 就留下一个"数据库里查不到、磁盘上还占着"的孤儿文件，永远没人清理；
    # 按现在的顺序，删盘失败会直接返回错误，记录还在，用户重试即可
    dest = UPLOAD_DIR / record.stored_name
    try:
        # missing_ok=True：磁盘上文件已经不在了也当作成功，
        # 容忍"被手动删过"这种不一致，别让它卡住删记录
        dest.unlink(missing_ok=True)
    except OSError:
        return error("删除文件失败，请稍后重试", code=500)

    db.delete(record)
    db.commit()
    return success()  # 删除没有"响应数据"可给：data=null 就是成功标志

"""文件相关的接口数据模型

上传接口的请求体是 multipart 表单（二进制文件装不进 JSON），
所以这里没有"请求体"模型，只有响应体：
    POST   /api/file/upload   → FileOut
    DELETE /api/file/{id}     → 没有响应数据（data 恒为 null），不用单独定义

前端拿到 FileOut 后：把 url 存进 user.avatar，头像就能显示了。
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class FileOut(BaseModel):
    """上传成功后的文件信息"""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="文件 ID")
    filename: str = Field(description="原始文件名")
    size: int = Field(description="文件大小（字节）")
    content_type: str | None = Field(default=None, description="MIME 类型（客户端自报，仅供参考）")
    url: str = Field(description="访问地址（相对路径），可直接放进 <img src>")
    uploader_id: int = Field(description="上传者用户 ID")
    create_time: datetime = Field(description="上传时间")

"""AI 对话助手接口的请求模型：POST /api/chat 的请求体

和安全有关的一点：role 只允许 user / assistant 两种——
system 角色的提示词由后端自己拼（见 services/chat.py 的 SYSTEM_PROMPT），
不允许前端传，否则谁都能用浏览器直接改写助手的系统设定。
"""

from typing import Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    """单条对话消息：前端把历史对话按时间顺序发来，后端拼上系统提示词转发给大模型"""

    role: Literal["user", "assistant"] = Field(description="消息角色：user=用户，assistant=助手")
    content: str = Field(min_length=1, max_length=4000, description="消息内容（1~4000 字符）")


class ChatRequest(BaseModel):
    """聊天请求体：messages 上限 20 条，防止超长上下文打爆大模型接口的 token 上限"""

    messages: list[ChatMessage] = Field(
        default_factory=list,
        max_length=20,
        description="历史对话（时间顺序，最多 20 条）；不含 system 消息",
    )

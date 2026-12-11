"""后台操作日志响应：白名单字段只包含事件时间、操作和内部编号。"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

AuditCategory = Literal["login", "account", "booking"]
AuditResult = Literal["success", "denied", "throttled"]


class AuditLogRead(BaseModel):
    """从已有安全日志解析出的事件，供管理员筛选查看。"""

    occurred_at: datetime = Field(description="事件发生的北京时间，包含时区")
    category: AuditCategory
    action: str = Field(description="已登记的后端操作代码")
    actor_user_id: int | None = Field(description="操作账号内部编号；未知或离线操作为null")
    target_id: int | None = Field(description="日志记载的操作对象内部编号；无对象为null")
    result: AuditResult

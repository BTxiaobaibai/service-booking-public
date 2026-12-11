"""营业控制和预约限制的请求、响应结构，按实际操作分组。"""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, UUID4, ValidationInfo, field_serializer,
    field_validator, model_validator,
)

from error_codes import ErrorCode, InputError
from schemas.appointment import format_booking_datetime


ClosureMode = Literal["duration", "today", "custom"]
OnlineBookingState = Literal["open", "paused", "outside_business_hours"]
CLOSURE_MODE_FIELDS = {
    "duration": {"duration_minutes": "暂停时长（15、30或60分钟）"},
    "today": {},
    "custom": {"start_at": "暂停开始时间（带时区）", "end_at": "暂停结束时间（带时区）"},
}


# 暂停提交：三种模式共用路径，按模式核对哪些字段应出现。
class ClosureSave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    closure_mode: ClosureMode
    request_id: UUID4
    duration_minutes: int | None = Field(default=None, strict=True)
    start_at: AwareDatetime | None = None
    end_at: AwareDatetime | None = None

    # 拒绝当前暂停模式用不到的字段，报错位置精确到提交的字段。
    @field_validator("duration_minutes", "start_at", "end_at", mode="before")
    @classmethod
    def reject_fields_outside_mode(cls, value, info: ValidationInfo):
        mode = info.data.get("closure_mode")
        if mode is not None and info.field_name not in CLOSURE_MODE_FIELDS[mode]:
            raise InputError(ErrorCode.EXTRA_FIELD)
        return value

    # 固定时长只允许三档，使用已有选项错误提示合法值。
    @field_validator("duration_minutes")
    @classmethod
    def validate_duration_option(cls, value: int | None) -> int | None:
        if value is not None and value not in (15, 30, 60):
            raise InputError(ErrorCode.OPTION_INVALID, field="暂停时长", options="15、30或60分钟")
        return value

    # 暂停模式决定哪些字段必填，省略或传null时说明具体缺少的内容。
    @model_validator(mode="after")
    def validate_mode_fields(self):
        fields = CLOSURE_MODE_FIELDS[self.closure_mode]
        missing = [label for field, label in fields.items() if getattr(self, field) is None]
        if missing:
            raise InputError(ErrorCode.FIELD_REQUIRED, action="填写", field="和".join(missing))
        return self


# 暂停查询与撤销响应：统一返回实际生效区间与撤销时间。
class ClosureRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    closure_mode: ClosureMode
    start_at: datetime
    end_at: datetime
    revoked_at: datetime | None

    # 库内UTC转换成门店当地时间，便于营业控制弹窗直接回显。
    @field_serializer("start_at", "end_at", "revoked_at")
    def serialize_times(self, value):
        return format_booking_datetime(value) if value is not None else None


# 工作台：供两端运营进入或刷新日常预约处理页面。
class BookingWorkbenchRead(BaseModel):
    date: date
    online_booking_state: OnlineBookingState
    confirmed_count: int
    in_service_count: int
    completed_count: int
    cancelled_count: int
    no_show_count: int
    pending_notification_count: int
    pending_action_count: int = Field(ge=0)
    booking_closures: list[ClosureRead]


# 运营工作台只回显用于核对顾客与限制的信息。
class ActiveRestrictionRead(BaseModel):
    id: int
    user_id: int
    display_name: str | None
    booking_phone_masked: str | None
    source_type: Literal["late_cancel", "no_show"]
    expires_at: datetime

    @field_serializer("expires_at")
    def serialize_expiry(self, value):
        return format_booking_datetime(value)


# 预约限制人工处理：后台解除和重置计次都要求填写处理依据。
class RestrictionReason(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


# 限制处理结果：来源预约来自关联的历史事件，避免复制身份资料。
class RestrictionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    booking_id: int
    source_type: Literal["late_cancel", "no_show"]
    starts_at: datetime
    expires_at: datetime
    released_at: datetime | None
    released_by_user_id: int | None
    release_reason: str | None

    # 限制的实际起止与人工解除时间按门店时区输出。
    @field_serializer("starts_at", "expires_at", "released_at")
    def serialize_times(self, value):
        return format_booking_datetime(value) if value is not None else None


# 管理员打开账号的限制列表：同时回显当前计次以便决定是否重置。
class RestrictionListRead(BaseModel):
    booking_violation_count_in_window: int
    items: list[RestrictionRead]


# 重置结果：告知管理员计次的新起点及是否同时解除了预约限制。
class ViolationResetRead(BaseModel):
    booking_violation_reset_at: datetime
    released_restriction_id: int | None

    # 回显管理员此次操作的实际时刻。
    @field_serializer("booking_violation_reset_at")
    def serialize_reset_time(self, value):
        return format_booking_datetime(value)

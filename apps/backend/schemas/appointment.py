"""预约接口数据：校验提交参数，定义时间卡片、预约快照和时区明确的响应。"""

from error_codes import ErrorCode, InputError
from datetime import date as Date, datetime, time, timezone
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, UUID4, ValidationInfo, field_serializer, field_validator,
    model_validator,
)

from config.app_config import BOOKING_ZONE
from schemas.media import DisplayImage
from schemas.response import PageData
from schemas.wechat_profile import mask_phone


BookingStatus = Literal["confirmed", "in_service", "completed", "cancelled", "no_show"]
AdminBookingStatus = BookingStatus | Literal["closed_unverified"]
PendingBookingAction = Literal["all", "service_outcome", "customer_notification"]
CorrectedBookingStatus = Literal["completed", "cancelled"]
CustomerCancellationReason = Literal["unexpected_event", "plan_changed", "wrong_time_or_service", "other"]
CustomerNotificationStatus = Literal["pending", "notified"]


# 格式化预约和事件时间：将库内UTC转换为门店时区，响应带明确的UTC偏移。
def format_booking_datetime(value: datetime) -> str:
    return value.replace(tzinfo=timezone.utc).astimezone(BOOKING_ZONE).isoformat()


# 预约时间格式校验：创建与改约统一使用门店当地的整分钟时刻。
def validate_booking_start_time(value: time) -> time:
    if value.tzinfo is not None or value.second != 0 or value.microsecond != 0:
        raise InputError(ErrorCode.BOOKING_TIME_FORMAT_INVALID)
    return value


# 创建预约的输入：账号、价格及结束时间由后端确定，不接受客户端指定。
class AppointmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service_id: int = Field(ge=1)
    date: Date
    start_time: time = Field(examples=["10:00"])
    request_id: UUID4 = Field(examples=["773e6c12-5c4f-482e-a90f-ea3748e372e1"])

    note: str | None = Field(default=None, max_length=500, description="可选到店备注；不必填写姓名或家人手机号")

    # 备注规范化：省略、null、空白都表示无备注；防重比较使用同一个清理结果。
    @field_validator("note")
    @classmethod
    def normalize_note(cls, value):
        if value is None:
            return None
        return value.strip() or None

    # 入参校验：Pydantic解析start_time后自动调用，防止秒数或自带时区干扰候选时间规则。
    @field_validator("start_time")
    @classmethod
    def validate_start_time(cls, value):
        """value已是time对象；合法则原样返回，否则抛ValueError，由FastAPI转换为422。"""
        return validate_booking_start_time(value)


# 单张时间卡片：只返回余量，不返回其他账号的预约信息。
class TimeSlot(BaseModel):
    start_time: time
    end_time: time
    available: bool
    remaining_capacity: int
    unavailable_reason: Literal["booking_paused", "capacity_full"] | None = None

    # 响应格式化：Pydantic输出时间卡片时自动调用，将time对象转成前端展示的HH:mm。
    @field_serializer("start_time", "end_time")
    def serialize_time(self, value):
        """接收start_time或end_time，返回如10:00的字符串；不参与容量和时长计算。"""
        return value.strftime("%H:%M")


# 时间查询整体响应：日期和时区说明这些卡片属于门店哪一天。
class TimeSlotsRead(BaseModel):
    service_id: int
    date: Date
    timezone: str
    duration_minutes: int
    slots: list[TimeSlot]


# 创建、本人列表和详情使用的基础响应：返回备注及脱敏电话快照，不返回完整号码或账号凭据。
class AppointmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    service_id: int
    service_name_snapshot: str
    price_cent_snapshot: int
    booking_phone_snapshot_masked: str | None = Field(default=None, validation_alias="booking_phone_snapshot")
    note: str | None = None
    start_at: datetime
    end_at: datetime
    occupied_until: datetime
    status: BookingStatus
    request_id: str
    created_at: datetime

    # 电话响应脱敏：validation_alias从ORM的快照列取值，对外只保留带masked的字段名。
    @field_validator("booking_phone_snapshot_masked", mode="before")
    @classmethod
    def hide_booking_phone(cls, value):
        return mask_phone(value)

    # 响应格式化：创建结果或本人列表输出JSON时自动调用，为库内UTC补上明确的展示时区。
    @field_serializer("start_at", "end_at", "occupied_until", "created_at")
    def serialize_datetime(self, value):
        """接收库内无时区的UTC datetime，返回如2026-10-29T10:00:00+08:00的字符串。"""
        # 此处库内时钟本来就是UTC，只补标记再转换；与to_utc接收门店时间的方向相反。
        return format_booking_datetime(value)


# 本人预约列表项：附带当前项目的缩略图，无可用封面时为空。
class AppointmentListItem(AppointmentRead):
    service_cover: DisplayImage | None = None


# 本人取消提醒：只返回定位原单与展示摘要所需的数据。
class StoreCancellationNotice(BaseModel):
    booking_id: int
    service_name_snapshot: str
    start_at: datetime
    cancelled_at: datetime

    # 提醒与预约列表使用相同门店时区。
    @field_serializer("start_at", "cancelled_at")
    def serialize_notice_times(self, value: datetime):
        return format_booking_datetime(value)


# 本人分页：显式查询提醒时才附带独立的近期门店取消记录。
class AppointmentListPage(PageData[AppointmentListItem]):
    recent_store_cancellations: list[StoreCancellationNotice] = Field(
        default_factory=list, description="仅请求门店取消提醒时返回，空数组表示窗口内无记录。",
    )


# 本人详情：返回取消来源、原因、有效签到码和公开的历史时间。
class AppointmentDetailRead(AppointmentRead):
    cancelled_by_store: bool = False
    cancellation_reason: str | None = None
    check_in_code: str | None = None
    is_late_cancel: bool | None = None
    triggered_booking_restriction: bool = False
    previous_start_at: datetime | None = None
    no_show_marked_at: datetime | None = None

    # 事件时间沿用预约时间的门店时区格式，无对应记录时返回null。
    @field_serializer("previous_start_at", "no_show_marked_at")
    def serialize_event_time(self, value: datetime | None):
        return format_booking_datetime(value) if value is not None else None


# 顾客取消预览：返回当前判断及提交前应明确告知的限制天数。
class BookingCancelPreview(BaseModel):
    is_late_cancel: bool
    late_cancel_threshold_minutes: int
    booking_violation_count_in_window: int
    booking_violation_window_days: int
    restriction_days_if_cancelled: int | None


# 顾客确认取消：后端仍会重算临期及限制，不信任客户端对时间的判断。
class CustomerCancellationSave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cancellation_reason: CustomerCancellationReason
    cancellation_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None
    accept_late_cancel: bool = Field(default=False, strict=True)
    accepted_restriction_days: int | None = Field(default=None, ge=1, le=36500, strict=True)

    # 顾客取消说明校验：原因字段先校验，填写说明时只接受「其他」。
    @field_validator("cancellation_note")
    @classmethod
    def validate_note(cls, value: str | None, info: ValidationInfo) -> str | None:
        reason = info.data.get("cancellation_reason")
        if value and reason is not None and reason != "other":
            raise InputError(ErrorCode.OPTION_INVALID, field="填写补充说明时，取消原因", options="「其他」")
        return value or None


# 顾客改约：只允许选择新时间，编号用于辨认同一次提交。
class BookingReschedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: Date
    start_time: time = Field(examples=["14:00"])
    request_id: UUID4

    # 复用首次预约的开始时间校验。
    @field_validator("start_time")
    @classmethod
    def validate_start_time(cls, value):
        return validate_booking_start_time(value)


# 管理员更正误标爽约：只接受已核实的完成或取消结果。
class BookingNoShowCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    corrected_status: CorrectedBookingStatus
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


# 初次提交取消原因和告知状态；之后可省略原因，仅补记已通知。
class StoreCancellationSave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cancellation_reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)] | None = Field(
        default=None, description="首次取消必填，补记告知时省略。",
    )
    customer_notification_status: CustomerNotificationStatus

    # 对比字段是否出现：显式null无效，省略原因只用于补记已通知。
    @model_validator(mode="after")
    def validate_cancellation_form(self):
        if self.cancellation_reason is None:
            if "cancellation_reason" in self.model_fields_set:
                raise InputError(ErrorCode.STRING_INVALID, field="取消原因")
            if self.customer_notification_status == "pending":
                raise InputError(ErrorCode.FIELD_REQUIRED, action="填写", field="取消原因")
        return self


# 查码和到店签到共用六位数字字符串格式，以保留前导零。
class BookingCheckInCode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    check_in_code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")


# 到店签到可附带查码时展示的开始时间，防止改约后确认错时段。
class BookingCheckIn(BookingCheckInCode):
    expected_start_at: AwareDatetime | None = None


# 查码候选只返回人工核对信息，电话使用四位尾号。
class BookingCheckInCandidateRead(BaseModel):
    id: int
    service_name_snapshot: str
    start_at: datetime
    end_at: datetime
    booking_phone_snapshot_last_four: str | None

    # 与运营预约列表使用相同的门店时区。
    @field_serializer("start_at", "end_at")
    def serialize_times(self, value):
        return format_booking_datetime(value)


# 完成服务：只为漏签到补记提供备注，必填条件由锁内预约状态决定。
class BookingComplete(BaseModel):
    model_config = ConfigDict(extra="forbid")
    completion_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


# 后台列表：包含筛选所需状态，完整电话和备注只在详情中返回。
class AdminBookingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    service_name_snapshot: str
    start_at: datetime
    end_at: datetime
    status: AdminBookingStatus
    customer_notification_status: CustomerNotificationStatus | None = None

    # 序列化后台列表与详情共用的两个服务时刻。
    @field_serializer("start_at", "end_at")
    def serialize_times(self, value):
        return format_booking_datetime(value)


# 顾客档案结果筛选及顾客取消来源，沿用已保存的预约状态和取消事件。
CustomerBookingHistoryResult = Literal["completed", "normal_cancel", "late_cancel", "no_show"]


class CustomerBookingHistoryRead(AdminBookingRead):
    """顾客预约档案条目，用预约编号打开已有后台预约详情。"""

    cancellation_kind: Literal["normal", "late", "store"] | None = Field(
        description="正常取消、临期取消、门店取消；没有对应取消事件为null",
    )


# 后台历史条目：展示提交、取消及已通知的实际时间。
class BookingEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    event_type: Literal[
        "submitted", "store_cancelled", "customer_notified", "checked_in", "completed",
        "customer_cancelled", "rescheduled", "no_show_marked", "no_show_corrected",
    ]
    occurred_at: datetime
    actor_user_id: int | None = None
    previous_start_at: datetime | None = None
    new_start_at: datetime | None = None
    corrected_status: CorrectedBookingStatus | None = None
    correction_reason: str | None = None

    # 将历史事件的UTC时间用于门店页面显示。
    @field_serializer("occurred_at", "previous_start_at", "new_start_at")
    def serialize_event_time(self, value):
        return format_booking_datetime(value) if value is not None else None


# 后台详情：使用预约保存的电话号码，供运营打开取消弹窗时联系顾客。
class AdminBookingDetailRead(AdminBookingRead):
    user_id: int | None
    service_id: int
    price_cent_snapshot: int
    booking_phone_snapshot: str | None
    note: str | None
    cancellation_reason: str | None = None
    completion_note: str | None = None
    is_late_cancel: bool | None = None
    triggered_booking_restriction: bool = False
    status_history: list[BookingEventRead] = Field(default_factory=list)

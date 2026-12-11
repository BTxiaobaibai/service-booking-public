"""门店接口数据：校验公开联系方式、地图坐标、营业时间及预约参数。"""

from config import app_config
from config.app_config import BOOKING_BUFFER_MINUTES, BOOKING_CAPACITY, BOOKING_DAYS_AHEAD, BOOKING_SLOT_MINUTES
from error_codes import ErrorCode, InputError
from datetime import time

from pydantic import BaseModel, ConfigDict, Field, model_validator
from schemas.booking_control import OnlineBookingState
from schemas.media import MediaRead, StoreImageBinding


# 创建接口输入模型，校验提交字段；Pydantic的BaseModel不是SQLAlchemy的数据库基类。
class StoreFields(BaseModel):
    # 去掉字符串首尾空白，拒绝未定义字段，避免拼错字段仍被当作保存成功。
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    # Field规定长度与默认值；没有默认值的名称和开关门时间必须提交。
    name: str = Field(min_length=1, max_length=100)
    introduction: str = Field(default="", max_length=10000)
    address: str = Field(default="", max_length=255)
    phone: str = Field(default="", max_length=32, description="公开门店电话，不是顾客手机号")
    wechat_contact: str = Field(default="", max_length=100, description="公开门店微信联系方式")
    latitude: float | None = Field(default=None, ge=-90, le=90, strict=True, description="门店纬度（度）")
    longitude: float | None = Field(default=None, ge=-180, le=180, strict=True, description="门店经度（度）")
    open_time: time = Field(examples=["07:30"])
    close_time: time = Field(examples=["21:30"])
    # 未传字段时仅用于首次默认；保存逻辑会区分“没传”和“明确修改”，避免重置旧设置。
    booking_min_advance_minutes: int = Field(default=120, ge=0, le=2147483647, strict=True)
    # .env只提供首次保存的初值；已有门店未提交这些字段时，CRUD保留数据库原值。
    booking_capacity: int = Field(default=BOOKING_CAPACITY, ge=1, le=100, strict=True, description="同时在线预约容量")
    booking_days_ahead: int = Field(default=BOOKING_DAYS_AHEAD, ge=0, le=30, strict=True, description="提前开放的自然日数；0表示仅当天")
    booking_slot_minutes: int = Field(default=BOOKING_SLOT_MINUTES, ge=15, le=60, multiple_of=15, strict=True, description="开始时间粒度，可选15/30/45/60分钟")
    booking_buffer_minutes: int = Field(default=BOOKING_BUFFER_MINUTES, ge=0, le=120, multiple_of=15, strict=True, description="服务后缓冲分钟数；0表示无缓冲")

    # 校验营业时间：用于后台保存门店，在字段校验后检查时间粒度及开关门顺序。
    @model_validator(mode="after")
    def validate_opening_time(self):
        for value in (self.open_time, self.close_time):
            if value is None:
                continue
            if value.tzinfo is not None or value.second or value.microsecond or value.minute % 15:
                raise InputError(ErrorCode.OPENING_TIME_INVALID)
        if self.open_time is not None and self.close_time is not None and self.open_time >= self.close_time:
            raise InputError(ErrorCode.OPENING_ORDER_INVALID)
        return self


# 局部保存输入：工厂生成的None仅作未传占位，不是接口默认值；类型仍拒绝显式null，写入按model_fields_set取值。
class StoreSave(StoreFields):
    name: str = Field(default_factory=lambda: None, min_length=1, max_length=100, description="已有门店省略保留；首次创建必填，不接受null或空串")
    open_time: time = Field(default_factory=lambda: None, examples=["07:30"], description="已有门店省略保留；首次创建必填，不接受null")
    close_time: time = Field(default_factory=lambda: None, examples=["21:30"], description="已有门店省略保留；首次创建必填，不接受null")
    # 新增字段未传时保留原图，明确[]清空；不接受null以避免误操作。
    images: list[StoreImageBinding] = Field(default_factory=list)
    late_cancel_threshold_minutes: int = Field(default=app_config.LATE_CANCEL_THRESHOLD_MINUTES, ge=0, le=2147483647, strict=True, description="临期取消的提前量，分钟。0表示开始前均为正常取消")
    booking_violation_window_days: int = Field(default=app_config.BOOKING_VIOLATION_WINDOW_DAYS, ge=1, le=36500, strict=True, description="预约违规滚动统计窗口，天")
    booking_violation_count_threshold: int = Field(default=app_config.BOOKING_VIOLATION_COUNT_THRESHOLD, ge=1, le=2147483647, strict=True, description="预约违规触发限制的次数")
    booking_restriction_days: int = Field(default=app_config.BOOKING_RESTRICTION_DAYS, ge=1, le=36500, strict=True, description="预约限制持续时间，天")
    max_reschedules: int = Field(default=app_config.MAX_RESCHEDULES, ge=0, le=1, strict=True, description="每笔预约可成功改约的次数，0关闭")

    # 校验地图坐标：两项都省略保留，两项都是null清空，数值也必须成对。
    @model_validator(mode="after")
    def validate_coordinates(self):
        supplied = self.model_fields_set & {"latitude", "longitude"}
        if len(supplied) == 1 or (self.latitude is None) != (self.longitude is None):
            raise InputError(ErrorCode.FIELD_REQUIRED, action="同时填写或清空", field="门店纬度和经度")
        return self


# 读取公共短字段：与保存输入分开组织，避免继承表单让主键、长介绍或图片夹在中间。
class StoreReadFields(BaseModel):
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True, extra="forbid")

    id: int
    name: str = Field(min_length=1, max_length=100)
    address: str = Field(default="", max_length=255)
    phone: str = Field(default="", max_length=32, description="公开门店电话，不是顾客手机号")
    wechat_contact: str = Field(default="", max_length=100, description="公开门店微信联系方式")
    latitude: float | None = Field(default=None, ge=-90, le=90, strict=True, description="门店纬度（度）")
    longitude: float | None = Field(default=None, ge=-180, le=180, strict=True, description="门店经度（度）")
    open_time: time = Field(examples=["07:30"])
    close_time: time = Field(examples=["21:30"])
    online_booking_state: OnlineBookingState = Field(description="当前时刻的线上接单状态，只读")
    booking_min_advance_minutes: int = Field(default=120, ge=0, le=2147483647, strict=True)
    booking_capacity: int = Field(default=BOOKING_CAPACITY, ge=1, le=100, strict=True, description="同时在线预约容量")
    booking_days_ahead: int = Field(default=BOOKING_DAYS_AHEAD, ge=0, le=30, strict=True, description="提前开放的自然日数；0表示仅当天")
    booking_slot_minutes: int = Field(default=BOOKING_SLOT_MINUTES, ge=15, le=60, multiple_of=15, strict=True, description="开始时间粒度，可选15/30/45/60分钟")
    booking_buffer_minutes: int = Field(default=BOOKING_BUFFER_MINUTES, ge=0, le=120, multiple_of=15, strict=True, description="服务后缓冲分钟数；0表示无缓冲")

    # 读取仍检查库中的营业时间；复用同一校验，不将请求的可省略规则带到响应。
    validate_opening_time = model_validator(mode="after")(StoreFields.validate_opening_time)


# 公开门店只组装允许展示的图片；长介绍和图组位于所有短字段之后。
class StoreRead(StoreReadFields):
    introduction: str = Field(default="", max_length=10000)
    images: list[MediaRead] = Field(default_factory=list)


# 后台规则在长字段之前，不能继承已经带images的公开响应再追加规则。
class StoreAdminRead(StoreReadFields):
    late_cancel_threshold_minutes: int
    booking_violation_window_days: int
    booking_violation_count_threshold: int
    booking_restriction_days: int
    max_reschedules: int
    introduction: str = Field(default="", max_length=10000)
    images: list[MediaRead] = Field(default_factory=list)

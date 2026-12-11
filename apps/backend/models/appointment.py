"""预约模型：保存归属账号、项目快照和占用区间，以请求编号防止重复创建。"""

from datetime import datetime, timezone

from sqlalchemy import Boolean, CHAR, CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base


OPEN_BOOKING_STATUSES = ("confirmed", "in_service")


# ORM默认值：新增模型未显式填写created_at时，由SQLAlchemy调用此函数生成创建时间。
def utc_now():
    """无参数；返回库内约定的无时区UTC datetime，避免使用服务器本地时钟保存记录。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# 一条记录对应一次预约；创建时确认，店家可以取消并保留历史。
class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint("user_id", "request_id", name="uq_appointment_request"),
        CheckConstraint("start_at < end_at AND end_at <= occupied_until", name="ck_appointment_period"),
        CheckConstraint("price_cent_snapshot >= 0", name="ck_appointment_price"),
        CheckConstraint("status IN ('confirmed', 'in_service', 'completed', 'cancelled', 'no_show')", name="ck_appointment_status"),
        UniqueConstraint("user_id", "check_in_code", name="uq_appointment_user_check_in_code"),
        CheckConstraint(
            "(user_id IS NULL AND check_in_code IS NULL AND request_id IS NULL) OR "
            "(user_id IS NOT NULL AND check_in_code IS NOT NULL AND LENGTH(check_in_code) = 6 AND request_id IS NOT NULL)",
            name="ck_appointment_check_in_code",
        ),
        CheckConstraint("check_in_failed_count BETWEEN 0 AND 5", name="ck_appointment_check_in_failures"),
        Index("ix_appointment_period", "status", "start_at", "occupied_until"),
        Index("ix_appointment_mine", "user_id", "created_at", "id"),
        Index("ix_appointment_check_in_lookup", "check_in_code", "status", "end_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # 外键保证关联对象存在；不级联删除，避免删除账号或项目时丢失预约。
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    service_id: Mapped[int] = mapped_column(ForeignKey("service_item.id", ondelete="RESTRICT"))
    service_name_snapshot: Mapped[str] = mapped_column(String(100))
    price_cent_snapshot: Mapped[int]
    # 新建时复制预约联系电话；允许未来按注销流程清除快照。
    booking_phone_snapshot: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(String(500))
    # 三个时间固定保存当时的服务与缓冲，后续配置变化不追改历史记录。
    start_at: Mapped[datetime] = mapped_column(DateTime)
    end_at: Mapped[datetime] = mapped_column(DateTime)
    occupied_until: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(32), default="confirmed", server_default="confirmed")
    # 签到码按预约保存，失败计数及截止时刻用于核验时的短暂冷却。
    check_in_code: Mapped[str | None] = mapped_column(CHAR(6))
    check_in_failed_count: Mapped[int] = mapped_column(default=0, server_default="0")
    check_in_locked_until: Mapped[datetime | None] = mapped_column(DateTime().with_variant(DATETIME(fsp=6), "mysql"))
    request_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


# 预约变化历史：每类动作最多记一次，保留操作者和当时的时间。
class AppointmentEvent(Base):
    __tablename__ = "appointment_event"
    __table_args__ = (
        UniqueConstraint("appointment_id", "event_type", name="uq_appointment_event_type"),
        CheckConstraint("event_type IN ('store_cancelled', 'customer_notified', 'checked_in', 'completed', 'customer_cancelled', 'rescheduled', 'no_show_marked', 'no_show_corrected')", name="ck_appointment_event_type"),
        CheckConstraint(
            "(event_type IN ('store_cancelled', 'customer_cancelled', 'no_show_corrected') AND reason_text IS NOT NULL AND LENGTH(TRIM(reason_text)) > 0) "
            "OR (event_type IN ('customer_notified', 'checked_in', 'rescheduled', 'no_show_marked') AND reason_text IS NULL) "
            "OR (event_type = 'completed' AND (reason_text IS NULL OR LENGTH(TRIM(reason_text)) > 0))",
            name="ck_appointment_event_reason",
        ),
        CheckConstraint(
            "event_type <> 'customer_cancelled' OR (is_late_cancel IS NOT NULL AND late_cancel_threshold_minutes_snapshot IS NOT NULL AND booking_violation_window_days_snapshot IS NOT NULL AND booking_violation_count_threshold_snapshot IS NOT NULL AND booking_restriction_days_snapshot IS NOT NULL)",
            name="ck_event_cancellation_rule",
        ),
        CheckConstraint(
            "event_type <> 'rescheduled' OR (previous_start_at IS NOT NULL AND new_start_at IS NOT NULL AND previous_start_at <> new_start_at)",
            name="ck_event_reschedule",
        ),
        CheckConstraint(
            "event_type <> 'no_show_corrected' OR (corrected_status IS NOT NULL AND corrected_status IN ('completed', 'cancelled'))",
            name="ck_event_correction",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    appointment_id: Mapped[int] = mapped_column(ForeignKey("appointments.id", ondelete="RESTRICT"))
    event_type: Mapped[str] = mapped_column(String(32))
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime().with_variant(DATETIME(fsp=6), "mysql"))
    reason_text: Mapped[str | None] = mapped_column(String(500))
    # 以下字段只在相应事件中保存，旧历史或其他动作保留NULL。
    is_late_cancel: Mapped[bool | None] = mapped_column(Boolean)
    late_cancel_threshold_minutes_snapshot: Mapped[int | None]
    booking_violation_window_days_snapshot: Mapped[int | None]
    booking_violation_count_threshold_snapshot: Mapped[int | None]
    booking_restriction_days_snapshot: Mapped[int | None]
    previous_start_at: Mapped[datetime | None] = mapped_column(DateTime)
    new_start_at: Mapped[datetime | None] = mapped_column(DateTime)
    reschedule_request_id: Mapped[str | None] = mapped_column(String(36))
    corrected_status: Mapped[str | None] = mapped_column(String(16))

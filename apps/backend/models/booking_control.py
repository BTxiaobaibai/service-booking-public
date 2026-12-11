"""预约限制和暂停模型：保留来源、实际有效区间及管理员处理结果。"""

from datetime import datetime

from sqlalchemy import LargeBinary, CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.mysql import BINARY, DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base


# 两表都以UTC微秒保存动作时间，保证预览、重置和并发边界的比较一致。
utc_datetime = DateTime().with_variant(DATETIME(fsp=6), "mysql")


class BookingRestriction(Base):
    """一条由确切预约事件触发的限制，保留创建时实际使用的计次范围。"""

    __tablename__ = "booking_restriction"
    __table_args__ = (
        UniqueConstraint("source_event_id", name="uq_booking_restriction_source"),
        Index("ix_booking_restriction_user_expiry", "user_id", "expires_at"),
        CheckConstraint("source_type IN ('late_cancel', 'no_show')", name="ck_booking_restriction_source"),
        CheckConstraint("violation_window_start_at < starts_at AND starts_at < expires_at", name="ck_booking_restriction_period"),
        CheckConstraint("booking_violation_count_threshold_snapshot >= 1", name="ck_booking_restriction_threshold"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    source_event_id: Mapped[int] = mapped_column(ForeignKey("appointment_event.id", ondelete="RESTRICT"))
    source_type: Mapped[str] = mapped_column(String(16))
    starts_at: Mapped[datetime] = mapped_column(utc_datetime)
    expires_at: Mapped[datetime] = mapped_column(utc_datetime)
    violation_window_start_at: Mapped[datetime] = mapped_column(utc_datetime)
    booking_violation_count_threshold_snapshot: Mapped[int]
    released_at: Mapped[datetime | None] = mapped_column(utc_datetime)
    released_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    release_reason: Mapped[str | None] = mapped_column(String(500))


class RetainedBookingRestriction(Base):
    """注销后仅存微信身份摘要和原到期时间，无法关联旧账号或预约。"""

    __tablename__ = "retained_booking_restriction"
    __table_args__ = (Index("ix_retained_booking_expiry", "expires_at"),)

    wechat_identity_hmac: Mapped[bytes] = mapped_column(
        LargeBinary(32).with_variant(BINARY(32), "mysql"), primary_key=True,
    )
    expires_at: Mapped[datetime] = mapped_column(utc_datetime)


class StoreClosure(Base):
    """一笔门店暂停，可独立撤销，到点后自然失效。"""

    __tablename__ = "store_closure"
    __table_args__ = (
        UniqueConstraint("created_by_user_id", "request_id", name="uq_store_closure_request"),
        Index("ix_store_closure_period", "revoked_at", "end_at", "start_at"),
        CheckConstraint("closure_mode IN ('duration', 'today', 'custom')", name="ck_store_closure_mode"),
        CheckConstraint("start_at < end_at", name="ck_store_closure_period"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    closure_mode: Mapped[str] = mapped_column(String(16))
    start_at: Mapped[datetime] = mapped_column(utc_datetime)
    end_at: Mapped[datetime] = mapped_column(utc_datetime)
    created_at: Mapped[datetime] = mapped_column(utc_datetime)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    request_id: Mapped[str] = mapped_column(String(36))
    revoked_at: Mapped[datetime | None] = mapped_column(utc_datetime)
    revoked_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

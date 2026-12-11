"""门店模型：保存当前部署实例唯一一份门店信息和营业时间。"""

from datetime import time
from decimal import Decimal

from sqlalchemy import CheckConstraint, Numeric, String, Text, Time
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base


# 基于Base创建模型类，将Python属性映射到门店表字段；定义模型不等于执行建表。
class StoreProfile(Base):
    # 指定实际表名；Mapped声明列的Python类型，mapped_column补充长度、主键等约束。
    __tablename__ = "store_profile"
    # 数据库直接写入也必须遵守：仅一份门店资料，且开门时间早于关门时间。
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_store_single_row"),
        CheckConstraint("open_time < close_time", name="ck_store_open_before_close"),
        # 两项全空有效；显式检查非空，防止SQL把单项为空的表达式当作未知而放行。
        CheckConstraint(
            "(latitude IS NULL AND longitude IS NULL) OR "
            "(latitude IS NOT NULL AND longitude IS NOT NULL "
            "AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)",
            name="ck_store_coordinates",
        ),
        CheckConstraint("booking_min_advance_minutes >= 0", name="ck_store_booking_advance"),
        CheckConstraint("booking_capacity BETWEEN 1 AND 100", name="ck_store_booking_capacity"),
        CheckConstraint("booking_days_ahead BETWEEN 0 AND 30", name="ck_store_booking_days"),
        CheckConstraint("booking_slot_minutes IN (15, 30, 45, 60)", name="ck_store_booking_slot"),
        CheckConstraint("booking_buffer_minutes BETWEEN 0 AND 120 AND booking_buffer_minutes % 15 = 0", name="ck_store_booking_buffer"),
        CheckConstraint("late_cancel_threshold_minutes BETWEEN 0 AND 2147483647", name="ck_store_late_cancel_threshold_minutes"),
        CheckConstraint("booking_violation_window_days BETWEEN 1 AND 36500", name="ck_store_booking_violation_window_days"),
        CheckConstraint("booking_violation_count_threshold BETWEEN 1 AND 2147483647", name="ck_store_booking_violation_count_threshold"),
        CheckConstraint("booking_restriction_days BETWEEN 1 AND 36500", name="ck_store_booking_restriction_days"),
        CheckConstraint("max_reschedules BETWEEN 0 AND 1", name="ck_store_max_reschedules"),
    )

    # 固定id=1，不把顾客账号与门店资料关联，也不扩展多门店。
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    # String限制字符长度，Text保存较长介绍；联系方式用字符串保留区号等格式。
    name: Mapped[str] = mapped_column(String(100))
    introduction: Mapped[str] = mapped_column(Text)
    address: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str] = mapped_column(String(32))
    wechat_contact: Mapped[str] = mapped_column(String(100), default="", server_default="")
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    # Time只保存一天内的时刻，不包含日期；同一天的起止关系由上方约束检查。
    open_time: Mapped[time] = mapped_column(Time)
    close_time: Mapped[time] = mapped_column(Time)
    # 管理员可设置最少提前多少分钟；首次默认120，0表示不要求额外提前等待。
    booking_min_advance_minutes: Mapped[int] = mapped_column(default=120, server_default="120")
    # 当前规则落在门店表；默认值用于首次建记录，修改后以数据库保存值为准。
    booking_capacity: Mapped[int] = mapped_column(default=2, server_default="2")
    booking_days_ahead: Mapped[int] = mapped_column(default=3, server_default="3")
    booking_slot_minutes: Mapped[int] = mapped_column(default=15, server_default="15")
    booking_buffer_minutes: Mapped[int] = mapped_column(default=15, server_default="15")
    late_cancel_threshold_minutes: Mapped[int] = mapped_column(default=120, server_default="120")
    booking_violation_window_days: Mapped[int] = mapped_column(default=30, server_default="30")
    booking_violation_count_threshold: Mapped[int] = mapped_column(default=2, server_default="2")
    booking_restriction_days: Mapped[int] = mapped_column(default=7, server_default="7")
    max_reschedules: Mapped[int] = mapped_column(default=1, server_default="1")

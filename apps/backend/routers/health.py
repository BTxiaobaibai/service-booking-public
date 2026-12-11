"""运行检查路由：检查API存活和数据库就绪，只读检查，不创建或修改业务数据。"""

from fastapi import APIRouter, Depends
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from config.app_config import APP_ENV
from db.connection import get_db
from models.appointment import Appointment, AppointmentEvent
from models.booking_control import BookingRestriction, RetainedBookingRestriction, StoreClosure
from models.category import ServiceCategory
from models.service import ServiceItem
from models.store import StoreProfile
from models.user import User
from models.media import MediaAsset, MediaUsage


router = APIRouter(tags=["运行检查"])


# 检查进程存活：用于两端启动页检测连接，只返回服务状态，不验证数据库。
# 使用场景：两端启动页检测API连接、运维存活探测；不代表数据库或完整业务可用。
@router.get("/health", summary="检查API进程存活", description="使用场景：两端启动页检测API连接、运维存活探测；不代表数据库或完整业务可用。")
def health() -> dict[str, str]:
    """返回服务基本状态，供前端检查是否连接成功。"""
    return {
        "status": "ok",
        "service": "service-booking-api",
        "version": "0.1.2",
        "environment": APP_ENV,
    }


# 检查数据库就绪：用于启动验收，验证连接、十一张表及当前必要字段。
# 使用场景：本地启动验收及后续部署就绪探测；检查数据库和表结构，不代表微信联调或业务验收通过。
@router.get("/ready", summary="检查数据库就绪", description="使用场景：本地启动验收及后续部署就绪探测；检查数据库和表结构，不代表微信联调或业务验收通过。")
async def ready(db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    """同时检查连接和当前十一张表；不检查是否已有门店、项目或初始化管理员。"""
    # Depends(get_db)让FastAPI提供数据库会话；await等待查询完成。
    # 1. 执行最简单的SQL，确认数据库能够连接并执行查询。
    await db.execute(text("SELECT 1"))

    # 2. 检查门店表：先构造查询，再执行；limit(1)表示最多读取一条记录。
    store_query = select(
        StoreProfile.id, StoreProfile.wechat_contact, StoreProfile.latitude, StoreProfile.longitude,
        StoreProfile.booking_min_advance_minutes,
        StoreProfile.booking_capacity, StoreProfile.booking_days_ahead,
        StoreProfile.booking_slot_minutes, StoreProfile.booking_buffer_minutes,
        StoreProfile.late_cancel_threshold_minutes, StoreProfile.booking_violation_window_days,
        StoreProfile.booking_violation_count_threshold, StoreProfile.booking_restriction_days, StoreProfile.max_reschedules,
    ).limit(1)
    await db.execute(store_query)

    # 3. 检查服务项目表，空表也能通过，不要求提前插入数据。
    service_query = select(ServiceItem.id, ServiceItem.category_id).limit(1)
    await db.execute(service_query)
    await db.execute(select(ServiceCategory).limit(1))

    # 4. 检查账号安全、微信身份和联系电话列；漏升级时在就绪检查中报错。
    user_query = select(
        User.id,
        # 新身份列也属于当前结构；所有部署使用同一套当前结构。
        User.wechat_appid, User.wechat_openid, User.wechat_unionid,
        User.booking_phone, User.display_name,
        User.must_change_password,
        User.token_version,
        User.login_failed_count,
        User.login_window_started_at,
        User.login_locked_until,
        User.booking_violation_reset_at,
    )
    user_query = user_query.limit(1)
    await db.execute(user_query)

    # 5. 预约主表和操作历史都属于数据库就绪条件。
    await db.execute(select(Appointment).limit(1))
    await db.execute(select(AppointmentEvent).limit(1))
    await db.execute(select(BookingRestriction).limit(1))
    await db.execute(select(RetainedBookingRestriction).limit(1))
    await db.execute(select(StoreClosure).limit(1))

    # 图片表为空也应通过；这里只检查结构，不访问OSS或要求已配置云服务。
    await db.execute(select(MediaAsset).limit(1))
    await db.execute(select(MediaUsage).limit(1))

    # 所有查询成功才返回ok；整个过程不建表、不写入数据。
    return {"status": "ok", "database": "ok"}

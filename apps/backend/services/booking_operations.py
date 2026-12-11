"""门店运营：工作台、暂停接单及预约限制维护。"""

from datetime import datetime, time, timedelta

import audit
from crud import appointment as booking_crud
from crud import booking_control as crud
from crud import user as user_crud
from error_codes import BusinessError, ErrorCode
from models.booking_control import StoreClosure
from schemas.booking_control import (
    ActiveRestrictionRead, BookingWorkbenchRead, ClosureRead, RestrictionListRead, ViolationResetRead,
)
from schemas.response import PageData
from schemas.wechat_profile import mask_phone
from services import booking, booking_restrictions
from services.booking_management import lock_staff_scope


# 当前接单状态决定页面提示，区间用UTC校验，营业时刻仍取门店本地时间。
def online_booking_state(store, now, closures):
    if not store.open_time <= now.time() < store.close_time:
        return "outside_business_hours"
    now_utc = booking.to_utc(now)
    if any(closure.start_at <= now_utc < closure.end_at for closure in closures):
        return "paused"
    return "open"


# 今日工作台读当前状态和未来暂停，并统计所有日期的待处理预约。
async def workbench(db):
    store = await booking_crud.get_store(db)
    if store is None:
        raise BusinessError(ErrorCode.STORE_NOT_CONFIGURED)
    now = booking.now_in_store()
    day = now.date()
    start = datetime.combine(day, time.min, tzinfo=booking.BOOKING_ZONE)
    now_utc = booking.to_utc(now)
    counts, pending_notification, pending_action = await booking_crud.count_workbench_bookings(
        db, booking.to_utc(start), booking.to_utc(start + timedelta(days=1)), now_utc,
    )
    closures = await crud.list_closures(db, now_utc)
    return BookingWorkbenchRead(
        date=day, online_booking_state=online_booking_state(store, now, closures),
        confirmed_count=counts.get("confirmed", 0), in_service_count=counts.get("in_service", 0),
        completed_count=counts.get("completed", 0), cancelled_count=counts.get("cancelled", 0),
        no_show_count=counts.get("no_show", 0), pending_notification_count=pending_notification,
        pending_action_count=pending_action,
        booking_closures=[ClosureRead.model_validate(row) for row in closures],
    )


# 把三种暂停输入转换成实际UTC区间；固定时长按真实经过分钟计算。
def closure_interval(data, now):
    now_utc = booking.to_utc(now)
    if data.closure_mode == "duration":
        return now_utc, now_utc + timedelta(minutes=data.duration_minutes)
    if data.closure_mode == "today":
        midnight = datetime.combine(now.date() + timedelta(days=1), time.min, tzinfo=booking.BOOKING_ZONE)
        return now_utc, booking.to_utc(midnight)
    start, end = booking.to_utc(data.start_at), booking.to_utc(data.end_at)
    if start < now_utc or end <= start:
        raise BusinessError(ErrorCode.BOOKING_CLOSURE_PERIOD_INVALID)
    return start, end


# 重试以原输入辨认：相对暂停沿用原起止，自定义比较UTC时刻。
def same_closure_request(row, data):
    if row.closure_mode != data.closure_mode:
        return False
    if row.closure_mode == "duration":
        return row.end_at - row.start_at == timedelta(minutes=data.duration_minutes)
    if row.closure_mode == "custom":
        return row.start_at == booking.to_utc(data.start_at) and row.end_at == booking.to_utc(data.end_at)
    return True


# 运营提交暂停：同一门店锁让暂停和预约创建按顺序生效。
async def create_closure(db, actor_id, token_version, audience, data):
    try:
        await lock_staff_scope(db, actor_id, token_version, audience)
        request_id = str(data.request_id)
        previous = await crud.find_closure_request(db, actor_id, request_id)
        if previous is not None:
            if not same_closure_request(previous, data):
                raise BusinessError(ErrorCode.BOOKING_CLOSURE_REQUEST_CONFLICT)
            await db.commit()
            return previous
        now = booking.now_in_store()
        start, end = closure_interval(data, now)
        row = StoreClosure(
            closure_mode=data.closure_mode, start_at=start, end_at=end, created_at=booking.to_utc(now),
            created_by_user_id=actor_id, request_id=request_id,
        )
        db.add(row)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    audit.record("booking_closure_created", actor_id, row.id, "success")
    return row


# 运营撤销具体暂停：其他区间照常生效，重复撤销返回首次结果。
async def revoke_closure(db, actor_id, token_version, audience, closure_id):
    try:
        await lock_staff_scope(db, actor_id, token_version, audience)
        row = await crud.get_closure_for_update(db, closure_id)
        if row is None:
            raise BusinessError(ErrorCode.BOOKING_CLOSURE_NOT_FOUND)
        now = booking.to_utc(booking.now_in_store())
        changed = row.revoked_at is None and row.end_at > now
        if changed:
            row.revoked_at = now
            row.revoked_by_user_id = actor_id
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    if changed:
        audit.record("booking_closure_revoked", actor_id, closure_id, "success")
    return row


# 管理员查看当前限制和计次：到期条目仍在历史中，本入口只显示现行结果。
async def list_customer_restrictions(db, user_id):
    user = await user_crud.get_user(db, user_id)
    if user is None:
        raise BusinessError(ErrorCode.USER_NOT_FOUND)
    store = await booking_crud.get_store(db)
    if store is None:
        raise BusinessError(ErrorCode.STORE_NOT_CONFIGURED)
    now = booking.to_utc(booking.now_in_store())
    restriction = await crud.active_restriction(db, user_id, now)
    window_start = booking_restrictions.violation_window_start(store, user, now)
    count = await crud.count_violations(db, user_id, window_start, now)
    items = [await booking_restrictions.restriction_view(db, restriction)] if restriction is not None else []
    return RestrictionListRead(items=items, booking_violation_count_in_window=count)


# 只列未注销账号的有效限制，手机号在输出前脱敏。
async def list_active_restrictions(db, offset, limit, keyword):
    now = booking.to_utc(booking.now_in_store())
    rows, total = await crud.list_active_restrictions(db, now, offset, limit, keyword)
    return PageData[ActiveRestrictionRead](
        total=total, offset=offset, limit=limit,
        items=[
            ActiveRestrictionRead(
                id=row.id, user_id=row.user_id, display_name=row.display_name,
                booking_phone_masked=mask_phone(row.booking_phone), source_type=row.source_type,
                expires_at=row.expires_at,
            )
            for row in rows
        ],
    )


# 门店只解除指定限制：保留违规计次，之后的新违规仍可触发。
async def release_restriction(db, actor_id, token_version, audience, restriction_id, reason):
    try:
        await lock_staff_scope(db, actor_id, token_version, audience)
        row = await crud.get_restriction(db, restriction_id, for_update=True)
        if row is None:
            raise BusinessError(ErrorCode.BOOKING_RESTRICTION_NOT_FOUND)
        now = booking.to_utc(booking.now_in_store())
        changed = row.released_at is None and row.starts_at <= now < row.expires_at
        if changed:
            booking_restrictions.release(row, actor_id, now, reason)
        result = await booking_restrictions.restriction_view(db, row, for_update=True)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    if changed:
        audit.record("booking_restriction_released", actor_id, row.user_id, "success")
    return result


# 管理员重置整个账号：切换计次起点并解除当前限制，保留原预约事件。
async def reset_customer_violations(db, actor_id, token_version, audience, user_id, reason):
    try:
        _, user = await lock_staff_scope(
            db, actor_id, token_version, audience, customer_id=user_id, admin_only=True,
        )
        if user is None:
            raise BusinessError(ErrorCode.USER_NOT_FOUND)
        now = booking.to_utc(booking.now_in_store())
        user.booking_violation_reset_at = now
        row = await crud.active_restriction(db, user_id, now, for_update=True)
        if row is not None:
            booking_restrictions.release(row, actor_id, now, reason)
        result = ViolationResetRead(
            booking_violation_reset_at=now, released_restriction_id=row.id if row is not None else None,
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    audit.record("booking_violations_reset", actor_id, user_id, "success")
    return result

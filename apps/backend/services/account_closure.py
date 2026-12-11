"""微信顾客注销：重验本人身份，事务内清理个人数据并保留必要经营历史。"""

from datetime import timedelta

from sqlalchemy import case, delete, select, update

import audit
from crud import appointment, user as user_crud
from crud.booking_control import active_restriction
from error_codes import BusinessError, ErrorCode
from integrations import wechat
from models.appointment import OPEN_BOOKING_STATUSES, Appointment, AppointmentEvent
from models.booking_control import BookingRestriction
from services import booking, media, retained_restrictions
from services.auth import check_account_state
from services.wechat_auth import check_wechat_binding


# 服务结束满7天仍未结单，允许顾客自行注销；在提交时按服务结束时间判断。
UNRESOLVED_BOOKING_GRACE = timedelta(days=7)
CLEARED_EVENT_REASON = "账号已注销，原说明已清理。"
REASON_REQUIRED_EVENTS = ("store_cancelled", "customer_cancelled", "no_show_corrected")


# 删除历史中的个人副本；先清事件，再解除预约归属，不能删掉经营状态和快照。
async def anonymize_bookings(db, user_id):
    owned_bookings = select(Appointment.id).where(Appointment.user_id == user_id)
    await db.execute(update(AppointmentEvent).where(
        AppointmentEvent.appointment_id.in_(owned_bookings),
    ).values(
        reason_text=case((AppointmentEvent.event_type.in_(REASON_REQUIRED_EVENTS), CLEARED_EVENT_REASON)),
        reschedule_request_id=None,
    ).execution_options(synchronize_session=False))
    await db.execute(update(Appointment).where(Appointment.user_id == user_id).values(
        user_id=None, booking_phone_snapshot=None, note=None, check_in_code=None,
        request_id=None, check_in_failed_count=0, check_in_locked_until=None,
    ))


# 检查顾客身份及未结预约，预检只读，最终注销在事务内锁定命中的预约。
async def check_eligibility(db, user, now, *, for_update=False):
    if user.role != "customer" or user.username is not None or user.password_hash is not None:
        raise BusinessError(ErrorCode.ACCOUNT_CLOSURE_STAFF_PROTECTED)
    blocker = select(Appointment.id).where(
        Appointment.user_id == user.id, Appointment.status.in_(OPEN_BOOKING_STATUSES),
        Appointment.end_at > now - UNRESOLVED_BOOKING_GRACE,
    ).limit(1)
    if for_update:
        blocker = blocker.with_for_update()
    if await db.scalar(blocker) is not None:
        raise BusinessError(ErrorCode.ACCOUNT_CLOSURE_BOOKINGS_OPEN)


# 从确认请求换码核验本人；锁内与下单、改约和门店处理共用顺序，由数据库一次提交。
async def close_account(db, user_id, token_version, code):
    appid, openid, _ = await wechat.exchange_code(code)
    try:
        await appointment.get_store(db, for_update=True)
        user = (await user_crud.lock_users(db, [user_id])).get(user_id)
        check_account_state(user, token_version)
        check_wechat_binding(user)
        if user.wechat_appid != appid or user.wechat_openid != openid:
            raise BusinessError(ErrorCode.ACCOUNT_CLOSURE_IDENTITY_MISMATCH)
        now = booking.to_utc(booking.now_in_store())
        await check_eligibility(db, user, now, for_update=True)

        restriction = await active_restriction(db, user_id, now, for_update=True)
        if restriction is not None:
            await retained_restrictions.retain(db, appid, openid, restriction.expires_at)
        await db.execute(delete(BookingRestriction).where(BookingRestriction.user_id == user_id))
        await anonymize_bookings(db, user_id)
        cleanup_ids = await media.detach_deleted_user(db, user_id, now)
        await db.delete(user)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    audit.record("account_closure", None, None, "success")
    return cleanup_ids

"""预约管理业务：复用门店行锁，处理取消、告知、签到和完成。"""

from datetime import timedelta, timezone
from math import ceil
from secrets import compare_digest

from sqlalchemy.ext.asyncio import AsyncSession

import audit
from crud import appointment as crud
from crud import booking_control as control_crud
from crud import user as user_crud
from error_codes import BusinessError, ErrorCode
from models.appointment import OPEN_BOOKING_STATUSES, AppointmentEvent
from schemas.appointment import AdminBookingDetailRead, BookingCheckInCandidateRead, BookingEventRead
from security import AUDIENCE, WECHAT_AUDIENCE
from services import booking, booking_restrictions
from services.customer_booking import CORRECTED_CANCELLATION_TEXT
from services.auth import check_account_state
from services.wechat_auth import check_wechat_binding


CHECK_IN_FAILURE_LIMIT = 5
CHECK_IN_COOLDOWN_SECONDS = 60
CHECK_IN_LOOKUP_REQUEST_LIMIT = 20
CHECK_IN_LOOKUP_WINDOW_SECONDS = 60


# 核对预约管理人员：后台与微信端共享同一角色，写操作等锁后再次校验。
def check_booking_staff(user, token_version: int, audience: str):
    check_account_state(user, token_version)
    if audience == WECHAT_AUDIENCE:
        check_wechat_binding(user)
    if user.role not in {"admin", "operator"}:
        raise BusinessError(ErrorCode.BACKEND_ACCESS_DENIED)
    if audience == AUDIENCE and user.must_change_password:
        raise BusinessError(ErrorCode.PASSWORD_CHANGE_REQUIRED)


# 组装后台详情：完整号码取预约快照，每种操作从已保存事件得出。
def booking_admin_detail(appointment, events, *, triggered=False):
    detail = AdminBookingDetailRead.model_validate(appointment)
    detail.triggered_booking_restriction = triggered
    if appointment.user_id is None and appointment.status in OPEN_BOOKING_STATUSES:
        detail.status = "closed_unverified"
    cancelled = next((event for event in events if event.event_type == "store_cancelled"), None)
    if cancelled is not None:
        detail.cancellation_reason = cancelled.reason_text
        notified = any(event.event_type == "customer_notified" for event in events)
        if notified:
            detail.customer_notification_status = "notified"
        elif appointment.user_id is not None:
            detail.customer_notification_status = "pending"
    customer_cancelled = next((event for event in events if event.event_type == "customer_cancelled"), None)
    if customer_cancelled is not None:
        detail.cancellation_reason = customer_cancelled.reason_text
        detail.is_late_cancel = customer_cancelled.is_late_cancel
    correction = next((event for event in events if event.event_type == "no_show_corrected"), None)
    if correction is not None and correction.corrected_status == "cancelled":
        detail.cancellation_reason = CORRECTED_CANCELLATION_TEXT
    completed = next((event for event in events if event.event_type == "completed"), None)
    if completed is not None:
        detail.completion_note = completed.reason_text
    detail.status_history = [BookingEventRead(event_type="submitted", occurred_at=appointment.created_at)]
    for event in events:
        item = BookingEventRead.model_validate(event)
        if event.event_type == "no_show_corrected":
            item.correction_reason = event.reason_text
        detail.status_history.append(item)
    return detail


# 写操作共用鉴权：先锁门店，再按编号顺序锁操作者和需要读的新鲜账号。
async def lock_staff_scope(db, actor_id, token_version, audience, *, store=None, customer_id=None, admin_only=False):
    if store is None:
        store = await crud.get_store(db, for_update=True)
    if store is None:
        raise BusinessError(ErrorCode.STORE_NOT_CONFIGURED)
    ids = [actor_id] if customer_id is None else [actor_id, customer_id]
    users = await user_crud.lock_users(db, ids)
    actor = users.get(actor_id)
    check_booking_staff(actor, token_version, audience)
    if admin_only and actor.role != "admin":
        raise BusinessError(ErrorCode.ADMIN_REQUIRED)
    return store, users.get(customer_id)


# 锁内取得最新预约：固定顺序为门店、账号、预约，所有管理动作重验身份。
async def lock_booking_for_staff(db, booking_id, actor_id, token_version, audience, *,
                                include_customer=False):
    store = await crud.get_store(db, for_update=True)
    if store is None:
        raise BusinessError(ErrorCode.STORE_NOT_CONFIGURED)
    # 只读取不可变的顾客编号，帮助按顺序锁账号；状态一律以后面的锁定读为准。
    hint = await crud.get_booking(db, booking_id) if include_customer else None
    customer_id = hint.user_id if hint is not None else None
    _, customer = await lock_staff_scope(
        db, actor_id, token_version, audience, store=store, customer_id=customer_id,
    )
    appointment = await crud.get_booking(db, booking_id, for_update=True)
    if appointment is None:
        raise BusinessError(ErrorCode.BOOKING_NOT_FOUND)
    if appointment.user_id is None:
        raise BusinessError(ErrorCode.BOOKING_STATE_CONFLICT)
    return store, appointment, customer


# 新增签到或完成历史：事件与预约主表由调用者一次提交。
async def add_progress_event(db, appointment, actor_id: int, event_type: str, occurred_at, *, reason_text=None):
    events = await crud.list_booking_events(db, appointment.id, for_update=True)
    event = AppointmentEvent(
        appointment_id=appointment.id, actor_user_id=actor_id,
        event_type=event_type, occurred_at=occurred_at, reason_text=reason_text,
    )
    db.add(event)
    events.append(event)
    return booking_admin_detail(appointment, events)


# 门店取消或补记已通知：在同一事务内重读状态、写入事件并返回详情。
async def save_store_cancellation(db, booking_id: int, actor_id: int, token_version: int, audience: str, data):
    audit_action = None
    try:
        _, appointment, _ = await lock_booking_for_staff(db, booking_id, actor_id, token_version, audience)
        events = await crud.list_booking_events(db, booking_id, for_update=True)
        cancellation = next((event for event in events if event.event_type == "store_cancelled"), None)
        already_notified = any(event.event_type == "customer_notified" for event in events)
        now = booking.to_utc(booking.now_in_store())

        if data.cancellation_reason is None:
            # 省略原因表示只补记已通知，原取消时间、原因和状态保留。
            if appointment.status != "cancelled" or cancellation is None:
                raise BusinessError(ErrorCode.BOOKING_STATE_CONFLICT)
            if not already_notified:
                notified = AppointmentEvent(
                    appointment_id=booking_id, actor_user_id=actor_id, occurred_at=now, event_type="customer_notified",
                )
                db.add(notified)
                events.append(notified)
                audit_action = "booking_customer_notified"
        elif cancellation is not None:
            # 同一原因的完整表单可安全重试；实际告知结果以已经落库的事件为准。
            if data.cancellation_reason != cancellation.reason_text:
                raise BusinessError(ErrorCode.BOOKING_STATE_CONFLICT)
        else:
            if appointment.status != "confirmed":
                raise BusinessError(ErrorCode.BOOKING_STATE_CONFLICT)
            if now >= appointment.start_at:
                raise BusinessError(ErrorCode.BOOKING_CANCELLATION_TOO_LATE)

            appointment.status = "cancelled"
            cancellation = AppointmentEvent(
                appointment_id=booking_id, actor_user_id=actor_id, occurred_at=now,
                event_type="store_cancelled", reason_text=data.cancellation_reason,
            )
            db.add(cancellation)
            events.append(cancellation)
            if data.customer_notification_status == "notified":
                notified = AppointmentEvent(
                    appointment_id=booking_id, actor_user_id=actor_id, occurred_at=now, event_type="customer_notified",
                )
                db.add(notified)
                events.append(notified)
            audit_action = "booking_store_cancelled"

        detail = booking_admin_detail(appointment, events)
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    if audit_action is not None:
        audit.record(audit_action, actor_id, appointment.user_id, "success")
    return detail

# 处理当前预约的签到码：错误次数与冷却存入预约，不在失败时写状态或历史。
def verify_check_in_code(appointment, code: str, now):
    locked_until = appointment.check_in_locked_until
    if locked_until is not None:
        if now < locked_until:
            seconds = ceil((locked_until - now).total_seconds())
            return BusinessError(ErrorCode.BOOKING_CHECK_IN_THROTTLED, headers={"Retry-After": str(seconds)})
        appointment.check_in_failed_count = 0
        appointment.check_in_locked_until = None

    if compare_digest(appointment.check_in_code, code):
        appointment.check_in_failed_count = 0
        return None

    appointment.check_in_failed_count += 1
    if appointment.check_in_failed_count == CHECK_IN_FAILURE_LIMIT:
        appointment.check_in_locked_until = now + timedelta(seconds=CHECK_IN_COOLDOWN_SECONDS)
        return BusinessError(
            ErrorCode.BOOKING_CHECK_IN_THROTTLED, headers={"Retry-After": str(CHECK_IN_COOLDOWN_SECONDS)},
        )
    return BusinessError(ErrorCode.BOOKING_CHECK_IN_CODE_INVALID)


# 快捷查码按账号锁内计次；提交额度后读取所有仍可签到的候选。
async def lookup_check_in_candidates(db, actor_id, token_version, audience, code):
    try:
        actor = (await user_crud.lock_users(db, [actor_id])).get(actor_id)
        check_booking_staff(actor, token_version, audience)
        now = booking.to_utc(booking.now_in_store())
        window_start = actor.check_in_lookup_window_started_at
        window = timedelta(seconds=CHECK_IN_LOOKUP_WINDOW_SECONDS)
        if window_start is None or now >= window_start + window:
            actor.check_in_lookup_window_started_at = now
            actor.check_in_lookup_request_count = 0
        elif actor.check_in_lookup_request_count >= CHECK_IN_LOOKUP_REQUEST_LIMIT:
            remaining = ceil((window_start + window - now).total_seconds())
            raise BusinessError(ErrorCode.BOOKING_CHECK_IN_THROTTLED, headers={"Retry-After": str(remaining)})
        actor.check_in_lookup_request_count += 1
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    rows = await crud.list_check_in_candidates(db, code, now)
    candidates = []
    for row in rows:
        last_four = (row.booking_phone_snapshot or "")[-4:]
        candidates.append(BookingCheckInCandidateRead(
            id=row.id, service_name_snapshot=row.service_name_snapshot, start_at=row.start_at, end_at=row.end_at,
            booking_phone_snapshot_last_four=last_four if len(last_four) == 4 and last_four.isascii() and last_four.isdecimal() else None,
        ))
    return candidates


# 登记签到：首次签到限门店当地预约当天，正确码重试只返回原签到状态。
async def check_in_booking(db: AsyncSession, booking_id: int, actor_id: int, token_version: int, audience: str,
                           code: str, expected_start_at=None):
    try:
        _, appointment, _ = await lock_booking_for_staff(db, booking_id, actor_id, token_version, audience)
        if expected_start_at is not None and appointment.start_at != booking.to_utc(expected_start_at):
            raise BusinessError(ErrorCode.BOOKING_STATE_CONFLICT, context="check_in_start_changed")
        if appointment.status == "in_service" and compare_digest(appointment.check_in_code, code):
            events = await crud.list_booking_events(db, booking_id, for_update=True)
            detail = booking_admin_detail(appointment, events)
            await db.commit()
            return detail
        if appointment.status != "confirmed":
            raise BusinessError(ErrorCode.BOOKING_STATE_CONFLICT)

        store_now = booking.now_in_store()
        now = booking.to_utc(store_now)
        if now >= appointment.end_at:
            raise BusinessError(ErrorCode.BOOKING_CHECK_IN_CLOSED)
        # MySQL 的预约起点以 UTC 保存，转换到门店时区后再比较日期。
        booking_day = appointment.start_at.replace(tzinfo=timezone.utc).astimezone(booking.BOOKING_ZONE).date()
        if booking_day != store_now.date():
            raise BusinessError(ErrorCode.BOOKING_CHECK_IN_NOT_TODAY)
        failure = verify_check_in_code(appointment, code, now)
        if failure is None:
            appointment.status = "in_service"
            detail = await add_progress_event(db, appointment, actor_id, "checked_in", now)
        # 错误计数也提交；业务异常在下方返回，避免回滚刚保存的冷却记录。
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    if failure is not None:
        raise failure
    audit.record("booking_checked_in", actor_id, appointment.user_id, "success")
    return detail


# 完成服务：正常已签到直接完成，漏签到由运营填写备注；原完成历史保持唯一。
async def complete_booking(db: AsyncSession, booking_id: int, actor_id: int, token_version: int, audience: str,
                           completion_note: str | None):
    try:
        _, appointment, _ = await lock_booking_for_staff(db, booking_id, actor_id, token_version, audience)
        if appointment.status == "completed":
            events = await crud.list_booking_events(db, booking_id, for_update=True)
            triggered = await control_crud.has_triggered_restriction(db, booking_id, for_update=True)
            detail = booking_admin_detail(appointment, events, triggered=triggered)
            await db.commit()
            return detail
        if appointment.status not in {"confirmed", "in_service"}:
            raise BusinessError(ErrorCode.BOOKING_STATE_CONFLICT)

        now = booking.to_utc(booking.now_in_store())
        if now < appointment.start_at:
            raise BusinessError(ErrorCode.BOOKING_COMPLETION_TOO_EARLY)
        if appointment.status == "confirmed" and not completion_note:
            raise BusinessError(ErrorCode.BOOKING_COMPLETION_NOTE_REQUIRED)
        reason = completion_note if appointment.status == "confirmed" else None
        appointment.status = "completed"
        detail = await add_progress_event(db, appointment, actor_id, "completed", now, reason_text=reason)
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    audit.record("booking_completed", actor_id, appointment.user_id, "success")
    return detail


# 运营确认爽约：以服务结束为界，锁内保存一次爽约并决定是否触发限制。
async def mark_no_show(db, booking_id, actor_id, token_version, audience):
    try:
        store, appointment, customer = await lock_booking_for_staff(
            db, booking_id, actor_id, token_version, audience, include_customer=True,
        )
        events = await crud.list_booking_events(db, booking_id, for_update=True)
        if appointment.status == "no_show":
            triggered = await control_crud.has_triggered_restriction(db, booking_id, for_update=True)
            detail = booking_admin_detail(appointment, events, triggered=triggered)
            await db.commit()
            return detail
        if appointment.status != "confirmed":
            raise BusinessError(ErrorCode.BOOKING_STATE_CONFLICT)
        now = booking.to_utc(booking.now_in_store())
        if now < appointment.end_at:
            raise BusinessError(ErrorCode.BOOKING_NO_SHOW_TOO_EARLY)

        if customer is None:
            raise BusinessError(ErrorCode.BOOKING_NOT_FOUND)
        window_start = booking_restrictions.violation_window_start(store, customer, now)
        count = await control_crud.count_violations(db, customer.id, window_start, now, for_update=True)
        days = await booking_restrictions.prospective_restriction_days(
            db, store, customer.id, now, window_start, count, for_update=True,
        )
        appointment.status = "no_show"
        event = AppointmentEvent(
            appointment_id=booking_id, actor_user_id=actor_id, event_type="no_show_marked", occurred_at=now,
        )
        db.add(event)
        events.append(event)
        triggered = await booking_restrictions.add_restriction(
            db, store, customer.id, event, "no_show", window_start, days,
        )
        detail = booking_admin_detail(appointment, events, triggered=triggered)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    audit.record("booking_no_show_marked", actor_id, appointment.user_id, "success")
    return detail


# 门店更正误标：原爽约事件留作历史，按限制原窗口重算有效违规。
async def correct_no_show(db, booking_id, actor_id, token_version, audience, data):
    try:
        _, appointment, _ = await lock_booking_for_staff(
            db, booking_id, actor_id, token_version, audience,
        )
        events = await crud.list_booking_events(db, booking_id, for_update=True)
        previous = next((event for event in events if event.event_type == "no_show_corrected"), None)
        if previous is not None:
            if previous.corrected_status != data.corrected_status or previous.reason_text != data.reason:
                raise BusinessError(ErrorCode.BOOKING_STATE_CONFLICT)
        else:
            if appointment.status != "no_show":
                raise BusinessError(ErrorCode.BOOKING_STATE_CONFLICT)
            now = booking.to_utc(booking.now_in_store())
            appointment.status = data.corrected_status
            event = AppointmentEvent(
                appointment_id=booking_id, actor_user_id=actor_id, occurred_at=now,
                event_type="no_show_corrected", corrected_status=data.corrected_status, reason_text=data.reason,
            )
            db.add(event)
            events.append(event)
            await booking_restrictions.recheck_after_correction(db, appointment.user_id, actor_id, now, data.reason)
        triggered = await control_crud.has_triggered_restriction(db, booking_id, for_update=True)
        detail = booking_admin_detail(appointment, events, triggered=triggered)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    if previous is None:
        audit.record("booking_no_show_corrected", actor_id, appointment.user_id, "success")
    return detail

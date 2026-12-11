"""顾客预约查询和变更：组装本人列表与详情，处理取消和一次改约。"""

from datetime import datetime, timedelta

import audit
from crud import appointment as crud
from crud import booking_control as control_crud
from crud import user as user_crud
from error_codes import BusinessError, ErrorCode
from models.appointment import AppointmentEvent
from schemas.appointment import AppointmentDetailRead, AppointmentListItem, BookingCancelPreview, StoreCancellationNotice
from services import booking, booking_restrictions, media
from services.auth import check_account_state
from services.wechat_auth import check_wechat_binding


CANCELLATION_REASONS = {
    "unexpected_event": "临时有事",
    "plan_changed": "计划变化",
    "wrong_time_or_service": "选错时间或项目",
    "other": "其他",
}
CORRECTED_CANCELLATION_TEXT = "经门店核实，预约已取消。"
STORE_CANCELLATION_NOTICE_WINDOW = timedelta(days=7)


# 查询唯一门店：取消和改约读取同一套规则，写事务使用门店行锁。
async def require_store(db, *, for_update=False):
    store = await crud.get_store(db, for_update=for_update)
    if store is None:
        raise BusinessError(ErrorCode.STORE_NOT_CONFIGURED)
    return store


# 本人预约读取：查不到与不属于当前顾客统一返回404。
async def require_owner_booking(db, user_id, booking_id, *, for_update=False):
    appointment = await crud.get_mine(db, user_id, booking_id, for_update=for_update)
    if appointment is None:
        raise BusinessError(ErrorCode.BOOKING_NOT_FOUND)
    return appointment


# 写事务锁定门店、账号、本人预约，再依据最新身份和预约状态决定能否操作。
async def lock_customer_booking(db, user_id, token_version, booking_id):
    store = await require_store(db, for_update=True)
    user = (await user_crud.lock_users(db, [user_id])).get(user_id)
    check_account_state(user, token_version)
    check_wechat_binding(user)
    appointment = await require_owner_booking(db, user_id, booking_id, for_update=True)
    return store, user, appointment


# 查询本人列表：先取这一页记录，再批量查它们当前可见的项目封面。
async def list_customer_bookings(
    db, user_id, offset, limit, *, statuses=None, upcoming=False, sort_by_cancellation=False,
):
    # 以门店当前时刻转换成存储用 UTC，结束时间相等时也从近期查询中排除。
    ends_after = booking.to_utc(booking.now_in_store()) if upcoming else None
    records, total = await crud.list_mine(
        db, user_id, offset, limit, statuses=statuses,
        ends_after=ends_after, sort_by_cancellation=sort_by_cancellation,
    )
    service_ids = list(dict.fromkeys(record.service_id for record in records))
    try:
        covers = await media.usage_views(db, "service_id", service_ids, public_only=True, usage_locations={"cover"})
    except BusinessError as error:
        if error.code not in {ErrorCode.OSS_NOT_CONFIGURED, ErrorCode.OSS_UNAVAILABLE}:
            raise
        # 已有预约仍可正常查询，OSS签名故障时本页以占位图展示。
        covers = {}
    items = []
    for record in records:
        item = AppointmentListItem.model_validate(record)
        cover = next(iter(covers.get(record.service_id, [])), None)
        item.service_cover = cover.display_image if cover is not None else None
        items.append(item)
    return items, total


# 以服务端时钟查最近七天的门店取消，顾客只读取本人预约。
async def recent_store_cancellation_notices(db, user_id):
    now = booking.to_utc(booking.now_in_store())
    rows = await crud.list_recent_store_cancellations(db, user_id, now - STORE_CANCELLATION_NOTICE_WINDOW, now)
    return [StoreCancellationNotice.model_validate(row) for row in rows]


# 组装本人详情：筛出有效签到码、公开取消来源和原因以及本单历史时间。
async def customer_booking_detail(db, appointment, *, for_update=False):
    detail = AppointmentDetailRead.model_validate(appointment)
    now = booking.to_utc(booking.now_in_store())
    if appointment.status != "confirmed" or now >= appointment.end_at:
        detail.check_in_code = None
    events = await crud.list_booking_events(db, appointment.id, for_update=for_update)
    for event in events:
        if event.event_type == "rescheduled":
            detail.previous_start_at = event.previous_start_at
        elif event.event_type == "no_show_marked" and appointment.status == "no_show":
            detail.no_show_marked_at = event.occurred_at
        elif appointment.status == "cancelled":
            if event.event_type == "customer_cancelled":
                detail.cancellation_reason = event.reason_text
                detail.is_late_cancel = event.is_late_cancel
            elif event.event_type == "store_cancelled":
                detail.cancelled_by_store = True
                detail.cancellation_reason = event.reason_text
            elif event.event_type == "no_show_corrected":
                detail.cancellation_reason = CORRECTED_CANCELLATION_TEXT
    if appointment.status in {"cancelled", "no_show", "completed"}:
        detail.triggered_booking_restriction = await control_crud.has_triggered_restriction(
            db, appointment.id, for_update=for_update,
        )
    return detail


# 判断距原预约是否不足门店阈值，恰好达到阈值仍算正常。
def is_late(store, appointment, now):
    return appointment.start_at - now < timedelta(minutes=store.late_cancel_threshold_minutes)


# 取消预览和提交共用时间、状态、当前违规次数和新限制的计算。
async def calculate_cancellation(db, store, user, appointment, now, *, for_update=False):
    if appointment.status != "confirmed":
        raise BusinessError(ErrorCode.BOOKING_STATE_CONFLICT)
    if now >= appointment.start_at:
        raise BusinessError(ErrorCode.BOOKING_CANCELLATION_TOO_LATE)
    window_start = booking_restrictions.violation_window_start(store, user, now)
    count = await control_crud.count_violations(db, user.id, window_start, now, for_update=for_update)
    late = is_late(store, appointment, now)
    days = None
    if late:
        days = await booking_restrictions.prospective_restriction_days(
            db, store, user.id, now, window_start, count, for_update=for_update,
        )
    return BookingCancelPreview(
        is_late_cancel=late, late_cancel_threshold_minutes=store.late_cancel_threshold_minutes,
        booking_violation_count_in_window=count, booking_violation_window_days=store.booking_violation_window_days,
        restriction_days_if_cancelled=days,
    )


# 取消页首次打开时计算预览，只读取当前情况，不改变预约或名额。
async def preview_cancel(db, user, booking_id):
    appointment = await require_owner_booking(db, user.id, booking_id)
    store = await require_store(db)
    now = booking.to_utc(booking.now_in_store())
    return await calculate_cancellation(db, store, user, appointment, now)


# 顾客确认取消：锁内重新判断，确切的取消、历史及限制同时提交。
async def cancel_booking(db, user_id, token_version, booking_id, data):
    reason = CANCELLATION_REASONS[data.cancellation_reason]
    if data.cancellation_note:
        reason = f"{reason}：{data.cancellation_note}"
    try:
        store, user, appointment = await lock_customer_booking(db, user_id, token_version, booking_id)
        previous = await crud.get_booking_event(db, booking_id, "customer_cancelled", for_update=True)
        if previous is not None:
            if previous.reason_text != reason:
                raise BusinessError(ErrorCode.BOOKING_STATE_CONFLICT)
            detail = await customer_booking_detail(db, appointment, for_update=True)
            await db.commit()
            return detail

        now = booking.to_utc(booking.now_in_store())
        preview = await calculate_cancellation(db, store, user, appointment, now, for_update=True)
        if preview.is_late_cancel and not data.accept_late_cancel:
            raise BusinessError(ErrorCode.BOOKING_LATE_CANCEL_CONFIRMATION_REQUIRED)
        days = preview.restriction_days_if_cancelled
        if days is not None and data.accepted_restriction_days != days:
            raise BusinessError(ErrorCode.BOOKING_RESTRICTION_CONFIRMATION_REQUIRED)

        appointment.status = "cancelled"
        event = AppointmentEvent(
            appointment_id=booking_id, actor_user_id=user_id, event_type="customer_cancelled", occurred_at=now,
            reason_text=reason, is_late_cancel=preview.is_late_cancel,
            late_cancel_threshold_minutes_snapshot=store.late_cancel_threshold_minutes,
            booking_violation_window_days_snapshot=store.booking_violation_window_days,
            booking_violation_count_threshold_snapshot=store.booking_violation_count_threshold,
            booking_restriction_days_snapshot=store.booking_restriction_days,
        )
        db.add(event)
        window_start = booking_restrictions.violation_window_start(store, user, now)
        await booking_restrictions.add_restriction(db, store, user_id, event, "late_cancel", window_start, days)
        detail = await customer_booking_detail(db, appointment, for_update=True)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    audit.record("booking_customer_cancelled", user_id, user_id, "success")
    return detail


# 改约权限依赖原预约的状态、当前时间及门店次数设置。
def validate_reschedule(store, appointment, now, previous):
    if appointment.status != "confirmed":
        raise BusinessError(ErrorCode.BOOKING_STATE_CONFLICT)
    if now >= appointment.start_at or is_late(store, appointment, now):
        raise BusinessError(ErrorCode.BOOKING_RESCHEDULE_CLOSED)
    if store.max_reschedules == 0 or previous is not None:
        raise BusinessError(ErrorCode.BOOKING_RESCHEDULE_LIMIT_REACHED)


# 打开改约选时页：以原服务时长、原缓冲生成候选，并排除旧单自己的占用。
async def reschedule_slots(db, user_id, booking_id, day):
    appointment = await require_owner_booking(db, user_id, booking_id)
    store = await require_store(db)
    now = booking.now_in_store()
    previous = await crud.get_booking_event(db, booking_id, "rescheduled")
    validate_reschedule(store, appointment, booking.to_utc(now), previous)
    booking.validate_day(day, now, store.booking_days_ahead)
    return await booking.build_time_slots(
        db, store, appointment.service_id, day, now, appointment.end_at - appointment.start_at,
        appointment.occupied_until - appointment.end_at, exclude_booking_id=booking_id,
    )


# 提交改约：先辨认成功请求重试，再检查新时间；历史与新旧占用同事务。
async def reschedule_booking(db, user_id, token_version, booking_id, data):
    try:
        store, _, appointment = await lock_customer_booking(db, user_id, token_version, booking_id)
        now = booking.now_in_store()
        target = datetime.combine(data.date, data.start_time, tzinfo=booking.BOOKING_ZONE)
        # 极端日期先走日期校验，避免UTC转换越出datetime可表示范围。
        target_utc = booking.to_utc(target) if data.date.year > 1 else None
        previous = await crud.get_booking_event(db, booking_id, "rescheduled", for_update=True)
        changed = False
        if previous is not None:
            if previous.reschedule_request_id != str(data.request_id):
                raise BusinessError(ErrorCode.BOOKING_RESCHEDULE_LIMIT_REACHED)
            if previous.new_start_at != target_utc:
                raise BusinessError(ErrorCode.BOOKING_RESCHEDULE_REQUEST_CONFLICT)
        else:
            validate_reschedule(store, appointment, booking.to_utc(now), previous)
            if target_utc != appointment.start_at:
                original_start = appointment.start_at
                start_at, end_at, occupied_until = await booking.validate_target_slot(
                    db, store, target, now, appointment.end_at - original_start,
                    appointment.occupied_until - appointment.end_at, exclude_booking_id=booking_id,
                )
                changed = True
                appointment.start_at = start_at
                appointment.end_at = end_at
                appointment.occupied_until = occupied_until
                db.add(AppointmentEvent(
                    appointment_id=booking_id, actor_user_id=user_id, event_type="rescheduled",
                    occurred_at=booking.to_utc(now), previous_start_at=original_start, new_start_at=start_at,
                    reschedule_request_id=str(data.request_id),
                ))
        detail = await customer_booking_detail(db, appointment, for_update=True)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    if changed:
        audit.record("booking_rescheduled", user_id, user_id, "success")
    return detail

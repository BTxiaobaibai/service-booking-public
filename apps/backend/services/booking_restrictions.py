"""违规与限制规则：取消和爽约共用计次，写入与原预约一同提交。"""

from datetime import timedelta

from crud import booking_control as crud
from models.booking_control import BookingRestriction
from schemas.booking_control import RestrictionRead


# 计算实际窗口起点：滚动窗口与管理员最近重置时间取较晚者。
def violation_window_start(store, user, now):
    start = now - timedelta(days=store.booking_violation_window_days)
    if user.booking_violation_reset_at is not None:
        start = max(start, user.booking_violation_reset_at)
    return start


# 预览或锁内判断新增违规是否会触发新限制；已有有效限制时继续计次但不延长。
async def prospective_restriction_days(db, store, user_id, now, window_start, count, *, for_update=False):
    if window_start >= now or count + 1 < store.booking_violation_count_threshold:
        return None
    current = await crud.active_restriction(db, user_id, now, for_update=for_update)
    return None if current is not None else store.booking_restriction_days


# 保存由新违规触发的限制：缺少符合条件的天数时，只保留违规本身。
async def add_restriction(db, store, user_id, event, source_type, window_start, days):
    if days is None:
        return False
    # 先取得事件编号；限制、事件、状态由外层一次提交。
    await db.flush()
    now = event.occurred_at
    db.add(BookingRestriction(
        user_id=user_id, source_event_id=event.id, source_type=source_type,
        starts_at=now, expires_at=now + timedelta(days=days),
        violation_window_start_at=window_start,
        booking_violation_count_threshold_snapshot=store.booking_violation_count_threshold,
    ))
    return True


# 填写人工解除信息：由单条解除、重置计次和爽约更正共用。
def release(restriction, actor_id, now, reason):
    restriction.released_at = now
    restriction.released_by_user_id = actor_id
    restriction.release_reason = reason


# 更正后按原限制快照重算：当前错误的爽约已从状态中移除，仅不足原门槛时解除。
async def recheck_after_correction(db, user_id, actor_id, now, reason):
    restriction = await crud.active_restriction(db, user_id, now, for_update=True)
    if restriction is None:
        return
    count = await crud.count_violations(
        db, user_id, restriction.violation_window_start_at, restriction.starts_at,
        for_update=True, last_event_id=restriction.source_event_id,
    )
    if count < restriction.booking_violation_count_threshold_snapshot:
        release(restriction, actor_id, now, reason)


# 组合管理员看到的限制及来源预约：不返回用户的手机号等资料。
async def restriction_view(db, row, *, for_update=False):
    booking_id = await crud.restriction_booking_id(db, row, for_update=for_update)
    return RestrictionRead.model_validate({
        **{name: getattr(row, name) for name in RestrictionRead.model_fields if name != "booking_id"},
        "booking_id": booking_id,
    })

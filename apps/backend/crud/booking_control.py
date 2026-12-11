"""限制与暂停的数据库读取：写事务使用当前读，提交由服务层统一完成。"""

from sqlalchemy import and_, func, or_, select

from models.appointment import Appointment, AppointmentEvent
from models.booking_control import BookingRestriction, StoreClosure
from models.user import User


# 顾客预约校验和工作台列表使用同一生效边界。
def active_restriction_conditions(now):
    return (
        BookingRestriction.released_at.is_(None),
        BookingRestriction.starts_at <= now,
        BookingRestriction.expires_at > now,
    )


# 读取顾客当前唯一有效的限制，过期和已解除的条目只作历史。
async def active_restriction(db, user_id, now, *, for_update=False):
    statement = select(BookingRestriction).where(
        BookingRestriction.user_id == user_id, *active_restriction_conditions(now),
    ).order_by(BookingRestriction.expires_at.desc(), BookingRestriction.id.desc()).limit(1)
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return await db.scalar(statement)


# 顾客档案按账号分页读取限制历史，一次关联得到触发预约编号。
async def list_customer_restriction_history(db, user_id, offset, limit):
    condition = BookingRestriction.user_id == user_id
    total = await db.scalar(select(func.count()).select_from(BookingRestriction).where(condition))
    statement = (
        select(BookingRestriction, AppointmentEvent.appointment_id)
        .join(AppointmentEvent, AppointmentEvent.id == BookingRestriction.source_event_id)
        .where(condition)
        .order_by(BookingRestriction.starts_at.desc(), BookingRestriction.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return (await db.execute(statement)).all(), total


# 工作台按同一个时间点统计和分页，只选取核对账号需要的资料。
async def list_active_restrictions(db, now, offset, limit, keyword):
    statement = (
        select(
            BookingRestriction.id, BookingRestriction.user_id, User.display_name, User.booking_phone,
            BookingRestriction.source_type, BookingRestriction.expires_at,
        )
        .join(User, User.id == BookingRestriction.user_id)
        .where(*active_restriction_conditions(now))
    )
    if keyword:
        # 昵称按字面包含匹配，纯数字同时可精确查顾客编号。
        matches = User.display_name.contains(keyword, autoescape=True)
        if keyword.isascii() and keyword.isdecimal():
            user_id = int(keyword)
            if 0 < user_id <= 2**63 - 1:
                matches = or_(matches, BookingRestriction.user_id == user_id)
        statement = statement.where(matches)
    total = await db.scalar(select(func.count()).select_from(statement.subquery()))
    page = statement.order_by(BookingRestriction.expires_at, BookingRestriction.id).offset(offset).limit(limit)
    return (await db.execute(page)).all(), total


# 查某笔预约是否曾触发限制，已解除的历史也可以在该预约详情回显。
async def has_triggered_restriction(db, booking_id, *, for_update=False):
    statement = select(BookingRestriction.id).join(
        AppointmentEvent, AppointmentEvent.id == BookingRestriction.source_event_id,
    ).where(AppointmentEvent.appointment_id == booking_id).limit(1)
    if for_update:
        statement = statement.with_for_update()
    return await db.scalar(statement) is not None


# 统一计次：只统计顾客的临期取消和未被更正的爽约。
async def count_violations(db, user_id, after, until, *, for_update=False, last_event_id=None):
    event_ids = select(AppointmentEvent.id).join(
        Appointment, Appointment.id == AppointmentEvent.appointment_id,
    ).where(
        Appointment.user_id == user_id, AppointmentEvent.occurred_at > after,
        AppointmentEvent.occurred_at <= until,
        or_(
            and_(AppointmentEvent.event_type == "customer_cancelled", AppointmentEvent.is_late_cancel.is_(True)),
            and_(AppointmentEvent.event_type == "no_show_marked", Appointment.status == "no_show"),
        ),
    )
    if last_event_id is not None:
        # 回看生成那一刻时，用事件编号区分同一微秒先后。
        event_ids = event_ids.where(or_(
            AppointmentEvent.occurred_at < until, AppointmentEvent.id <= last_event_id,
        ))
    if for_update:
        # 已经持有门店行锁，读取最新事件，跳过鉴权可能留下的旧快照。
        return len((await db.scalars(event_ids.with_for_update())).all())
    return await db.scalar(select(func.count()).select_from(event_ids.subquery()))


# 按限制编号定位记录：门店解除时在门店事务内锁定最新结果。
async def get_restriction(db, restriction_id, *, for_update=False):
    statement = select(BookingRestriction).where(BookingRestriction.id == restriction_id)
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return await db.scalar(statement)


# 从限制的来源事件取预约编号，用于管理员回到对应的预约详情。
async def restriction_booking_id(db, restriction, *, for_update=False):
    statement = select(AppointmentEvent.appointment_id).where(AppointmentEvent.id == restriction.source_event_id)
    if for_update:
        statement = statement.with_for_update()
    return await db.scalar(statement)


# 查询尚未撤销的暂停区间，可按重叠区间或当前生效状态筛选。
async def list_closures(db, start_at, end_at=None, *, active_only=False, for_update=False):
    statement = select(StoreClosure).where(
        StoreClosure.revoked_at.is_(None), StoreClosure.end_at > start_at,
    )
    if end_at is not None:
        statement = statement.where(StoreClosure.start_at < end_at)
    if active_only:
        statement = statement.where(StoreClosure.start_at <= start_at)
    statement = statement.order_by(StoreClosure.start_at, StoreClosure.id)
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return list(await db.scalars(statement))


# 暂停请求查重：同一运营账号的同编号始终找回原暂停。
async def find_closure_request(db, actor_id, request_id):
    statement = select(StoreClosure).where(
        StoreClosure.created_by_user_id == actor_id, StoreClosure.request_id == request_id,
    ).with_for_update().execution_options(populate_existing=True)
    return await db.scalar(statement)


# 定位暂停：运营撤销时锁定该记录，避免重复写撤销时间。
async def get_closure_for_update(db, closure_id):
    statement = select(StoreClosure).where(StoreClosure.id == closure_id).with_for_update().execution_options(
        populate_existing=True,
    )
    return await db.scalar(statement)

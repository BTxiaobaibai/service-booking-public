"""预约读写：查询占用和本人记录，提供事务中的锁定读取及新增，不自行提交事务。"""

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.appointment import OPEN_BOOKING_STATUSES, Appointment, AppointmentEvent
from models.service import ServiceItem
from models.user import User
# 复用门店模块的普通读和FOR UPDATE；所有预约写入仍锁同一条门店记录。
from crud.store import get_store


# 项目读取：供查询和创建取得名称、价格、时长；创建时持锁，避免计算途中项目被修改。
async def get_service(db: AsyncSession, service_id: int, *, for_update=False):
    """按service_id返回项目模型或None；此函数只查数据，是否上架和可预约由业务层判断。"""
    statement = select(ServiceItem).where(ServiceItem.id == service_id)
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return await db.scalar(statement)


# 请求防重查询：创建流程查找“当前账号+请求编号”是否已有预约，避免重试新增第二笔。
async def find_request(db: AsyncSession, user_id: int, request_id: str):
    """返回已有Appointment或None；调用前已取得门店锁，此查询读取最新记录而非旧快照。"""
    statement = select(Appointment).where(
        Appointment.user_id == user_id, Appointment.request_id == request_id,
    ).with_for_update().execution_options(populate_existing=True)
    return await db.scalar(statement)


# 查同一顾客是否用过该签到码：创建已锁门店和账号，锁定读避免沿用旧快照。
async def check_in_code_exists(db: AsyncSession, user_id: int, value: str) -> bool:
    statement = select(Appointment.id).where(
        Appointment.user_id == user_id, Appointment.check_in_code == value,
    ).with_for_update()
    return await db.scalar(statement) is not None


# 占用数据查询：已确认和服务中的预约都占用其原定区间。
async def list_overlapping(db: AsyncSession, start_at, occupied_until, *, for_update=False, exclude_booking_id=None):
    """起止参数均为UTC；返回含start_at、occupied_until两个属性的行列表，不是完整预约对象。"""
    # 两边都严格相交才算重叠，已结束时间恰等于新开始时间时不占新名额。
    statement = select(Appointment.start_at, Appointment.occupied_until).where(
        Appointment.status.in_(OPEN_BOOKING_STATUSES),
        Appointment.user_id.is_not(None),
        Appointment.start_at < occupied_until,
        Appointment.occupied_until > start_at,
    ).order_by(Appointment.id)
    if exclude_booking_id is not None:
        statement = statement.where(Appointment.id != exclude_booking_id)
    if for_update:
        # 时间查询普通读；创建使用锁定的当前读，避免等待期间的新预约被旧快照漏掉。
        statement = statement.with_for_update()
    # execute保留每行两个时间字段；不能用只提取第一列的scalars替代。
    return list((await db.execute(statement)).all())


# 预约新增：供创建主流程把模型写入数据库，提交权留给业务层，失败时能够整体回滚。
async def insert_appointment(db: AsyncSession, appointment: Appointment):
    """接收已填好快照的Appointment，返回带数据库自增id的同一个对象；不在此commit。"""
    db.add(appointment)
    # flush真正执行INSERT并取得id，但事务尚未提交，后续rollback仍能撤销这次写入。
    await db.flush()
    return appointment


# 本人列表查询：按账号、状态和可选结束时间过滤后，统一统计和分页。
async def list_mine(
    db: AsyncSession, user_id: int, offset: int, limit: int, *,
    statuses=None, ends_after=None, sort_by_cancellation=False,
):
    statement = select(Appointment).where(Appointment.user_id == user_id)
    if statuses:
        statement = statement.where(Appointment.status.in_(statuses))
    if ends_after is not None:
        statement = statement.where(Appointment.end_at > ends_after)
    total = await db.scalar(select(func.count()).select_from(statement.subquery()))
    if ends_after is not None:
        statement = statement.order_by(Appointment.start_at.asc(), Appointment.id.asc())
    elif sort_by_cancellation:
        # 取实际使预约进入取消状态的事件，不用创建时间或补记告知时间排序。
        cancelled_at = select(func.max(AppointmentEvent.occurred_at)).where(
            AppointmentEvent.appointment_id == Appointment.id,
            (
                AppointmentEvent.event_type.in_(("customer_cancelled", "store_cancelled"))
                | and_(AppointmentEvent.event_type == "no_show_corrected", AppointmentEvent.corrected_status == "cancelled")
            ),
        ).scalar_subquery()
        statement = statement.order_by(cancelled_at.desc(), Appointment.id.desc())
    else:
        if not statuses:
            # 全部页将待履约的预约放在历史记录前，两组各自保持稳定的倒序。
            statement = statement.order_by(case((Appointment.status.in_(OPEN_BOOKING_STATUSES), 0), else_=1))
        statement = statement.order_by(Appointment.created_at.desc(), Appointment.id.desc())
    return list(await db.scalars(statement.offset(offset).limit(limit))), total


# 本人取消提醒与分页筛选独立，只取窗口内仍属该账号的门店取消事件。
async def list_recent_store_cancellations(db: AsyncSession, user_id: int, since, now):
    statement = select(
        Appointment.id.label("booking_id"), Appointment.service_name_snapshot,
        Appointment.start_at, AppointmentEvent.occurred_at.label("cancelled_at"),
    ).join(AppointmentEvent, AppointmentEvent.appointment_id == Appointment.id).where(
        Appointment.user_id == user_id, Appointment.status == "cancelled",
        AppointmentEvent.event_type == "store_cancelled",
        AppointmentEvent.occurred_at > since, AppointmentEvent.occurred_at <= now,
    ).order_by(AppointmentEvent.occurred_at.desc(), Appointment.id.desc())
    return (await db.execute(statement)).mappings().all()


# 本人详情查询：预约ID和JWT账号同时匹配，不先暴露记录是否属于其他人。
async def get_mine(db: AsyncSession, user_id: int, booking_id: int, *, for_update=False):
    statement = select(Appointment).where(Appointment.id == booking_id, Appointment.user_id == user_id)
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return await db.scalar(statement)


# 门店告知状态表达式：列表筛选和工作台统计采用同一口径。
def notification_status_expression():
    store_cancelled = select(AppointmentEvent.id).where(
        AppointmentEvent.appointment_id == Appointment.id,
        AppointmentEvent.event_type == "store_cancelled",
    ).exists()
    customer_notified = select(AppointmentEvent.id).where(
        AppointmentEvent.appointment_id == Appointment.id,
        AppointmentEvent.event_type == "customer_notified",
    ).exists()
    return case((customer_notified, "notified"), (and_(store_cancelled, Appointment.user_id.is_not(None)), "pending"))


# 注销时未结单的旧预约由既有字段推导为关闭；不会伪装成完成、取消或爽约。
def closed_unverified_condition():
    return and_(Appointment.user_id.is_(None), Appointment.status.in_(OPEN_BOOKING_STATUSES))


# 工作台和列表共用两类待处理条件，按当前时间读取，不改变预约状态。
def pending_booking_conditions(now, notification):
    return {
        "service_outcome": and_(
            Appointment.user_id.is_not(None),
            Appointment.status.in_(OPEN_BOOKING_STATUSES),
            Appointment.end_at <= now,
        ),
        "customer_notification": and_(Appointment.status == "cancelled", notification == "pending"),
    }


# 后台列表：先按预约及待处理条件筛选，再取本页及告知结果。
async def list_admin_bookings(
    db: AsyncSession, *, day_start, day_end, status, notification_status,
    pending_action, booking_id: int | None = None, keyword: str = "", now, offset: int, limit: int,
):
    notification = notification_status_expression()
    display_status = case((closed_unverified_condition(), "closed_unverified"), else_=Appointment.status)
    statement = select(Appointment, notification.label("customer_notification_status"), display_status.label("display_status"))
    if booking_id is not None:
        statement = statement.where(Appointment.id == booking_id)
    if keyword:
        # 左连接保留已注销顾客的预约，让历史单仍能按项目名称匹配。
        statement = statement.outerjoin(User, User.id == Appointment.user_id).where(or_(
            Appointment.service_name_snapshot.contains(keyword, autoescape=True),
            User.display_name.contains(keyword, autoescape=True),
        ))
    if day_start is not None:
        statement = statement.where(Appointment.start_at >= day_start)
    if day_end is not None:
        statement = statement.where(Appointment.start_at < day_end)
    if status == "closed_unverified":
        statement = statement.where(closed_unverified_condition())
    elif status is not None:
        statement = statement.where(Appointment.status == status, ~closed_unverified_condition())
    if notification_status is not None:
        statement = statement.where(notification == notification_status)
    if pending_action is not None:
        conditions = pending_booking_conditions(now, notification)
        condition = or_(*conditions.values()) if pending_action == "all" else conditions[pending_action]
        statement = statement.where(condition)
    total = await db.scalar(select(func.count()).select_from(statement.subquery()))
    statement = statement.order_by(Appointment.start_at, Appointment.id).offset(offset).limit(limit)
    return (await db.execute(statement)).all(), total


# 顾客档案按归属和当前预约结果筛选，取消来源从预约事件推导。
async def list_customer_booking_history(db, user_id, result, offset, limit):
    # 对同一预约检查指定事件是否存在，避免事件连接造成重复记录。
    def cancelled_with(event_type, *conditions):
        return select(AppointmentEvent.id).where(
            AppointmentEvent.appointment_id == Appointment.id,
            AppointmentEvent.event_type == event_type,
            *conditions,
        ).exists()

    store_cancelled = cancelled_with("store_cancelled")
    late = cancelled_with("customer_cancelled", AppointmentEvent.is_late_cancel.is_(True))
    normal = cancelled_with("customer_cancelled", AppointmentEvent.is_late_cancel.is_(False))
    cancellation_kind = case(
        (Appointment.status != "cancelled", None),
        (store_cancelled, "store"), (late, "late"), (normal, "normal"),
    )
    statement = select(
        Appointment, notification_status_expression(), cancellation_kind,
    ).where(Appointment.user_id == user_id)
    if result in {"completed", "no_show"}:
        statement = statement.where(Appointment.status == result)
    elif result in {"normal_cancel", "late_cancel"}:
        kind = "normal" if result == "normal_cancel" else "late"
        statement = statement.where(cancellation_kind == kind)
    total = await db.scalar(select(func.count()).select_from(statement.subquery()))
    statement = statement.order_by(Appointment.start_at.desc(), Appointment.id.desc()).offset(offset).limit(limit)
    return (await db.execute(statement)).all(), total


# 快捷查码只读取仍可签到的预约及核对需要的快照，使用签到码索引。
async def list_check_in_candidates(db: AsyncSession, code: str, now):
    statement = select(
        Appointment.id, Appointment.service_name_snapshot, Appointment.start_at,
        Appointment.end_at, Appointment.booking_phone_snapshot,
    ).where(
        Appointment.check_in_code == code,
        Appointment.status == "confirmed",
        Appointment.user_id.is_not(None),
        Appointment.end_at > now,
    ).order_by(Appointment.start_at, Appointment.id)
    return (await db.execute(statement)).all()


# 后台详情读取：取消时加锁获取当前状态，防止沿用鉴权造成的旧快照。
async def get_booking(db: AsyncSession, booking_id: int, *, for_update=False):
    statement = select(Appointment).where(Appointment.id == booking_id)
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return await db.scalar(statement)


# 读取预约事件：用于详情展示，以及取消事务中判断是否已处理或已通知。
async def list_booking_events(db: AsyncSession, booking_id: int, *, for_update=False):
    statement = select(AppointmentEvent).where(AppointmentEvent.appointment_id == booking_id).order_by(
        AppointmentEvent.occurred_at, AppointmentEvent.id,
    )
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return list(await db.scalars(statement))


# 取指定类型的历史事件：创建重试读取改约前的原始开始时间。
async def get_booking_event(db: AsyncSession, booking_id: int, event_type: str, *, for_update=False):
    statement = select(AppointmentEvent).where(
        AppointmentEvent.appointment_id == booking_id, AppointmentEvent.event_type == event_type,
    )
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return await db.scalar(statement)


# 工作台统计：今日按当前状态分组，两类待处理均按全日期计数。
async def count_workbench_bookings(db: AsyncSession, day_start, day_end, now):
    grouped = await db.execute(select(Appointment.status, func.count()).where(
        Appointment.start_at >= day_start, Appointment.start_at < day_end, ~closed_unverified_condition(),
    ).group_by(Appointment.status))
    conditions = pending_booking_conditions(now, notification_status_expression())
    pending_notification, pending_action = (await db.execute(
        select(func.count(case((conditions["customer_notification"], 1))), func.count())
        .select_from(Appointment).where(or_(*conditions.values()))
    )).one()
    return dict(grouped.all()), pending_notification, pending_action

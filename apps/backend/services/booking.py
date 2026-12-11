"""预约业务：生成时间卡片，并在门店行锁内检查容量、请求防重和保存快照。"""

from datetime import datetime, timedelta, timezone
import secrets

from crud import booking_control as control_crud
from error_codes import BusinessError, ErrorCode
from services import retained_restrictions
from sqlalchemy.ext.asyncio import AsyncSession

from config.app_config import BOOKING_TIMEZONE, BOOKING_ZONE
from crud import appointment as crud
from crud import user as user_crud
from models.appointment import Appointment
from schemas.appointment import AppointmentCreate, TimeSlot, TimeSlotsRead
from services.auth import check_account_state
from services.wechat_auth import check_wechat_binding


# 时间基础：获取门店当前时刻，供时间查询和创建预约统一判断“今天”和“现在”。
# 必要性：不能各自使用浏览器时间或服务器所在时区，否则同一预约可能得到不同判断。
def now_in_store():
    """返回带门店时区的datetime；查询和创建流程调用，测试时可替换为固定时刻。"""
    return datetime.now(BOOKING_ZONE)


# 时间基础：将带时区的时间转换为库内UTC，供占用比较和预约保存使用。
# 必要性：北京时间10点与UTC的10点不是同一时刻，必须先转换到同一标准。
def to_utc(value):
    """参数value是带时区的datetime；返回不带时区标记的UTC datetime，与MySQL存储约定一致。"""
    # 先转换实际时刻，再去掉时区标记；不能直接去掉北京时间的标记后冒充UTC。
    return value.astimezone(timezone.utc).replace(tzinfo=None)


# 业务规则：查询和创建都限制预约日期，防止提交过去或尚未开放的日期。
def validate_day(day, now, days_ahead):
    """day是预约日期，now是门店当前时刻，days_ahead来自门店表；合法时不返回数据，越界则抛422中止流程。"""
    if not now.date() <= day <= now.date() + timedelta(days=days_ahead):
        raise BusinessError(ErrorCode.BOOKING_DATE_INVALID, last_date=(now.date() + timedelta(days=days_ahead)).isoformat())


# 业务规则：查询和创建只接受已上架的养生项目，防止下架项目或生活服务被预约。
def validate_service(service):
    """参数是查库得到的项目或None；合法时继续，否则抛404或422，不修改项目。"""
    if service is None or not service.published:
        raise BusinessError(ErrorCode.SERVICE_UNAVAILABLE)
    if service.business_type != "wellness":
        raise BusinessError(ErrorCode.SERVICE_NOT_BOOKABLE)


# 最小提前量：查询和新建共用，按当前时刻滚动计算；0仍不允许预约已开始的时段。
def can_start(start, now, min_advance_minutes):
    return start > now and start >= now + timedelta(minutes=min_advance_minutes)


# 格式化提前量：只用于错误提示，将管理员配置的分钟数显示为小时或分钟。
def advance_text(minutes: int) -> str:
    hours, remaining = divmod(minutes, 60)
    if hours and remaining:
        return f"{hours}小时{remaining}分钟"
    if hours:
        return f"{hours}小时"
    return f"{remaining}分钟"


# 容量计算：计算新预约整个占用区间内最少还剩几个名额，供时间卡片和创建共用。
# 必要性：只看开始时刻会漏掉后续冲突；不能简单累加所有曾与候选相交的预约。
def remaining_capacity(start_at, occupied_until, appointments, capacity):
    """前两个参数是UTC占用起止；appointments含已有占用起止，capacity来自门店表。返回0至容量上限的整数。"""
    remaining = capacity
    cursor = start_at
    while cursor < occupied_until:
        # 按15分钟检查一小段，这是现有项目时长的最小单位；最后一段不超过占用结束。
        segment_end = min(cursor + timedelta(minutes=15), occupied_until)
        occupied = 0
        for appointment in appointments:
            # 已有开始早于本段结束，并且已有结束晚于本段开始，才算占用这一小段。
            # 使用严格小于/大于：一笔10:00结束、另一笔10:00开始，不算重叠。
            if appointment.start_at < segment_end and appointment.occupied_until > cursor:
                occupied += 1
        # 取全程最小余量：任意一段已满，整个候选就返回0；max避免返回负数。
        remaining = min(remaining, max(0, capacity - occupied))
        cursor = segment_end
    return remaining


# 时间查询主流程：读取规则和已有占用，为某项目某一天生成可选或置灰的时间卡片。
# 此处只展示余量，不预留名额；最终创建必须重新检查，防止查询后被其他顾客占用。
async def list_time_slots(db: AsyncSession, service_id: int, day):
    """由公开查询路由调用；参数为请求会话、项目ID、门店日期，返回TimeSlotsRead响应对象。"""
    # 1. 检查日期、门店和项目，后面的计算只处理允许预约的业务数据。
    now = now_in_store()
    store = await crud.get_store(db)
    if store is None:
        raise BusinessError(ErrorCode.STORE_NOT_CONFIGURED)
    validate_day(day, now, store.booking_days_ahead)
    service = await crud.get_service(db, service_id)
    validate_service(service)

    return await build_time_slots(
        db, store, service_id, day, now, timedelta(minutes=service.duration_minutes),
        timedelta(minutes=store.booking_buffer_minutes),
    )


# 生成候选卡片：创建、改约共享规则；改约使用旧单的时长和缓冲。
async def build_time_slots(db, store, service_id, day, now, duration, buffer, *, exclude_booking_id=None):
    opening = datetime.combine(day, store.open_time, tzinfo=BOOKING_ZONE)
    closing = datetime.combine(day, store.close_time, tzinfo=BOOKING_ZONE)
    opening_utc, closing_utc = to_utc(opening), to_utc(closing)
    appointments = await crud.list_overlapping(db, opening_utc, closing_utc, exclude_booking_id=exclude_booking_id)
    closures = await control_crud.list_closures(db, opening_utc, closing_utc)
    slots = []
    start = opening
    while start + duration + buffer <= closing:
        end = start + duration
        if can_start(start, now, store.booking_min_advance_minutes):
            start_at, busy_until = to_utc(start), to_utc(end + buffer)
            if any(closure.start_at < busy_until and closure.end_at > start_at for closure in closures):
                remaining, reason = 0, "booking_paused"
            else:
                remaining = remaining_capacity(start_at, busy_until, appointments, store.booking_capacity)
                reason = None if remaining else "capacity_full"
            slots.append(TimeSlot(
                start_time=start.time(), end_time=end.time(),
                available=remaining > 0, remaining_capacity=remaining, unavailable_reason=reason,
            ))
        start += timedelta(minutes=store.booking_slot_minutes)
    return TimeSlotsRead(
        service_id=service_id, date=day, timezone=BOOKING_TIMEZONE,
        duration_minutes=int(duration.total_seconds() // 60), slots=slots,
    )


# 锁内检查目标时段：创建和改约都按当前规则检查全段的暂停和容量。
async def validate_target_slot(db, store, start, now, duration, buffer, *, exclude_booking_id=None):
    day = start.date()
    validate_day(day, now, store.booking_days_ahead)
    opening = datetime.combine(day, store.open_time, tzinfo=BOOKING_ZONE)
    closing = datetime.combine(day, store.close_time, tzinfo=BOOKING_ZONE)
    end = start + duration
    occupied_until = end + buffer
    if start <= now:
        raise BusinessError(ErrorCode.BOOKING_TIME_PAST)
    if not can_start(start, now, store.booking_min_advance_minutes):
        raise BusinessError(ErrorCode.BOOKING_TOO_SOON, advance_text=advance_text(store.booking_min_advance_minutes))
    if start < opening or occupied_until > closing:
        raise BusinessError(ErrorCode.BOOKING_OUTSIDE_HOURS)
    if (start - opening).total_seconds() % (store.booking_slot_minutes * 60) != 0:
        raise BusinessError(ErrorCode.BOOKING_SLOT_INVALID)

    start_at, end_at, busy_until = to_utc(start), to_utc(end), to_utc(occupied_until)
    if await control_crud.list_closures(db, start_at, busy_until, for_update=True):
        raise BusinessError(ErrorCode.BOOKING_PAUSED)
    # 锁定当前读，避免沿用鉴权留下的旧快照；改约排除这笔预约自身。
    appointments = await crud.list_overlapping(
        db, start_at, busy_until, for_update=True, exclude_booking_id=exclude_booking_id,
    )
    if remaining_capacity(start_at, busy_until, appointments, store.booking_capacity) == 0:
        raise BusinessError(ErrorCode.BOOKING_CAPACITY_FULL)
    return start_at, end_at, busy_until


# 生成当前顾客未使用过的签到码：在创建事务内查询，数据库唯一约束兜底。
async def generate_check_in_code(db: AsyncSession, user_id: int) -> str:
    for _ in range(20):
        code = f"{secrets.randbelow(1_000_000):06d}"
        if not await crud.check_in_code_exists(db, user_id, code):
            return code
    raise BusinessError(ErrorCode.INTERNAL_ERROR)


# 预约创建主流程：在同一事务中完成排队加锁、身份重验、防重、容量检查和快照保存。
# 必要性：把“检查还有名额”和“保存预约”连在一起，防止并发超额及网络重试重复创建。
async def create_appointment(
    db: AsyncSession, user_id: int, token_version: int, data: AppointmentCreate,
):
    """路由传入db、已鉴权微信账号ID/令牌版本及请求体；返回新建或重试命中的Appointment模型。"""
    try:
        # 1. 获取所有预约写请求共用的门店行锁；取得前等待，取得后才继续查余量。
        # 查询已自动开启事务，避免再次begin；这里只锁行，始终不修改门店内容。
        store = await crud.get_store(db, for_update=True)
        if store is None:
            raise BusinessError(ErrorCode.STORE_NOT_CONFIGURED)

        # 2. 等待期间账号可能已停用、解绑或退出，锁后复查原JWT版本和微信身份。
        actor = (await user_crud.lock_users(db, [user_id])).get(user_id)
        check_account_state(actor, token_version)
        check_wechat_binding(actor)

        # 3. 将提交时刻统一为UTC，并按“账号+request_id”判断是否已经处理过。
        start = datetime.combine(data.date, data.start_time, tzinfo=BOOKING_ZONE)
        start_at = to_utc(start) if data.date.year > 1 else None
        request_id = str(data.request_id)
        previous = await crud.find_request(db, user_id, request_id)
        if previous is not None:
            # 相同请求允许在时段已满、项目下架或日期已过后重试；内容变化则不能复用编号。
            event = await crud.get_booking_event(db, previous.id, "rescheduled", for_update=True)
            original_start_at = event.previous_start_at if event is not None else previous.start_at
            if (previous.service_id != data.service_id or original_start_at != start_at
                    or previous.note != data.note):
                raise BusinessError(ErrorCode.REQUEST_ID_CONFLICT)
            # 原预约已经存在，本次不再新增；提交只结束本次事务并释放持有的锁。
            await db.commit()
            return previous

        # 已处理的请求先返回原单；改号后重试不能覆盖旧快照，也不要求重新填写号码。
        if not actor.booking_phone:
            raise BusinessError(ErrorCode.BOOKING_PHONE_REQUIRED)

        # 新建使用当前配置，已成功的创建重试在上面直接返回原单当前结果。
        now = now_in_store()
        restricted_until = await retained_restrictions.booking_restricted_until(db, actor, to_utc(now), for_update=True)
        if restricted_until is not None:
            # 面向顾客的提示只显示门店当地时间，资料接口仍返回带时区的时间戳。
            expires_at = restricted_until.replace(tzinfo=timezone.utc).astimezone(BOOKING_ZONE)
            raise BusinessError(ErrorCode.BOOKING_RESTRICTED, expires_at=expires_at.strftime("%Y年%m月%d日 %H:%M:%S"))
        service = await crud.get_service(db, data.service_id, for_update=True)
        validate_service(service)
        start_at, end_at, busy_until = await validate_target_slot(
            db, store, start, now, timedelta(minutes=service.duration_minutes),
            timedelta(minutes=store.booking_buffer_minutes),
        )

        # 复制当时名称、价格和三个时间作为快照，后续项目修改不影响本预约。
        appointment = Appointment(
            user_id=user_id, service_id=service.id,
            service_name_snapshot=service.name, price_cent_snapshot=service.price_cent,
            booking_phone_snapshot=actor.booking_phone, note=data.note,
            start_at=start_at, end_at=end_at, occupied_until=busy_until,
            status="confirmed", request_id=request_id, created_at=to_utc(now),
            check_in_code=await generate_check_in_code(db, user_id),
        )
        # flush先执行INSERT并取得预约ID；commit确认保存，同时释放本事务持有的锁。
        await crud.insert_appointment(db, appointment)
        await db.commit()
        return appointment
    except Exception:
        # 业务拒绝和数据库失败都释放当前事务持有的锁，不留下半笔预约。
        await db.rollback()
        raise

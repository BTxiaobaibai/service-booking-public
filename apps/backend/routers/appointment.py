"""预约路由：公开选时、微信本人预约及两端复用的门店预约管理。"""

from datetime import date as Date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, Body, Depends, Path, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from crud import appointment as crud
from crud import booking_control as control_crud
from db.connection import get_db
from error_codes import BusinessError, ErrorCode
from models.user import User
from routers.dependencies import get_booking_staff, get_current_wechat_user
from schemas.appointment import (
    AdminBookingDetailRead, AdminBookingRead, AppointmentCreate, AppointmentDetailRead,
    AdminBookingStatus, AppointmentListPage, AppointmentRead, BookingCheckIn, BookingCheckInCandidateRead,
    BookingCheckInCode, BookingComplete,
    BookingStatus, CustomerNotificationStatus, PendingBookingAction,
    BookingCancelPreview, BookingNoShowCorrection, BookingReschedule, CustomerCancellationSave,
    StoreCancellationSave, TimeSlotsRead,
)
from schemas.response import ApiResponse, ERROR_RESPONSES, PageData
from services import booking, customer_booking
from services.booking_management import (
    booking_admin_detail, check_in_booking, complete_booking, correct_no_show, lookup_check_in_candidates,
    mark_no_show, save_store_cancellation,
)


router = APIRouter(responses=ERROR_RESPONSES, tags=["服务项目"])
customer_router = APIRouter(
    responses=ERROR_RESPONSES, prefix="/api/bookings", tags=["本人预约（微信顾客）"],
)
admin_router = APIRouter(
    responses=ERROR_RESPONSES, prefix="/api/admin/bookings", tags=["预约管理（管理员、运营可用）"],
)


# 公开查询时间卡片：小程序选时间页读取余量，提交时再检查实际可约容量。
@router.get("/api/services/{service_id}/time-slots", response_model=ApiResponse[TimeSlotsRead],
            summary="查询项目可预约时间", description="小程序选时页读取时间卡片，查询不预占名额。")
async def list_time_slots(
    service_id: int = Path(ge=1), day: Date = Query(alias="date"), db: AsyncSession = Depends(get_db),
):
    result = await booking.list_time_slots(db, service_id, day)
    return {"code": 0, "message": "查询成功。", "data": result}


# 提交本人预约：小程序确认页保存申请，容量检查通过后立即确认，同次重试沿用请求编号。
@customer_router.post("", response_model=ApiResponse[AppointmentRead], status_code=201,
                     summary="创建本人预约", description="微信顾客提交预约，成功即确认，同次重试返回原预约的当前状态。")
async def create_appointment(
    data: AppointmentCreate, user: User = Depends(get_current_wechat_user), db: AsyncSession = Depends(get_db),
):
    appointment = await booking.create_appointment(db, user.id, user.token_version, data)
    messages = {
        "confirmed": "预约已确认。",
        "in_service": "预约服务中。",
        "completed": "服务已完成。",
        "cancelled": "预约已取消。",
        "no_show": "预约已标记爽约。",
    }
    message = messages[appointment.status]
    return {"code": 0, "message": message, "data": appointment}


# 查询本人列表：「我的预约」支持取消筛选与提醒，首页读取最近一笔已确认预约。
@customer_router.get("", response_model=ApiResponse[AppointmentListPage], response_model_exclude_unset=True,
                    summary="获取本人预约列表",
                    description="按状态分页，可附带近期门店取消提醒。首页用 view=upcoming 按到店时间读取未结束的预约。")
async def list_my_appointments(
    response: Response, status: list[BookingStatus] | None = Query(None),
    offset: int = Query(0, ge=0, le=1000000), limit: int = Query(20, ge=1, le=100),
    view: Literal["upcoming"] | None = Query(None, description="排除已到结束时间的预约，并按到店时间和预约编号升序排列。"),
    sort: Literal["cancelled_at_desc"] | None = Query(None, description="仅单独筛已取消且未指定 view 时，按取消时间倒序。"),
    include_store_cancellations: bool = Query(False, description="是否附带最近七天的本人门店取消提醒。"),
    user: User = Depends(get_current_wechat_user), db: AsyncSession = Depends(get_db),
):
    statuses = tuple(dict.fromkeys(status)) if status else None
    items, total = await customer_booking.list_customer_bookings(
        db, user.id, offset, limit, statuses=statuses, upcoming=view == "upcoming",
        sort_by_cancellation=sort == "cancelled_at_desc" and statuses == ("cancelled",) and view is None,
    )
    page = {"total": total, "offset": offset, "limit": limit, "items": items}
    if include_store_cancellations:
        page["recent_store_cancellations"] = await customer_booking.recent_store_cancellation_notices(db, user.id)
    response.headers["Cache-Control"] = "no-store"
    return {"code": 0, "message": "查询成功。", "data": page}


# 查询本人详情：提交成功后进入本单详情，只有本人可读取有效签到码。
@customer_router.get("/{booking_id}", response_model=ApiResponse[AppointmentDetailRead],
                    summary="获取本人预约详情", description="读取本人预约的状态、是否由门店取消、原因、公开历史时间和有效签到码。")
async def read_my_appointment(
    response: Response, booking_id: int = Path(ge=1), user: User = Depends(get_current_wechat_user),
    db: AsyncSession = Depends(get_db),
):
    appointment = await customer_booking.require_owner_booking(db, user.id, booking_id)
    detail = await customer_booking.customer_booking_detail(db, appointment)
    response.headers["Cache-Control"] = "no-store"
    return {"code": 0, "message": "查询成功。", "data": detail}


# 顾客打开取消确认页，预先查看是否临期及本次限制后果。
@customer_router.get("/{booking_id}/cancel-preview", response_model=ApiResponse[BookingCancelPreview],
                    summary="预览本人取消预约", description="微信顾客打开取消确认页，查看临期、近期次数和预计限制。")
async def preview_customer_cancellation(
    response: Response, booking_id: int = Path(ge=1), user: User = Depends(get_current_wechat_user),
    db: AsyncSession = Depends(get_db),
):
    data = await customer_booking.preview_cancel(db, user, booking_id)
    message = "当前可正常取消。"
    if data.restriction_days_if_cancelled is not None:
        message = "本次取消会计为临期取消，并触发预约限制。"
    elif data.is_late_cancel:
        message = "本次会记为临期取消，请确认。"
    response.headers["Cache-Control"] = "no-store"
    return {"code": 0, "message": message, "data": data}


# 顾客确认取消时重验预览条件，在一个事务中保存状态、历史和限制。
@customer_router.post("/{booking_id}/cancel", response_model=ApiResponse[AppointmentDetailRead],
                     summary="取消本人预约", description="微信顾客选择原因、确认影响后提交，成功释放预约名额。")
async def cancel_customer_booking(
    data: CustomerCancellationSave, booking_id: int = Path(ge=1), user: User = Depends(get_current_wechat_user),
    db: AsyncSession = Depends(get_db),
):
    detail = await customer_booking.cancel_booking(db, user.id, user.token_version, booking_id, data)
    return {"code": 0, "message": "预约已取消。", "data": detail}


# 顾客打开改约选时，按原预约快照生成可选时间。
@customer_router.get("/{booking_id}/time-slots", response_model=ApiResponse[TimeSlotsRead],
                    summary="查询本人改约时间", description="微信顾客打开改约选时页，按原服务与缓冲生成时间卡片。")
async def list_reschedule_slots(
    booking_id: int = Path(ge=1), day: Date = Query(alias="date"),
    user: User = Depends(get_current_wechat_user), db: AsyncSession = Depends(get_db),
):
    data = await customer_booking.reschedule_slots(db, user.id, booking_id, day)
    return {"code": 0, "message": "查询成功。", "data": data}


# 顾客确认改约时原子替换旧占用，同一改约请求重试返回当前结果。
@customer_router.post("/{booking_id}/reschedule", response_model=ApiResponse[AppointmentDetailRead],
                     summary="改约本人预约", description="微信顾客确认新时间，成功后保留原预约编号并更新占用。")
async def reschedule_customer_booking(
    data: BookingReschedule, response: Response, booking_id: int = Path(ge=1),
    user: User = Depends(get_current_wechat_user), db: AsyncSession = Depends(get_db),
):
    detail = await customer_booking.reschedule_booking(db, user.id, user.token_version, booking_id, data)
    response.headers["Cache-Control"] = "no-store"
    return {"code": 0, "message": "预约时间已确认。", "data": detail}


# 查询门店预约列表：PC预约列表和小程序工作台按预约编号、关键词、日期、状态、告知结果或待处理事项分页查询。
@admin_router.get("", response_model=ApiResponse[PageData[AdminBookingRead]],
                  summary="查询门店预约列表", description="管理员、运营可用。支持按预约编号、项目名称、顾客昵称及待处理事项筛选，不返回完整电话。")
async def list_admin_bookings(
    day: Date | None = Query(None, alias="date"), status: AdminBookingStatus | None = Query(None),
    customer_notification_status: CustomerNotificationStatus | None = Query(None),
    pending_action: PendingBookingAction | None = Query(None),
    booking_id: int | None = Query(None, ge=1, le=2147483647, description="精确匹配预约编号。"),
    keyword: str = Query("", max_length=50, description="项目名称快照或顾客昵称包含文本，空白表示不筛选。"),
    offset: int = Query(0, ge=0, le=1000000), limit: int = Query(20, ge=1, le=200),
    db: AsyncSession = Depends(get_db), _staff: tuple[User, str] = Depends(get_booking_staff),
):
    day_start = day_end = None
    if day is not None:
        # 先定位门店时区的本日日界，再转换成库内UTC条件。
        local_start = datetime.combine(day, time(), tzinfo=booking.BOOKING_ZONE)
        if day > Date.min:
            day_start = booking.to_utc(local_start)
        # 日期的最大值没有下一天；仍可正常返回这个范围内的记录。
        if day < Date.max:
            day_end = booking.to_utc(local_start + timedelta(days=1))
    rows, total = await crud.list_admin_bookings(
        db, day_start=day_start, day_end=day_end, status=status,
        notification_status=customer_notification_status, pending_action=pending_action, booking_id=booking_id,
        keyword=keyword.strip(), now=booking.to_utc(booking.now_in_store()), offset=offset, limit=limit,
    )
    items = [
        AdminBookingRead.model_validate(appointment).model_copy(update={
            "status": display_status, "customer_notification_status": notification,
        })
        for appointment, notification, display_status in rows
    ]
    return {"code": 0, "message": "查询成功。",
            "data": {"items": items, "total": total, "offset": offset, "limit": limit}}


# 查询管理详情：PC与小程序预约详情读取本单电话快照、预约状态和操作记录。
@admin_router.get("/{booking_id}", response_model=ApiResponse[AdminBookingDetailRead],
                  summary="查看门店预约详情", description="管理员、运营可用。用于PC和小程序查看预约详情，包含本单的联系电话快照。")
async def read_admin_booking(
    booking_id: int = Path(ge=1), db: AsyncSession = Depends(get_db),
    _staff: tuple[User, str] = Depends(get_booking_staff),
):
    appointment = await crud.get_booking(db, booking_id)
    if appointment is None:
        raise BusinessError(ErrorCode.BOOKING_NOT_FOUND)
    events = await crud.list_booking_events(db, booking_id)
    triggered = await control_crud.has_triggered_restriction(db, booking_id)
    return {"code": 0, "message": "查询成功。", "data": booking_admin_detail(appointment, events, triggered=triggered)}


# 门店取消与补记：PC与小程序详情提交原因和告知结果，补记时只提交已通知。
@admin_router.post("/{booking_id}/cancel", response_model=ApiResponse[AdminBookingDetailRead],
                   summary="门店取消预约或补记告知", description="管理员、运营可用。PC和小程序详情首次取消提交原因及告知结果，补记仅提交已通知。")
async def cancel_admin_booking(
    data: StoreCancellationSave, booking_id: int = Path(ge=1), db: AsyncSession = Depends(get_db),
    staff: tuple[User, str] = Depends(get_booking_staff),
):
    actor, audience = staff
    detail = await save_store_cancellation(db, booking_id, actor.id, actor.token_version, audience, data)
    message = "告知结果已记录。" if data.cancellation_reason is None else "预约已取消。"
    return {"code": 0, "message": message, "data": detail}

# 快捷查码：「我的」和工作台的到店签到弹层通过六位码查找可签到预约。
@admin_router.post(
    "/check-in-candidates", response_model=ApiResponse[list[BookingCheckInCandidateRead]],
    summary="查找可签到的预约", description="管理员、运营可用。按六位码返回候选，账号每60秒最多查询20次。",
)
async def lookup_admin_check_in(
    data: BookingCheckInCode, response: Response, db: AsyncSession = Depends(get_db),
    staff: tuple[User, str] = Depends(get_booking_staff),
):
    actor, audience = staff
    candidates = await lookup_check_in_candidates(db, actor.id, actor.token_version, audience, data.check_in_code)
    response.headers["Cache-Control"] = "no-store"
    return {"code": 0, "message": "查询成功。", "data": candidates}


# 到店签到：PC、小程序预约详情输入六位码，快捷入口还提交核对过的时间。
@admin_router.post("/{booking_id}/check-in", response_model=ApiResponse[AdminBookingDetailRead],
                   summary="到店签到", description="管理员、运营可用。限预约当天、服务结束前签到，核对六位码；快捷入口同时校验查码时的开始时间。")
async def check_in_admin_booking(
    data: BookingCheckIn, booking_id: int = Path(ge=1), db: AsyncSession = Depends(get_db),
    staff: tuple[User, str] = Depends(get_booking_staff),
):
    actor, audience = staff
    detail = await check_in_booking(
        db, booking_id, actor.id, actor.token_version, audience, data.check_in_code, data.expected_start_at,
    )
    return {"code": 0, "message": "已签到。", "data": detail}


# 完成服务：正常完成可省略请求体，漏签到时由运营填写完成备注。
@admin_router.post("/{booking_id}/complete", response_model=ApiResponse[AdminBookingDetailRead],
                   summary="完成服务", description="管理员、运营可用。已签到直接完成，未签到必填完成备注。")
async def complete_admin_booking(
    booking_id: int = Path(ge=1), data: BookingComplete | None = Body(default=None),
    db: AsyncSession = Depends(get_db), staff: tuple[User, str] = Depends(get_booking_staff),
):
    actor, audience = staff
    note = data.completion_note if data is not None else None
    detail = await complete_booking(db, booking_id, actor.id, actor.token_version, audience, note)
    return {"code": 0, "message": "服务已完成。", "data": detail}


# PC 和小程序预约详情核实未到店后标记爽约，按保存的服务结束时刻校验。
@admin_router.post("/{booking_id}/no-show", response_model=ApiResponse[AdminBookingDetailRead],
                   summary="标记爽约", description="管理员、运营可用。PC 或小程序预约详情确认时段已结束且顾客未到店后提交。")
async def mark_admin_no_show(
    booking_id: int = Path(ge=1), db: AsyncSession = Depends(get_db),
    staff: tuple[User, str] = Depends(get_booking_staff),
):
    actor, audience = staff
    detail = await mark_no_show(db, booking_id, actor.id, actor.token_version, audience)
    return {"code": 0, "message": "已记录爽约。", "data": detail}


# PC 和小程序预约详情核实误标后修正状态，并重算受影响的当前限制。
@admin_router.post("/{booking_id}/no-show-correction", response_model=ApiResponse[AdminBookingDetailRead],
                   summary="更正误标爽约", description="管理员、运营可用。PC 或小程序预约详情选择实际完成或取消，并填写内部依据。")
async def correct_admin_no_show(
    data: BookingNoShowCorrection, booking_id: int = Path(ge=1), db: AsyncSession = Depends(get_db),
    staff: tuple[User, str] = Depends(get_booking_staff),
):
    actor, audience = staff
    detail = await correct_no_show(db, booking_id, actor.id, actor.token_version, audience, data)
    return {"code": 0, "message": "爽约结果已更正。", "data": detail}

"""账号管理路由：仅管理员可以创建和查看账号、授予或收回运营权限及启停账号。"""

from typing import Literal

from error_codes import BusinessError, ErrorCode, InputError
from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from crud import appointment, booking_control, user as crud
from db.connection import get_db
from schemas.response import ApiResponse, PageData, ERROR_RESPONSES
from models.user import User
from routers.dependencies import require_admin
from schemas.auth import UserRead
from schemas.appointment import CustomerBookingHistoryRead, CustomerBookingHistoryResult
from schemas.booking_control import RestrictionRead
from schemas.user import PasswordReset, UserAccessUpdate, UserCreate, UserListItem
from schemas.wechat_profile import mask_phone
from security import hash_password, normalize_username, validate_password
from services import auth as auth_service
import audit


# 统一检查管理员身份，运营不能通过直接请求URL绕过权限。
router = APIRouter(responses=ERROR_RESPONSES,
    prefix="/api/admin/users", tags=["账号管理"],
    dependencies=[Depends(require_admin)],
)


# 查询账号列表：用于PC账号管理，按编号、昵称和登录方式定位目标账号。
@router.get(
    "", response_model=ApiResponse[PageData[UserListItem]], summary="获取后台账号列表（仅管理员）",
    description="使用场景：PC账号管理。按账号编号、昵称或登录方式查找微信和后台账号，结果按编号升序分页。仅已改密的管理员可用。",
)
async def list_users(
    response: Response,
    offset: int = Query(0, ge=0, le=1000000), limit: int = Query(20, ge=1, le=100),
    user_id: int | None = Query(None, ge=1, le=2147483647, description="精确匹配账号编号"),
    keyword: str = Query("", max_length=50, description="按当前昵称包含匹配，空白视为未提供"),
    login_type: Literal["wechat", "password"] | None = Query(
        None, description="wechat按是否保存OpenID筛选，password按是否设置后台登录名筛选，省略查全部",
    ),
    db: AsyncSession = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    users, total = await crud.list_users(
        db, offset, limit, user_id=user_id, keyword=keyword.strip(), login_type=login_type,
    )
    items = [
        UserListItem(
            **UserRead.model_validate(user).model_dump(),
            display_name=user.display_name,
            has_wechat_identity=user.wechat_openid is not None,
            booking_phone_masked=mask_phone(user.booking_phone),
        )
        for user in users
    ]
    return {
        "code": 0,
        "message": "查询成功。",
        "data": {
            "items": items,
            "total": total,
            "offset": offset,
            "limit": limit,
        },
    }


# 顾客档案只查有微信身份的账号；直接请求其他账号同样返回找不到顾客。
async def require_customer(user_id: int = Path(ge=1, le=2147483647), db: AsyncSession = Depends(get_db)):
    user = await crud.get_user(db, user_id)
    if user is None or user.wechat_openid is None:
        raise BusinessError(ErrorCode.USER_NOT_FOUND)
    return user


# 按顾客查预约，再用预约编号复用管理详情。
@router.get("/{user_id}/booking-history", response_model=ApiResponse[PageData[CustomerBookingHistoryRead]],
            summary="查询顾客预约历史（仅管理员）", description="PC 顾客档案分页，按预约时间及预约编号倒序。取消结果由对应预约事件判断。")
async def list_customer_booking_history(
    response: Response, result: CustomerBookingHistoryResult | None = Query(None),
    offset: int = Query(0, ge=0, le=1000000), limit: int = Query(20, ge=1, le=100),
    customer: User = Depends(require_customer), db: AsyncSession = Depends(get_db),
):
    rows, total = await appointment.list_customer_booking_history(db, customer.id, result, offset, limit)
    items = [
        CustomerBookingHistoryRead(
            id=row.id, service_name_snapshot=row.service_name_snapshot, start_at=row.start_at, end_at=row.end_at,
            status=row.status, customer_notification_status=notification, cancellation_kind=kind,
        )
        for row, notification, kind in rows
    ]
    response.headers["Cache-Control"] = "no-store"
    return {"code": 0, "message": "查询成功。",
            "data": PageData[CustomerBookingHistoryRead](items=items, total=total, offset=offset, limit=limit)}


# 按顾客查看全部限制记录，保留已到期和已解除的原时间。
@router.get("/{user_id}/restriction-history", response_model=ApiResponse[PageData[RestrictionRead]],
            summary="查询顾客限制历史（仅管理员）", description="PC 顾客档案分页，含已到期、已解除限制，按生效时间及限制编号倒序。")
async def list_customer_restriction_history(
    response: Response, offset: int = Query(0, ge=0, le=1000000), limit: int = Query(20, ge=1, le=100),
    customer: User = Depends(require_customer), db: AsyncSession = Depends(get_db),
):
    rows, total = await booking_control.list_customer_restriction_history(db, customer.id, offset, limit)
    items = [
        RestrictionRead(
            id=row.id, user_id=row.user_id, booking_id=booking_id, source_type=row.source_type,
            starts_at=row.starts_at, expires_at=row.expires_at, released_at=row.released_at,
            released_by_user_id=row.released_by_user_id, release_reason=row.release_reason,
        )
        for row, booking_id in rows
    ]
    response.headers["Cache-Control"] = "no-store"
    return {"code": 0, "message": "查询成功。",
            "data": PageData[RestrictionRead](items=items, total=total, offset=offset, limit=limit)}


# 创建账号：用于管理员准备普通或运营账号，先校验凭据，再计算哈希并保存。
# 使用场景：PC账号管理的「新增运营账号」表单，明确提交operator。
@router.post("", response_model=ApiResponse[UserRead], status_code=201, summary="管理员创建账号（仅管理员）", description="使用场景：PC账号管理的新增运营账号表单。创建独立密码账号，首次登录须改密。接口仍支持创建普通账号。")
async def create_user(data: UserCreate, db: AsyncSession = Depends(get_db), actor: User = Depends(require_admin)):
    try:
        username = normalize_username(data.username)
        password = data.password.get_secret_value()
        validate_password(password)
    except InputError as exc:
        # 和登录共用规则，错误不包含原始密码；不会对密码去空格或改大小写。
        raise BusinessError(exc.code) from None
    # 哈希计算放入线程池，不阻塞异步接口处理其他请求；数据库只保存哈希。
    password_hash = await run_in_threadpool(hash_password, password)
    user = await crud.create_user(db, username, password_hash, data.role)
    audit.record("create_user", actor.id, user.id, "success")
    return {"code": 0, "message": "账号已创建。", "data": user}


# 更新账号访问权限：用于管理员授权、撤权和启停，管理员账号不允许在此修改。
# 使用场景：PC后台账号授权、撤权及启停表单；只改角色和状态，不自动开通密码登录或绑定微信。
@router.put("/{user_id}/access", response_model=ApiResponse[UserRead], summary="设置账号权限及启停（仅管理员）", description="使用场景：PC后台账号授权、撤权及启停表单。角色和启停分别可选，省略保留，{}返回当前资料；实际变化时撤销旧令牌。需管理员后台凭证。")
async def update_user_access(
    data: UserAccessUpdate, user_id: int = Path(ge=1, le=2147483647),
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_admin),
):
    user = await crud.get_user(db, user_id)
    if user is None:
        raise BusinessError(ErrorCode.USER_NOT_FOUND)
    # 保护现有管理员，避免误操作撤掉自己的权限；不按固定id判断管理员。
    if user.role == "admin":
        raise BusinessError(ErrorCode.ADMIN_ACCESS_PROTECTED)
    user = await crud.update_user_access(db, user, data)
    audit.record("update_access", actor.id, user.id, "success")
    return {"code": 0, "message": "账号权限已保存。", "data": user}


# 重置非管理员密码：需要管理员JWT及管理员自己的当前密码，目标下次登录须改密。
# 使用场景：PC后台重置非管理员账号密码确认框；需管理员本人密码，不代替微信绑定或密码登录开通流程。
@router.post("/{user_id}/reset-password", response_model=ApiResponse[None], summary="管理员重置账号密码（仅管理员）", description="使用场景：PC后台重置非管理员账号密码确认框；需管理员本人密码，不代替微信绑定或密码登录开通流程。")
async def reset_password(
    data: PasswordReset, user_id: int = Path(ge=1, le=2147483647),
    actor: User = Depends(require_admin), db: AsyncSession = Depends(get_db),
):
    await auth_service.reset_password(
        db, actor.id, actor.token_version, user_id,
        data.admin_password.get_secret_value(), data.temporary_password.get_secret_value(),
    )
    return {"code": 0, "message": "密码已重置，目标账号下次登录必须先修改临时密码。", "data": None}

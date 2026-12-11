"""微信认证接口：提供微信登录、续期、查询本人、退出和账号注销。"""

from services import profile as profile_service

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, Header, Response
from fastapi.security.utils import get_authorization_scheme_param
from sqlalchemy.ext.asyncio import AsyncSession

from db.connection import get_db
from error_codes import BusinessError, ErrorCode
from models.user import User
from routers.dependencies import (
    get_current_wechat_identity, get_current_wechat_user,
)
from schemas.appointment import format_booking_datetime
from services import booking
from schemas.auth import WechatAccountClosure, WechatLogin, WechatTokenResponse, WechatUserRead
from schemas.response import ApiResponse, ERROR_RESPONSES
from schemas.wechat_profile import mask_phone
from security import WECHAT_AUDIENCE, decode_access_token_claims, issue_wechat_access_token, require_jwt_config
from services import account_closure, media, retained_restrictions
from services import wechat_auth as wechat_service


router = APIRouter(
    prefix="/api/wechat/auth", tags=["微信认证"], responses=ERROR_RESPONSES,
)


# 自动登录时只把旧令牌用作身份和版本证明，访问业务仍必须持有效令牌。
def previous_login_identity(authorization: str | None) -> tuple[int, int] | None:
    if authorization is None:
        return None
    scheme, token = get_authorization_scheme_param(authorization)
    if scheme.lower() == "bearer" and token:
        try:
            user_id, version, claims = decode_access_token_claims(
                token, audience=WECHAT_AUDIENCE, verify_expiry=False,
            )
            if type(claims["exp"]) is int:
                return user_id, version
        except jwt.InvalidTokenError:
            pass
    raise BusinessError(ErrorCode.TOKEN_INVALID, headers={"WWW-Authenticate": "Bearer"})


# 微信登录：核验新临时码，主动登录可建号，自动登录只恢复原账号。
# 使用场景：小程序“我的”主动登录、快捷登录，以及重新打开小程序后自动恢复旧会话。
@router.post(
    "/login", response_model=ApiResponse[WechatTokenResponse], summary="微信登录",
    openapi_extra={"security": [{}, {"WeChatBearer": []}]},
    description="使用场景：小程序主动或快捷登录时只提交新临时码，可为新顾客建号。"
                "重开自动登录时额外携带旧微信Bearer，只恢复原账号并检查撤销状态。",
)
async def login(
    data: WechatLogin, db: AsyncSession = Depends(get_db),
    authorization: str | None = Header(default=None, include_in_schema=False),
):
    require_jwt_config()
    previous = previous_login_identity(authorization)
    user = await wechat_service.login(db, data.code.get_secret_value(), previous_identity=previous)
    access_token, expires_in = issue_wechat_access_token(user.id, user.token_version)
    token = WechatTokenResponse(access_token=access_token, expires_in=expires_in)
    return {"code": 0, "message": "登录成功。", "data": token}


# 续期沿用签发给旧令牌的账号版本，退出与续签并发时也无法取得未撤销的新版本。
# 使用场景：微信小程序的受保护请求临近令牌到期时，在后台异步续签。
@router.post(
    "/renew", response_model=ApiResponse[WechatTokenResponse], summary="续期微信登录",
    description="使用场景：小程序受保护的查询、资料保存或上传发现令牌临近到期时异步调用。需有效微信Bearer，无请求体。"
                "延续本次会话的最晚到期时间，无法延长时返回当前令牌及其剩余秒数。",
)
async def renew(identity: tuple[User, str, dict] = Depends(get_current_wechat_identity)):
    user, old_token, claims = identity
    access_token, expires_in = issue_wechat_access_token(user.id, claims["ver"], previous=(old_token, claims))
    token = WechatTokenResponse(access_token=access_token, expires_in=expires_in)
    message = "当前登录仍有效。" if access_token == old_token else "登录已续期。"
    return {"code": 0, "message": message, "data": token}


# 查询微信本人：复用当前状态与版本检查，按白名单返回内部ID及角色，不返回微信标识。
# 使用场景：微信登录后及持有有效会话进入“我的”时，读取身份和脱敏电话；预约确认页后续复用。
@router.get(
    "/me", response_model=ApiResponse[WechatUserRead], summary="获取当前微信账号",
    description="使用场景：小程序登录后及持有效会话进入“我的”时读取本人身份和脱敏电话。预约确认页后续复用。仅接受当前账号的微信令牌。",
)
async def read_me(user: User = Depends(get_current_wechat_user), db: AsyncSession = Depends(get_db)):
    data = await profile_service.profile_payload(db, user)
    now = booking.to_utc(booking.now_in_store())
    restricted_until = await retained_restrictions.booking_restricted_until(db, user, now)
    data.update({
        "role": user.role, "is_active": user.is_active,
        "booking_phone_masked": mask_phone(user.booking_phone),
        "booking_restricted_until": format_booking_datetime(restricted_until) if restricted_until is not None else None,
    })
    return {"code": 0, "message": "查询成功。", "data": data}


# 微信退出：复用当前账号行锁及token_version，提交后原微信凭证全部失效。
# 使用场景：小程序退出登录按钮；前端成功后清除本地令牌，不自动重新微信登录。
@router.post(
    "/logout", response_model=ApiResponse[None], summary="退出微信登录",
    description="使用场景：小程序“我的”退出按钮。撤销该账号所有旧JWT，成功后前端清除本地令牌和本人资料。",
)
async def logout(user: User = Depends(get_current_wechat_user), db: AsyncSession = Depends(get_db)):
    await wechat_service.logout(db, user.id, user.token_version)
    return {"code": 0, "message": "已退出，此账号所有设备需要重新登录。", "data": None}


# 注销页点「继续注销」时检查本人能否注销，不申请微信临时码，也不修改数据。
@router.get(
    "/account-closure", response_model=ApiResponse[None], summary="检查微信顾客注销条件",
    description="使用场景：小程序注销页点继续注销后、弹出最终确认前。只读核对本人身份及未结预约，无请求体。",
)
async def check_account_closure(
    response: Response, user: User = Depends(get_current_wechat_user), db: AsyncSession = Depends(get_db),
):
    now = booking.to_utc(booking.now_in_store())
    await account_closure.check_eligibility(db, user, now)
    response.headers["Cache-Control"] = "no-store"
    return {"code": 0, "message": "可以继续注销。", "data": None}


# 注销微信顾客账号：用于小程序隐私设置的最终确认，提交后再清理OSS头像。
@router.post(
    "/account-closure", response_model=ApiResponse[None], summary="注销微信顾客账号",
    description="使用场景：小程序注销页二次确认。提交当前微信的新临时码，后端按预约状态和服务结束时间核对注销条件。",
)
async def close_account(data: WechatAccountClosure, background_tasks: BackgroundTasks,
                        user: User = Depends(get_current_wechat_user), db: AsyncSession = Depends(get_db)):
    cleanup_ids = await account_closure.close_account(db, user.id, user.token_version, data.code.get_secret_value())
    media.schedule_cleanup(background_tasks, db, cleanup_ids)
    return {"code": 0, "message": "账号已注销。", "data": None}

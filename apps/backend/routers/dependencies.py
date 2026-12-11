"""接口依赖：区分后台与微信JWT，复用账号状态和版本检查。"""

from error_codes import BusinessError, ErrorCode
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, OAuth2PasswordBearer
import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from crud.user import get_user
from db.connection import get_db
from models.user import User
from services.wechat_auth import check_wechat_binding
from services.booking_management import check_booking_staff
from security import AUDIENCE, WECHAT_AUDIENCE, decode_access_token_claims
import audit


# Swagger的Authorize使用同一个表单登录接口；实际令牌签发、验证由本项目负责。
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/admin/auth/login", auto_error=False)


# 提取登录凭证：先于数据库依赖拒绝缺少Bearer的请求，保持原401检查顺序。
def require_bearer_token(token: str | None = Depends(oauth2_scheme)) -> str:
    if not token:
        raise BusinessError(ErrorCode.AUTH_REQUIRED, headers={"WWW-Authenticate": "Bearer"})
    return token


# 读取当前账号及已核验用途：只尝试调用方明确允许的用途，不信任未经验证的JWT内容。
async def get_token_identity(token: str, db: AsyncSession, *, audiences: tuple[str, ...]) -> tuple[User, str, dict]:
    for audience in audiences:
        try:
            user_id, token_version, claims = decode_access_token_claims(token, audience=audience)
            break
        except jwt.InvalidTokenError:
            continue
    # for后的else只在没有break时执行：所有允许的用途都未通过验证。
    else:
        audit.record("token_check", None, None, "invalid")
        raise BusinessError(ErrorCode.TOKEN_INVALID, headers={"WWW-Authenticate": "Bearer"}) from None
    user = await get_user(db, user_id)
    if user is None or not user.is_active:
        existing_id = user.id if user is not None else None
        audit.record("token_check", existing_id, existing_id, "inactive_or_missing")
        raise BusinessError(ErrorCode.ACCOUNT_UNAVAILABLE, headers={"WWW-Authenticate": "Bearer"})
    if user.token_version != token_version:
        audit.record("token_check", user_id, user_id, "revoked")
        raise BusinessError(ErrorCode.TOKEN_REVOKED, headers={"WWW-Authenticate": "Bearer"})
    return user, audience, claims


# 读取单一用途账号：后台和微信专属接口继续只接受各自用途，不因共享预约而互相开放。
async def get_token_user(token: str, db: AsyncSession, *, audience: str) -> User:
    user, _, _ = await get_token_identity(token, db, audiences=(audience,))
    return user


# 获取当前后台账号：保留原后台JWT和角色限制，原管理接口不接收微信凭证。
async def get_current_user(token: str = Depends(require_bearer_token), db: AsyncSession = Depends(get_db)) -> User:
    user = await get_token_user(token, db, audience=AUDIENCE)
    if user.role not in {"admin", "operator"}:
        raise BusinessError(ErrorCode.BACKEND_ACCESS_DENIED)
    return user


# 检查已完成改密：后台业务使用这一层，本人查询、改密和退出只校验身份，避免改密被自己挡住。
def require_password_changed(user: User = Depends(get_current_user)) -> User:
    if user.must_change_password:
        raise BusinessError(ErrorCode.PASSWORD_CHANGE_REQUIRED)
    return user


# 检查管理员身份：用于修改门店和管理账号，运营不能调用这些专属接口。
def require_admin(user: User = Depends(require_password_changed)) -> User:
    # Depends复用上面的身份检查，再追加角色限制；不能信任前端传来的role。
    if user.role != "admin":
        raise BusinessError(ErrorCode.ADMIN_REQUIRED)
    return user


# Swagger新增独立的微信Bearer输入框；不改变原后台OAuth用户名密码授权框。
wechat_bearer_scheme = HTTPBearer(
    scheme_name="WeChatBearer", auto_error=False,
    description="微信联调：粘贴微信登录接口data.access_token的值，无需填写Bearer前缀。",
)


# 提取微信凭证：缺少或使用错误认证方式时先返回401，不进入数据库查询。
def require_wechat_token(credentials: HTTPAuthorizationCredentials | None = Depends(wechat_bearer_scheme)) -> str:
    if credentials is None:
        raise BusinessError(ErrorCode.AUTH_REQUIRED, headers={"WWW-Authenticate": "Bearer"})
    return credentials.credentials


# 微信本人和续期共用身份校验，续期同时需要原令牌及已验签字段。
async def get_current_wechat_identity(
    token: str = Depends(require_wechat_token), db: AsyncSession = Depends(get_db),
) -> tuple[User, str, dict]:
    user, _, claims = await get_token_identity(token, db, audiences=(WECHAT_AUDIENCE,))
    check_wechat_binding(user)
    return user, token, claims


# 获取当前微信账号：用于本人查询、资料编辑及退出。
async def get_current_wechat_user(identity: tuple[User, str, dict] = Depends(get_current_wechat_identity)) -> User:
    return identity[0]


# 提取预约管理凭据：后台OAuth或微信Bearer共用同一Authorization请求头。
def require_booking_staff_token(
    backend_token: str | None = Depends(oauth2_scheme),
    wechat_credentials: HTTPAuthorizationCredentials | None = Depends(wechat_bearer_scheme),
) -> str:
    token = backend_token
    if token is None and wechat_credentials is not None:
        token = wechat_credentials.credentials
    if not token:
        raise BusinessError(ErrorCode.AUTH_REQUIRED, headers={"WWW-Authenticate": "Bearer"})
    return token


# 获取预约管理身份：PC和微信运营共用，检查账号当前角色。
async def get_booking_staff(
    token: str = Depends(require_booking_staff_token), db: AsyncSession = Depends(get_db),
) -> tuple[User, str]:
    user, audience, _ = await get_token_identity(token, db, audiences=(AUDIENCE, WECHAT_AUDIENCE))
    check_booking_staff(user, user.token_version, audience)
    return user, audience


# 敏感预约处理：更正、解除和重置需要实际管理员角色，两种已验证凭证共用。
def get_booking_admin(staff: tuple[User, str] = Depends(get_booking_staff)) -> tuple[User, str]:
    user, _ = staff
    if user.role != "admin":
        raise BusinessError(ErrorCode.ADMIN_REQUIRED)
    return staff

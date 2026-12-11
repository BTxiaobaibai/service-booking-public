"""认证基础：校验密码凭据、计算哈希，按固定用途签发和验证后台及微信JWT。"""

from error_codes import BusinessError, ErrorCode, InputError
from datetime import datetime, timezone
import re
import secrets

import jwt
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError

from config import app_config


# 使用成熟的Argon2id实现；随机盐及参数保存在哈希字符串中，无须另建salt字段。
password_hasher = PasswordHash.recommended()
ALGORITHM = "HS256"
AUDIENCE = "service-booking-admin"
# 用途标签区分两种凭证；后台默认值不变，微信接口显式指定微信用途。
WECHAT_AUDIENCE = "service-booking-wechat"
# 不存在的账号也执行一次哈希验证，减少通过耗时猜测账号是否存在的机会。
DUMMY_HASH = password_hasher.hash(secrets.token_urlsafe(32))


# 校验并统一用户名：用于初始化、创建、恢复及后台登录，保持同一账号格式。
def normalize_username(username: str) -> str:
    """用户名限定ASCII字母、数字和下划线；统一小写，不静默删除空格。"""
    if re.fullmatch(r"[A-Za-z0-9_]{3,32}", username) is None:
        raise InputError(ErrorCode.USERNAME_INVALID)
    return username.lower()


# 检查密码长度：用于初始化、登录、改密及重置，不改变用户输入的密码内容。
def validate_password(password: str):
    """检查口令长度，不截断密码，不去掉空格；报错不包含输入的密码。"""
    if not 15 <= len(password) <= 128:
        raise InputError(ErrorCode.PASSWORD_LENGTH_INVALID)


# 生成密码哈希：用于初始化、创建、改密及重置，保存计算结果而不是明文。
def hash_password(password: str) -> str:
    """单向哈希用于保存；不能用普通字符串相等比较代替密码库的verify。"""
    return password_hasher.hash(password)


# 校验登录密码：用于后台登录，判断输入密码是否匹配数据库中的哈希。
def verify_password(password: str, password_hash: str) -> bool:
    """验证失败返回False；未知哈希格式也拒绝，不把数据库内容返回给调用者。"""
    try:
        return password_hasher.verify(password, password_hash)
    except (UnknownHashError, ValueError):
        return False


# 生成下一令牌版本：用于账号状态更新，达到INT上限时拒绝回绕，避免旧JWT复活。
def next_token_version(version: int) -> int:
    if version >= 2147483647:
        raise BusinessError(ErrorCode.TOKEN_VERSION_EXHAUSTED)
    return version + 1


# 检查签名密钥：用于登录、签发和验证JWT，缺少配置时停止认证操作。
def require_jwt_config():
    """认证接口无有效密钥就关闭；不影响已有门店接口，不用空密钥或默认密钥签名。"""
    if len(app_config.JWT_SECRET_KEY.encode("utf-8")) < 32:
        raise BusinessError(ErrorCode.AUTH_NOT_CONFIGURED)


# 对后台或微信签好的字段统一签名，签发者决定用途和两个有效期。
def _encode_access_token(user_id: int, token_version: int, audience: str, now: int, expiry: int,
                         *, session_expires_at: int | None = None) -> str:
    require_jwt_config()
    claims = {"sub": str(user_id), "ver": token_version, "aud": audience, "iat": now, "exp": expiry}
    if session_expires_at is not None:
        claims["session_expires_at"] = session_expires_at
    return jwt.encode(claims, app_config.JWT_SECRET_KEY, algorithm=ALGORITHM)


# 签发登录凭证：后台按单枚有效期签发，微信用途同时设置会话最晚到期时间。
def create_access_token(user_id: int, token_version: int = 0, *, audience: str = AUDIENCE) -> str:
    if audience == WECHAT_AUDIENCE:
        token, _ = issue_wechat_access_token(user_id, token_version)
        return token
    now = int(datetime.now(timezone.utc).timestamp())
    expiry = now + app_config.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    return _encode_access_token(user_id, token_version, audience, now, expiry)


# 微信登录或续期签发令牌和实际剩余秒数，续签继承旧令牌中已验签的截止时间。
def issue_wechat_access_token(user_id: int, token_version: int, *,
                              previous: tuple[str, dict] | None = None) -> tuple[str, int]:
    now = int(datetime.now(timezone.utc).timestamp())
    deadline = now + app_config.WECHAT_SESSION_MAX_HOURS * 3600
    if previous is not None:
        old_token, claims = previous
        deadline = claims.get("session_expires_at")
        old_expiry = claims["exp"]
        if type(deadline) is not int or type(old_expiry) is not int or not now < old_expiry <= deadline:
            raise BusinessError(ErrorCode.TOKEN_INVALID, headers={"WWW-Authenticate": "Bearer"})
    expiry = min(now + app_config.ACCESS_TOKEN_EXPIRE_MINUTES * 60, deadline)
    if previous is not None and expiry <= old_expiry:
        return old_token, old_expiry - now
    token = _encode_access_token(
        user_id, token_version, WECHAT_AUDIENCE, now, expiry, session_expires_at=deadline,
    )
    return token, expiry - now


# 验证登录凭证并带回签名内容，供微信续期读取旧版次和截止时间。
def decode_access_token_claims(token: str, *, audience: str,
                               verify_expiry: bool = True) -> tuple[int, int, dict]:
    """固定算法、指定用途及版本格式；身份依赖再比对数据库版本，拒绝旧JWT。"""
    require_jwt_config()
    payload = jwt.decode(
        token, app_config.JWT_SECRET_KEY, algorithms=[ALGORITHM], audience=audience,
        options={"require": ["sub", "ver", "aud", "iat", "exp"], "strict_aud": True, "verify_exp": verify_expiry},
    )
    # sub按JWT约定使用字符串；只接受当前INT主键的正整数，不接受姓名或角色冒充ID。
    subject = payload["sub"]
    if not isinstance(subject, str) or re.fullmatch(r"[1-9][0-9]{0,9}", subject) is None:
        raise jwt.InvalidTokenError("无效的用户标识。")
    user_id = int(subject)
    if user_id > 2147483647:
        raise jwt.InvalidTokenError("无效的用户标识。")
    version = payload["ver"]
    if type(version) is not int or not 0 <= version <= 2147483647:
        raise jwt.InvalidTokenError("无效的令牌版本。")
    return user_id, version, payload


# 返回验证后的身份和版本，供只需要这两项的调用复用。
def decode_access_token(token: str, *, audience: str = AUDIENCE) -> tuple[int, int]:
    user_id, version, _ = decode_access_token_claims(token, audience=audience)
    return user_id, version

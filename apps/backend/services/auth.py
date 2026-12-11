"""认证业务：串联行锁、密码验证、失败冷却、密码更新和令牌作废，不提供公开注册。"""

from datetime import datetime, timedelta, timezone
from math import ceil

from error_codes import BusinessError, ErrorCode, InputError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

import audit
from crud import user as crud
from models.user import User
from security import DUMMY_HASH, hash_password, next_token_version, validate_password, verify_password


LOGIN_WINDOW = timedelta(minutes=10)
LOCK_DURATION = timedelta(minutes=10)
MAX_FAILURES = 5


# 提供后端UTC时间：用于失败窗口和冷却计算，也便于测试精确边界而无需真实等待。
def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# 核对当前账号状态及版本：供两种登录方式的退出事务复用，不附加后台角色条件。
def check_account_state(user: User | None, expected_version: int):
    if user is None or not user.is_active:
        raise BusinessError(ErrorCode.ACCOUNT_UNAVAILABLE, headers={"WWW-Authenticate": "Bearer"})
    if user.token_version != expected_version:
        raise BusinessError(ErrorCode.TOKEN_REVOKED, headers={"WWW-Authenticate": "Bearer"})


# 核对后台事务身份：在公共状态检查后保留原后台角色限制，供退出、改密和重置使用。
def check_identity(user: User | None, expected_version: int):
    check_account_state(user, expected_version)
    if user.role not in {"admin", "operator"}:
        raise BusinessError(ErrorCode.BACKEND_ACCESS_DENIED)


# 清除失败状态：仅用于成功验证、密码重置或过期窗口，不改变账号启停或角色。
def clear_failures(user: User):
    user.login_failed_count = 0
    user.login_window_started_at = None
    user.login_locked_until = None


# 递增账号令牌版本：用于退出、改密、重置和权限变化，禁止溢出后回绕复活旧JWT。
def invalidate_tokens(user: User):
    user.token_version = next_token_version(user.token_version)


# 产生冷却响应：已存在账号达到失败阈值后返回429，Retry-After表示剩余等待秒数。
def throttled(until: datetime, now: datetime):
    return BusinessError(ErrorCode.AUTH_RATE_LIMITED, headers={"Retry-After": str(max(1, ceil((until - now).total_seconds())))})


# 验证密码并维护失败窗口：调用前须锁住账号行，失败计数先提交再返回错误。
async def check_password(db: AsyncSession, user: User, password: str, action: str):
    now = utc_now()
    if user.login_locked_until is not None:
        if now < user.login_locked_until:
            audit.record(action, user.id, user.id, "throttled")
            raise throttled(user.login_locked_until, now)
        clear_failures(user)
    if user.login_window_started_at is None or now >= user.login_window_started_at + LOGIN_WINDOW:
        clear_failures(user)
    valid = await run_in_threadpool(verify_password, password, user.password_hash or DUMMY_HASH)
    if not valid:
        if user.login_window_started_at is None:
            user.login_window_started_at = now
        user.login_failed_count += 1
        if user.login_failed_count >= MAX_FAILURES:
            user.login_locked_until = now + LOCK_DURATION
        # 错误后get_db会回滚未提交事务，因此必须先持久化失败计数，避免限制形同虚设。
        await db.commit()
        audit.record(action, user.id, user.id, "bad_password")
        if user.login_locked_until is not None:
            raise throttled(user.login_locked_until, now)
        raise BusinessError(ErrorCode.INVALID_CREDENTIALS, context=action, headers={"WWW-Authenticate": "Bearer"})
    clear_failures(user)


# 检查新密码规则：用于本人改密、管理员重置和离线恢复，错误不附带密码内容。
def check_new_password(password: str):
    try:
        validate_password(password)
    except InputError as exc:
        raise BusinessError(exc.code) from None


# 保存新密码相关状态：调用方持有行锁，在同一次提交中更新哈希、标记、版本及失败状态。
async def replace_password(user: User, new_password: str, must_change: bool):
    check_new_password(new_password)
    if user.password_hash and await run_in_threadpool(verify_password, new_password, user.password_hash):
        raise BusinessError(ErrorCode.PASSWORD_UNCHANGED)
    password_hash = await run_in_threadpool(hash_password, new_password)
    invalidate_tokens(user)
    user.password_hash = password_hash
    user.must_change_password = must_change
    clear_failures(user)


# 处理密码登录：同一账号串行更新失败次数，正确密码也必须满足当前启用状态和后台角色。
async def login(db: AsyncSession, username: str, password: str) -> User:
    user = await crud.lock_user_by_username(db, username)
    if user is None:
        await run_in_threadpool(verify_password, password, DUMMY_HASH)
        audit.record("login", None, None, "bad_credentials")
        # 未知账号不记录失败次数；响应差异可能暴露存在性，留待后续安全版本处理。
        raise BusinessError(ErrorCode.INVALID_CREDENTIALS, headers={"WWW-Authenticate": "Bearer"})
    await check_password(db, user, password, "login")
    await db.commit()
    if not user.is_active or user.role not in {"admin", "operator"}:
        audit.record("login", user.id, user.id, "denied")
        raise BusinessError(ErrorCode.BACKEND_ACCESS_DENIED)
    audit.record("login", user.id, user.id, "success")
    return user


# 处理本人改密：验证当前JWT与旧密码，改密和全端令牌失效原子提交。
async def change_password(db: AsyncSession, user_id: int, version: int, old_password: str, new_password: str):
    check_new_password(new_password)
    users = await crud.lock_users(db, [user_id])
    user = users.get(user_id)
    check_identity(user, version)
    await check_password(db, user, old_password, "change_password")
    await replace_password(user, new_password, False)
    await db.commit()
    audit.record("change_password", user.id, user.id, "success")


# 处理账号级退出：包括临时密码账号，不保存令牌黑名单，递增版本让全端旧JWT失效。
async def logout(db: AsyncSession, user_id: int, version: int):
    users = await crud.lock_users(db, [user_id])
    user = users.get(user_id)
    check_identity(user, version)
    invalidate_tokens(user)
    await db.commit()
    audit.record("logout", user.id, user.id, "success")


# 管理员重置非管理员密码：按ID顺序锁定双方，重新验证管理员密码，不改变目标权限。
async def reset_password(db: AsyncSession, actor_id: int, version: int, target_id: int, admin_password: str, temporary_password: str):
    check_new_password(temporary_password)
    users = await crud.lock_users(db, [actor_id, target_id])
    actor, target = users.get(actor_id), users.get(target_id)
    check_identity(actor, version)
    if actor.role != "admin":
        raise BusinessError(ErrorCode.ADMIN_REQUIRED)
    if actor.must_change_password:
        raise BusinessError(ErrorCode.PASSWORD_CHANGE_REQUIRED)
    if target is None:
        raise BusinessError(ErrorCode.USER_NOT_FOUND)
    if target.role == "admin":
        raise BusinessError(ErrorCode.ADMIN_RESET_PROTECTED)
    await check_password(db, actor, admin_password, "reset_password_verify")
    await replace_password(target, temporary_password, True)
    await db.commit()
    audit.record("reset_password", actor.id, target.id, "success")


class AdminRecoveryRejected(ValueError):
    """离线恢复的目标不符合条件，消息仅包含可直接提示的业务原因。"""


# 离线恢复已有管理员：仅由本地维护脚本调用，不创建账号、不改变角色或启停状态。
async def recover_admin(db: AsyncSession, username: str, new_password: str):
    user = await crud.lock_user_by_username(db, username)
    if user is None or user.role != "admin":
        raise AdminRecoveryRejected("目标账号不存在或不是管理员。只允许恢复已经存在的管理员账号。")
    await replace_password(user, new_password, False)
    await db.commit()
    audit.record("recover_admin", None, user.id, "success")

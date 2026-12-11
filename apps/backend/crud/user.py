"""账号读写：提供密码及微信身份查询、账号行锁，以及管理员初始化和权限维护。"""

from error_codes import BusinessError, ErrorCode
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User
from schemas.user import UserAccessUpdate
from security import next_token_version


# 按ID查询账号：用于JWT身份核验后，读取账号当前状态和角色。
async def get_user(db: AsyncSession, user_id: int) -> User | None:
    """按主键读取当前状态和角色，不能仅信任JWT中的历史资料。"""
    return await db.get(User, user_id)


# 按用户名查询账号：用于后台登录，取得密码哈希、状态和角色供接口校验。
async def get_user_by_username(db: AsyncSession, username: str) -> User | None:
    """只匹配经过校验的小写用户名；查询参数由ORM绑定，不拼接SQL。"""
    return await db.scalar(select(User).where(User.username == username))


# 锁定登录账号：用于串行维护失败计数，populate_existing刷新同一会话内可能缓存的旧状态。
async def lock_user_by_username(db: AsyncSession, username: str) -> User | None:
    statement = select(User).where(User.username == username).with_for_update().execution_options(populate_existing=True)
    return await db.scalar(statement)


# 按固定ID顺序锁定账号：用于改密及管理员重置，避免两个请求以相反顺序持锁。
async def lock_users(db: AsyncSession, user_ids: list[int]) -> dict[int, User]:
    users = {}
    for user_id in sorted(set(user_ids)):
        statement = select(User).where(User.id == user_id).with_for_update().execution_options(populate_existing=True)
        user = await db.scalar(statement)
        if user is not None:
            users[user_id] = user
    return users


# 分页查询账号：按编号、昵称和登录方式筛选，先统计匹配总数，再按ID分页。
async def list_users(
    db: AsyncSession, offset: int, limit: int, *, user_id: int | None = None,
    keyword: str = "", login_type: str | None = None,
) -> tuple[list[User], int]:
    statement = select(User)
    if user_id is not None:
        statement = statement.where(User.id == user_id)
    if keyword:
        statement = statement.where(User.display_name.contains(keyword, autoescape=True))
    if login_type == "wechat":
        statement = statement.where(User.wechat_openid.is_not(None))
    elif login_type == "password":
        statement = statement.where(User.username.is_not(None))

    total = await db.scalar(select(func.count()).select_from(statement.subquery()))
    statement = statement.order_by(User.id).offset(offset).limit(limit)
    return list(await db.scalars(statement)), total


# 创建普通或运营账号：用于管理员新增账号，仅接收已经校验的用户名和密码哈希。
async def create_user(db: AsyncSession, username: str, password_hash: str, role: str) -> User:
    user = User(username=username, password_hash=password_hash, role=role, is_active=True, must_change_password=True)
    db.add(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        # 只识别用户名唯一约束；其他约束不能误报为重名，回滚后继续抛出。
        await db.rollback()
        message = str(exc.orig)
        mysql_duplicate = exc.orig.args[0] == 1062 and "uq_users_username" in message
        sqlite_duplicate = message.startswith("UNIQUE constraint failed: users.username")
        if mysql_duplicate or sqlite_duplicate:
            raise BusinessError(ErrorCode.USERNAME_EXISTS) from None
        raise
    await db.refresh(user)
    return user


# 保存角色和启停状态：用于管理员授权或撤权，只改明确允许的两个字段。
async def update_user_access(db: AsyncSession, user: User, data: UserAccessUpdate) -> User:
    user = (await lock_users(db, [user.id])).get(user.id)
    if user is None:
        raise BusinessError(ErrorCode.USER_CHANGED)
    if user.role == "admin":
        raise BusinessError(ErrorCode.ADMIN_ACCESS_PROTECTED)
    changes = data.model_dump(exclude_unset=True)
    # 等锁后对比最新资料；空表单、相同值与同请求重试都不重复撤销令牌。
    if any(getattr(user, field) != value for field, value in changes.items()):
        user.token_version = next_token_version(user.token_version)
    for field, value in changes.items():
        setattr(user, field, value)
    await db.commit()
    await db.refresh(user)
    return user


class InitialAdminRejected(ValueError):
    """空账号表初始化被拒绝，消息仅包含可直接提示的业务原因。"""


# 创建首个管理员：供初始化脚本调用，仅在账号空表时保存管理员及密码哈希。
async def create_initial_admin(db: AsyncSession, username: str, password_hash: str) -> User:
    """仅空表允许初始化；不覆盖账号，不提供运行期绕过权限的管理员创建接口。"""
    if await db.scalar(select(User.id).limit(1)) is not None:
        raise InitialAdminRejected("账号表不为空，拒绝重复初始化或覆盖已有账号。")
    # 显式首条id=1，让并发初始化也受主键唯一约束；日常权限判断仍检查role而不是id。
    user = User(id=1, username=username, password_hash=password_hash, role="admin", is_active=True)
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        # 另一次初始化已抢先提交时，回滚本次写入，不把SQL或密码哈希输出给用户。
        await db.rollback()
        raise InitialAdminRejected("账号已存在或初始化发生冲突，未覆盖已有账号。") from None
    await db.refresh(user)
    return user


# 按已核验微信身份查账号：供微信登录使用；首次查找不加范围锁，避免空记录的间隙锁冲突。
async def get_user_by_wechat(db: AsyncSession, appid: str, openid: str) -> User | None:
    statement = select(User).where(User.wechat_appid == appid, User.wechat_openid == openid)
    return await db.scalar(statement)


# 识别同一微信身份的并发首次创建：仅此唯一冲突允许回滚后重新查账号，UnionID冲突不能合并。
def is_wechat_identity_duplicate(exc: IntegrityError) -> bool:
    message = str(exc.orig)
    args = getattr(exc.orig, "args", ())
    mysql_duplicate = bool(args) and args[0] == 1062 and "uq_users_wechat_app_openid" in message
    sqlite_duplicate = message.startswith("UNIQUE constraint failed: users.wechat_appid, users.wechat_openid")
    return mysql_duplicate or sqlite_duplicate

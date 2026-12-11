"""微信身份业务：关联内部账号，补存UnionID并复用账号锁完成退出，不开通密码登录。"""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

import audit
from config import app_config
from crud import user as user_crud
from error_codes import BusinessError, ErrorCode
from integrations import wechat
from models.user import User
from services import auth as auth_service


# 核验微信账号绑定仍有效：用于本人查询和退出，解绑或切换AppID后不能继续使用旧凭证。
def check_wechat_binding(user: User):
    if not app_config.WECHAT_APP_ID:
        raise BusinessError(ErrorCode.WECHAT_NOT_CONFIGURED)
    if user.wechat_appid != app_config.WECHAT_APP_ID or not user.wechat_openid:
        raise BusinessError(ErrorCode.TOKEN_INVALID, headers={"WWW-Authenticate": "Bearer"})


# 处理微信登录：微信核验后查账号，首次创建customer；同一身份并发创建只允许回读一次。
async def login(db: AsyncSession, code: str, *, previous_identity: tuple[int, int] | None = None) -> User:
    appid, openid, unionid = await wechat.exchange_code(code)
    for attempt in range(2):
        try:
            if previous_identity is not None:
                # 自动登录锁住原账号后核对版本和微信身份，避免退出或注销后静默建号。
                user_id, version = previous_identity
                user = (await user_crud.lock_users(db, [user_id])).get(user_id)
                auth_service.check_account_state(user, version)
                if user.wechat_appid != appid or user.wechat_openid != openid:
                    raise BusinessError(ErrorCode.TOKEN_INVALID, headers={"WWW-Authenticate": "Bearer"})
            else:
                # 首次查找不锁空范围；找到账号后复用主键行锁。
                user = await user_crud.get_user_by_wechat(db, appid, openid)
                if user is None:
                    user = User(wechat_appid=appid, wechat_openid=openid, role="customer", is_active=True)
                    db.add(user)
                else:
                    user = (await user_crud.lock_users(db, [user.id])).get(user.id)
                    if user is None:
                        raise BusinessError(ErrorCode.ACCOUNT_UNAVAILABLE, headers={"WWW-Authenticate": "Bearer"})
                    if user.wechat_appid != appid or user.wechat_openid != openid:
                        raise BusinessError(ErrorCode.DATA_CONFLICT)
            if not user.is_active:
                raise BusinessError(ErrorCode.ACCOUNT_UNAVAILABLE, headers={"WWW-Authenticate": "Bearer"})
            if unionid is not None:
                if user.wechat_unionid is not None and user.wechat_unionid != unionid:
                    raise BusinessError(ErrorCode.DATA_CONFLICT)
                user.wechat_unionid = unionid
            # flush先执行插入并取得ID；提交失败必须回滚，成功才允许路由返回登录令牌。
            await db.flush()
            await db.commit()
            audit.record("wechat_login", user.id, user.id, "success")
            return user
        except IntegrityError as exc:
            await db.rollback()
            # 只回读同一AppID+OpenID的已创建账号；UnionID等冲突走原409，不自动合并。
            if attempt == 0 and user_crud.is_wechat_identity_duplicate(exc):
                continue
            raise
        except Exception:
            await db.rollback()
            raise


# 处理微信账号级退出：锁后重验状态、版本和绑定，再递增版本；不清理密码失败计数。
async def logout(db: AsyncSession, user_id: int, version: int):
    try:
        user = (await user_crud.lock_users(db, [user_id])).get(user_id)
        auth_service.check_account_state(user, version)
        check_wechat_binding(user)
        auth_service.invalidate_tokens(user)
        await db.commit()
        audit.record("wechat_logout", user.id, user.id, "success")
    except Exception:
        await db.rollback()
        raise

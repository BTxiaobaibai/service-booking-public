"""注销后预约限制：用带密钥摘要核对同一微信，只保留原到期时间。"""

import hmac

from sqlalchemy import delete, func, insert, select, update

from config import app_config
from crud.booking_control import active_restriction
from error_codes import BusinessError, ErrorCode
from models.booking_control import RetainedBookingRestriction


# 用独立密钥生成摘要；MySQL端把绑定的十六进制转换为BINARY，兼容当前驱动的二进制参数限制。
def identity_digest_value(db, appid, openid, key):
    identity = f"{len(appid)}:{appid}{openid}".encode("utf-8")
    digest = hmac.digest(key, identity, "sha256")
    return func.unhex(digest.hex()) if db.get_bind().dialect.name == "mysql" else digest


# 缺少有效密钥时，已有任何有效保留限制就拒绝放行，避免误配置绕过限制。
async def expiry_for_identity(db, appid, openid, now):
    key = app_config.WECHAT_RESTRICTION_HMAC_KEY.encode("utf-8")
    active = select(RetainedBookingRestriction.expires_at).where(RetainedBookingRestriction.expires_at > now)
    if len(key) < 32:
        if await db.scalar(active.limit(1)) is not None:
            raise BusinessError(ErrorCode.INTERNAL_ERROR)
        return None
    return await db.scalar(active.where(
        RetainedBookingRestriction.wechat_identity_hmac == identity_digest_value(db, appid, openid, key),
    ))


# 注销事务内保存有效期限，重复注销时保留较晚的原期限，不重新计算时长。
async def retain(db, appid, openid, expires_at):
    key = app_config.WECHAT_RESTRICTION_HMAC_KEY.encode("utf-8")
    if len(key) < 32:
        raise BusinessError(ErrorCode.INTERNAL_ERROR)
    digest = identity_digest_value(db, appid, openid, key)
    row = RetainedBookingRestriction
    same_identity = row.wechat_identity_hmac == digest
    current = await db.scalar(select(row.expires_at).where(same_identity).with_for_update())
    if current is None:
        await db.execute(insert(row).values(wechat_identity_hmac=digest, expires_at=expires_at))
    elif expires_at > current:
        await db.execute(update(row).where(same_identity).values(expires_at=expires_at))


# 给本人查询和预约创建统一读取有效期限；创建时门店锁保证注销与检查不会交错。
async def booking_restricted_until(db, user, now, *, for_update=False):
    current = await active_restriction(db, user.id, now, for_update=for_update)
    retained = await expiry_for_identity(db, user.wechat_appid, user.wechat_openid, now)
    if current is None or retained is None:
        return current.expires_at if current is not None else retained
    return max(current.expires_at, retained)


# 维护任务删除已经到期的摘要；是否拦截始终直接比较时间，不依赖执行频率。
async def purge_expired(db, now):
    result = await db.execute(delete(RetainedBookingRestriction).where(RetainedBookingRestriction.expires_at <= now))
    await db.commit()
    return result.rowcount

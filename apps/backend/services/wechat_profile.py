"""微信联系电话业务：账号行锁内重验身份并保存当前号码，不修改已有预约或Token版本。"""

from sqlalchemy.ext.asyncio import AsyncSession

from crud import user as user_crud
from services.auth import check_account_state
from services.wechat_auth import check_wechat_binding


# 设置或修改本人号码：确认页首次手填、个人资料改号共用；同号重试不会新增资料记录。
async def save_booking_phone(db: AsyncSession, user_id: int, token_version: int, phone: str):
    try:
        user = (await user_crud.lock_users(db, [user_id])).get(user_id)
        check_account_state(user, token_version)
        check_wechat_binding(user)
        # 与预约创建共用用户行锁；先提交的一方决定新预约读到哪个号码。
        # 不递增Token版本，也不更新appointments中的历史联系电话快照。
        user.booking_phone = phone
        await db.commit()
        return user
    except Exception:
        await db.rollback()
        raise

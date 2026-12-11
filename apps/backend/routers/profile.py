"""后台本人资料路由：仅后台凭据，头像和显示名称保存复用微信端同一业务服务。"""

from fastapi import APIRouter, BackgroundTasks, Depends, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from db.connection import get_db
from models.user import User
from routers.dependencies import require_password_changed
from schemas.media import ProfileRead, ProfileSave
from schemas.response import ApiResponse, ERROR_RESPONSES
from security import AUDIENCE
from services import profile

router = APIRouter(prefix="/api/admin/profile", tags=["后台个人资料"],
                   responses=ERROR_RESPONSES)


# 保存后台显示名称：用于PC个人资料表单，仅修改当前后台账号，不改变登录用户名。
@router.put("", response_model=ApiResponse[ProfileRead], summary="保存本人显示名称（管理员、运营可用）", description="PC后台个人资料保存；只改本人显示名称，不改登录名或角色。")
async def save_profile(data: ProfileSave, user: User = Depends(require_password_changed), db: AsyncSession = Depends(get_db)):
    identity = (user.id, user.token_version, AUDIENCE)
    user = await profile.save_profile(db, identity, data)
    return {"code": 0, "message": "个人资料已保存。", "data": await profile.profile_payload(db, user)}


# 更换后台本人头像：用于PC个人资料选图按钮，multipart字段名为image，不接受其他用户ID。
@router.post("/avatar", response_model=ApiResponse[ProfileRead], summary="上传或更换本人头像（管理员、运营可用）", description="PC后台个人资料选图；multipart字段image，上传后替换本人头像。")
async def save_avatar(background_tasks: BackgroundTasks, image: UploadFile,
                      user: User = Depends(require_password_changed), db: AsyncSession = Depends(get_db)):
    identity = (user.id, user.token_version, AUDIENCE)
    data = await profile.save_avatar(db, identity, image, background_tasks)
    return {"code": 0, "message": "头像已更新。", "data": data}

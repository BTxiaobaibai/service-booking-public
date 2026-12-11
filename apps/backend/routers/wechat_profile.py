"""微信本人资料入口：设置联系电话、显示名称及头像；头像与名称复用后台同一业务服务。"""

from fastapi import APIRouter, BackgroundTasks, Depends, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from db.connection import get_db
from models.user import User
from routers.dependencies import get_current_wechat_user
from schemas.response import ApiResponse, ERROR_RESPONSES
from schemas.wechat_profile import BookingPhoneRead, BookingPhoneSave, mask_phone
from services import wechat_profile, profile
from schemas.media import ProfileRead, ProfileSave
from security import WECHAT_AUDIENCE


router = APIRouter(
    prefix="/api/wechat/profile", tags=["微信个人资料"],
    responses=ERROR_RESPONSES,
)


# 设置或修改本人预约电话：号码只作为联系资料，不能改变账号身份、角色或登录方式。
# 使用场景：小程序个人资料页设置或改号；预约确认页接入后可用于首次手填。
@router.put("/booking-phone", response_model=ApiResponse[BookingPhoneRead], summary="设置或修改本人预约联系电话", description="小程序个人资料页设号或改号，后续供预约确认页首次手填。使用WeChatBearer；已有预约保留原电话快照。")
async def save_booking_phone(
    data: BookingPhoneSave, user: User = Depends(get_current_wechat_user), db: AsyncSession = Depends(get_db),
):
    user = await wechat_profile.save_booking_phone(db, user.id, user.token_version, data.booking_phone)
    return {"code": 0, "message": "联系电话已保存。", "data": {"booking_phone_masked": mask_phone(user.booking_phone)}}


# 保存微信显示名称：小程序个人资料表单使用，与后台共用保存业务，不改变微信身份。
@router.put("", response_model=ApiResponse[ProfileRead], summary="保存本人显示名称", description="小程序个人资料页逐项保存显示名称，只改当前微信账号显示名称。")
async def save_profile(data: ProfileSave, user: User = Depends(get_current_wechat_user),
                       db: AsyncSession = Depends(get_db)):
    identity = (user.id, user.token_version, WECHAT_AUDIENCE)
    user = await profile.save_profile(db, identity, data)
    return {"code": 0, "message": "个人资料已保存。", "data": await profile.profile_payload(db, user)}


# 更换微信本人头像：小程序选图按钮上传multipart字段image，不能指定其他账号。
@router.post("/avatar", response_model=ApiResponse[ProfileRead], summary="上传或更换本人头像", description="小程序个人资料页选图并确认更换；multipart字段image，上传后替换本人头像。")
async def save_avatar(background_tasks: BackgroundTasks, image: UploadFile,
                      user: User = Depends(get_current_wechat_user), db: AsyncSession = Depends(get_db)):
    identity = (user.id, user.token_version, WECHAT_AUDIENCE)
    data = await profile.save_avatar(db, identity, image, background_tasks)
    return {"code": 0, "message": "头像已更新。", "data": data}

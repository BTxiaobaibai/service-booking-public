"""后台基础图片路由：表单先上传取得media_id；门店/项目资料保存时才建立使用关联。"""

from typing import Literal
from fastapi import APIRouter, Depends, Form, Path, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from db.connection import get_db
from error_codes import BusinessError, ErrorCode
from models.user import User
from routers.dependencies import require_admin, require_password_changed
from schemas.media import FileStatus, MediaAdminRead, MediaRead, UploadPurpose
from schemas.response import ApiResponse, PageData, ERROR_RESPONSES
from security import AUDIENCE
from services import media

router = APIRouter(prefix="/api/admin/media", tags=["基础图片"],
                   responses=ERROR_RESPONSES)


# 查询图片登记及使用位置：当前供Swagger维护，后续PC图片管理页复用；仅管理员可看全店记录。
@router.get("", response_model=ApiResponse[PageData[MediaAdminRead]],
            dependencies=[Depends(require_admin)], summary="查询图片记录与关联（仅管理员）",
            description="筛选未关联或待清理图片，再用原DELETE删除。只读数据库，不访问OSS；ID、用途、状态、关联等筛选不传即全选，传了取交集，分页仍生效。can_delete只是当前提示，删除时仍重查引用。")
async def list_media(
    media_id: int | None = Query(default=None, ge=1, description="精确查图片编号；不传则不限编号"),
    upload_purpose: UploadPurpose | None = Query(default=None, description="筛选上传用途，含头像；不传查全部用途"),
    file_status: FileStatus | None = Query(default=None, description="筛选状态；不传查全部状态，含已删除"),
    is_referenced: bool | None = Query(default=None, description="true已关联，false未关联；不传则两者都查"),
    offset: int = Query(default=0, ge=0, description="跳过记录数"),
    limit: int = Query(default=20, ge=1, le=100, description="本页最多返回条数"),
    db: AsyncSession = Depends(get_db),
):
    items, total = await media.list_media(
        db, media_id=media_id, upload_purpose=upload_purpose, file_status=file_status,
        is_referenced=is_referenced, offset=offset, limit=limit,
    )
    return {"code": 0, "message": "查询成功。", "data": {
        "items": items, "total": total, "offset": offset, "limit": limit,
    }}


# 上传表单图片：PC门店/项目编辑页选图时调用；门店用途仅管理员，项目用途管理员和运营可用。
@router.post("", response_model=ApiResponse[MediaRead], status_code=201,
             summary="上传门店或项目图片（按用途检查管理员/运营权限）",
             description="PC门店资料编辑时通过「上传图片」或「更换 Logo」上传，image为文件，upload_purpose为上传用途。Logo用store_logo，其他门店分区用store_gallery；PC项目编辑可按封面、详情图、海报分组上传，封面用service_cover，详情图和海报用service_detail。上传仅登记文件，usage_location为null；保存对应业务表单后才关联。")
async def upload_image(
    image: UploadFile, upload_purpose: Literal["store_logo", "store_gallery", "service_cover", "service_detail"] = Form(),
    user: User = Depends(require_password_changed), db: AsyncSession = Depends(get_db),
):
    media.check_purpose(user, upload_purpose)
    asset = await media.upload_file(db, (user.id, user.token_version, AUDIENCE), upload_purpose, image)
    data = (await media.asset_views([(asset, None)]))[asset.id, None]
    return {"code": 0, "message": "图片已上传，请保存表单。", "data": data}


# 删除未使用图片：PC表单放弃上传后的清理入口，仅管理员；仍有引用时返回409。
@router.delete("/{media_id}", response_model=ApiResponse[None], summary="删除未使用图片（仅管理员）")
async def delete_image(media_id: int = Path(ge=1), user: User = Depends(require_admin),
                       db: AsyncSession = Depends(get_db)):
    actor = await media.lock_actor(db, (user.id, user.token_version, AUDIENCE))
    # 入口检查后可能被撤去管理员角色，写操作按锁内取得的当前角色再确认。
    if actor.role != "admin":
        raise BusinessError(ErrorCode.ADMIN_REQUIRED)
    await db.commit()  # 结束身份检查事务，删除必须在独立新会话中检查真实引用。
    await media.delete_registered(db.bind, media_id, reject_in_use=True)
    return {"code": 0, "message": "图片已删除。", "data": None}

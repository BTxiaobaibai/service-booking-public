"""门店路由：公开读取，后台账号读取，只有管理员可以保存门店信息。"""

from error_codes import BusinessError, ErrorCode
from fastapi import APIRouter, BackgroundTasks, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from crud import store as crud
from models.user import User
from security import AUDIENCE
from services import content, media
from db.connection import get_db
from schemas.response import ApiResponse, ERROR_RESPONSES
from routers.dependencies import require_admin, require_password_changed
from schemas.store import StoreAdminRead, StoreRead, StoreSave


# APIRouter组织一组URL；prefix统一前缀，tags只负责Swagger分组。
router = APIRouter(responses=ERROR_RESPONSES, prefix="/api", tags=["门店"])
# 管理组统一检查后台身份和改密状态；公开router供访客读取。
admin_router = APIRouter(responses=ERROR_RESPONSES,
    prefix="/api/admin", tags=["门店管理"],
    dependencies=[Depends(require_password_changed)],
)


# 读取门店资料：用于公开展示和后台编辑回填，两个GET入口共用同一查询逻辑。
# 使用场景：公开GET供首页、门店详情和联系导航读取公开资料及接单状态，首页轮播与详情共用门店外观图组；管理GET供PC门店管理展示资料、预约规则和表单回填。
@router.get("/store", response_model=ApiResponse[StoreRead], summary="获取公开门店信息", description="使用场景：公开GET供首页、门店详情和联系导航读取公开资料及接单状态，首页轮播与详情共用门店外观图组；管理GET供PC门店管理展示资料、预约规则和表单回填。")
@admin_router.get("/store", response_model=ApiResponse[StoreAdminRead], summary="获取后台门店配置（管理员、运营可用）", description="使用场景：公开GET供首页、门店详情和联系导航读取公开资料及接单状态；管理GET供PC门店管理展示资料、预约规则和表单回填。")
async def read_store(request: Request, db: AsyncSession = Depends(get_db)):
    store = await crud.get_store(db)
    if store is None:
        raise BusinessError(ErrorCode.STORE_NOT_CONFIGURED)
    data = await content.store_payload(db, store, public_only=request.url.path == "/api/store")
    return {"code": 0, "message": "查询成功。", "data": data}


# 保存门店配置：已有门店支持局部保存，省略保留；首次创建要求名称和营业起止完整。
# 使用场景：PC门店管理的「保存资料」「保存规则」按钮分别提交修改项，仅管理员操作。
@admin_router.put("/store", response_model=ApiResponse[StoreAdminRead], dependencies=[Depends(require_admin)], summary="保存门店配置（仅管理员）", description="使用场景：PC门店管理的「保存资料」「保存规则」按钮分别提交修改项，仅管理员操作。已有门店只提交修改项，省略保留，{}返回当前资料；首次创建需name、open_time、close_time。坐标成对提交或清空。")
async def save_store(data: StoreSave, background_tasks: BackgroundTasks,
                     user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    # 原文字/规则和图片关联同事务提交；images未传保留，[]明确清空。
    store, removed = await content.save_store(db, (user.id, user.token_version, AUDIENCE), data)
    result = await content.store_payload(db, store, public_only=False)
    media.schedule_cleanup(background_tasks, db, removed)
    return {"code": 0, "message": "门店信息已保存。", "data": result}

"""项目路由：公开读取上架项目，管理员和运营新增编辑，仅管理员删除无预约项目。"""

from error_codes import BusinessError, ErrorCode
from fastapi import APIRouter, BackgroundTasks, Depends, Path, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from crud import service as crud
from models.user import User
from security import AUDIENCE
from services import content, media
from db.connection import get_db
from schemas.category import CategoryRead
from schemas.response import ApiResponse, PageData, ERROR_RESPONSES
from routers.dependencies import require_admin, require_password_changed
from schemas.service import PublicServiceListData, PublicServiceListItem, ServiceDetailRead, ServiceRead, ServiceSave, ServiceType, ServiceUpdate


# 公开读取不要求登录；管理组复用JWT身份检查，不改项目的CRUD和请求体。
router = APIRouter(responses=ERROR_RESPONSES, prefix="/api/services", tags=["服务项目"])
admin_router = APIRouter(responses=ERROR_RESPONSES,
    prefix="/api/admin/services", tags=["项目管理"],
    dependencies=[Depends(require_password_changed)],
)


# 首页项目预览的成功数据：没有符合条件的分类时，category为空，items为空数组。
class ServiceHomePreviewData(BaseModel):
    category: CategoryRead | None
    items: list[ServiceRead]


# 浏览服务列表：用于用户端公开展示，按分类、上架状态和可选分页查询。
# 使用场景：小程序养生项目目录和生活服务价目列表，可整表读取或显式分页。
@router.get(
    "", response_model=ApiResponse[PublicServiceListData], summary="获取上架服务列表",
    description="使用场景：小程序养生项目目录、生活服务价目列表。只返回上架项目，可按业务类型、分类筛选；省略limit时返回offset之后的全部匹配项目。",
)
async def list_public_services(
    business_type: ServiceType | None = None,
    category_id: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0, le=1000000), limit: int | None = Query(None, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    items, total = await crud.list_services(db, public_only=True, business_type=business_type, category_id=category_id, offset=offset, limit=limit)
    items = await content.service_payloads(db, items, public_only=True, read_model=PublicServiceListItem)
    return {
        "code": 0,
        "message": "查询成功。",
        "data": {
            "items": items,
            "total": total,
            "offset": offset,
            "limit": limit,
        },
    }


# 查询首页养生区：只展示有上架养生项目的首个分类及其前两个项目。
# 使用场景：小程序首页养生推荐，和门店资料分别读取。
@router.get(
    "/home-preview", response_model=ApiResponse[ServiceHomePreviewData], summary="获取首页养生项目预览",
    description="使用场景：小程序首页养生推荐。取排序最靠前且有上架项目的养生分类，返回该分类下最多两个项目。",
)
async def read_home_preview(db: AsyncSession = Depends(get_db)):
    services = await crud.list_home_preview_services(db)
    items = await content.service_payloads(db, services, public_only=True)
    return {
        "code": 0,
        "message": "查询成功。",
        "data": {
            "category": services[0].category if services else None,
            "items": items,
        },
    }


# 查看服务详情：用于用户端公开详情，下架或不存在的项目统一返回404。
# 使用场景：小程序项目详情、分享落地及预约前项目回显；读取详情图和有配置的海报，不展示下架项目。
@router.get("/{service_id}", response_model=ApiResponse[ServiceDetailRead], summary="获取上架服务详情", description="使用场景：小程序项目详情、分享落地及预约前项目回显；读取详情图和有配置的海报，不展示下架项目。")
async def read_public_service(service_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    service = await crud.get_service(db, service_id, public_only=True)
    if service is None:
        raise BusinessError(ErrorCode.SERVICE_UNAVAILABLE)
    data = (await content.service_payloads(db, [service], public_only=True, details=True))[0]
    return {"code": 0, "message": "查询成功。", "data": data}


# 查询后台服务列表：用于管理员或运营的项目管理，可查看上架和下架项目。
# 使用场景：PC后台项目列表按业务类型、分类和页码查询；管理员和运营查看上架和下架项目，后续小程序运营复用时再接入微信管理鉴权。
@admin_router.get("", response_model=ApiResponse[PageData[ServiceRead]], summary="获取后台服务列表（管理员、运营可用）", description="使用场景：PC后台项目列表按业务类型、分类和页码查询；管理员和运营查看上架和下架项目，后续小程序运营复用时再接入微信管理鉴权。")
async def list_admin_services(
    business_type: ServiceType | None = None,
    category_id: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0, le=1000000), limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    items, total = await crud.list_services(db, public_only=False, business_type=business_type, category_id=category_id, offset=offset, limit=limit)
    items = await content.service_payloads(db, items, public_only=False)
    return {
        "code": 0,
        "message": "查询成功。",
        "data": {
            "items": items,
            "total": total,
            "offset": offset,
            "limit": limit,
        },
    }


# 查询后台服务详情：用于编辑回填，允许读取下架项目但不改变公开状态。
# 使用场景：PC后台项目详情预览和编辑回填；允许读取下架项目，后续小程序运营编辑入口可复用。
@admin_router.get("/{service_id}", response_model=ApiResponse[ServiceDetailRead], summary="获取后台服务详情（管理员、运营可用）", description="使用场景：PC后台项目详情预览和编辑回填；允许读取下架项目，后续小程序运营编辑入口可复用。")
async def read_admin_service(service_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    service = await crud.get_service(db, service_id, public_only=False)
    if service is None:
        raise BusinessError(ErrorCode.SERVICE_UNAVAILABLE)
    data = (await content.service_payloads(db, [service], public_only=False, details=True))[0]
    return {"code": 0, "message": "查询成功。", "data": data}


# 新增服务项目：用于后台新增流程，校验JSON后写入记录，成功返回201。
# 使用场景：PC后台新增项目表单，可配置单张项目海报；管理员和运营可用，后续小程序提供该表单时复用此接口。
@admin_router.post("", response_model=ApiResponse[ServiceDetailRead], status_code=201, summary="创建服务项目（管理员、运营可用）", description="使用场景：PC后台新增项目表单，可配置单张项目海报；管理员和运营可用，后续小程序提供该表单时复用此接口。")
async def create_service(data: ServiceSave, background_tasks: BackgroundTasks,
                         user: User = Depends(require_password_changed), db: AsyncSession = Depends(get_db)):
    service, removed = await content.save_service(db, (user.id, user.token_version, AUDIENCE), data)
    result = (await content.service_payloads(db, [service], public_only=False, details=True))[0]
    media.schedule_cleanup(background_tasks, db, removed)
    return {"code": 0, "message": "项目已创建。", "data": result}


# 编辑及上下架项目：只更新提交项，锁内合并校验分类与时长，图片关联同事务保存。
# 使用场景：PC后台「保存项目」和项目列表、详情页的上下架按钮；后续小程序同类操作复用，不另建一套修改接口。
@admin_router.put("/{service_id}", response_model=ApiResponse[ServiceDetailRead], summary="保存服务项目及上下架（管理员、运营可用）", description="使用场景：PC后台「保存项目」和项目列表、详情页的上下架按钮；只提交修改字段，可单独提交poster_media_id；省略保留，null清空海报。{}返回当前项目。合并原资料后校验分类与时长。后续小程序同类操作复用；需后台凭证。")
async def update_service(data: ServiceUpdate, background_tasks: BackgroundTasks, service_id: int = Path(ge=1),
                         user: User = Depends(require_password_changed), db: AsyncSession = Depends(get_db)):
    service = await crud.get_service(db, service_id, public_only=False)
    if service is None:
        raise BusinessError(ErrorCode.SERVICE_UNAVAILABLE)
    service, removed = await content.save_service(db, (user.id, user.token_version, AUDIENCE), data, service_id)
    result = (await content.service_payloads(db, [service], public_only=False, details=True))[0]
    media.schedule_cleanup(background_tasks, db, removed)
    return {"code": 0, "message": "项目已保存。", "data": result}


# 删除服务项目：仅管理员可调用；无预约才删除，有预约提示下架，重复删除返回404。
# 使用场景：PC后台项目删除确认框；仅管理员删除无预约关联项目，其他端复用时权限相同。
@admin_router.delete("/{service_id}", response_model=ApiResponse[None], dependencies=[Depends(require_admin)], summary="删除无预约的服务项目（仅管理员）", description="使用场景：PC后台项目删除确认框；仅管理员删除无预约关联项目，其他端复用时权限相同。")
async def delete_service(background_tasks: BackgroundTasks, service_id: int = Path(ge=1),
                         user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    removed = await content.delete_service(db, (user.id, user.token_version, AUDIENCE), service_id)
    media.schedule_cleanup(background_tasks, db, removed)
    return {"code": 0, "message": "项目已删除。", "data": None}

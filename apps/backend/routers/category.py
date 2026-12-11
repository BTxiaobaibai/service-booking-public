"""分类路由：公开读取有效分类，后台维护分类，仅管理员可以删除空分类。"""

from error_codes import BusinessError, ErrorCode
from fastapi import APIRouter, Depends, Path
from sqlalchemy.ext.asyncio import AsyncSession

from crud import category as category_crud
from db.connection import get_db
from schemas.response import ApiResponse, ListData, ERROR_RESPONSES
from routers.dependencies import require_admin, require_password_changed
from schemas.category import CategoryCreate, CategoryRead, CategoryUpdate
from schemas.service import ServiceType


# 与项目使用同一Swagger分组；main先注册本模块，避免categories被当成项目ID。
router = APIRouter(responses=ERROR_RESPONSES, prefix="/api/services/categories", tags=["服务项目"])
admin_router = APIRouter(responses=ERROR_RESPONSES,
    prefix="/api/admin/services/categories", tags=["项目管理"],
    dependencies=[Depends(require_password_changed)],
)


# 公开分类入口：只返回有上架项目的分类；固定categories路径放在项目ID路径之前。
# 使用场景：小程序项目列表分类筛选；仅列出存在上架项目的分类。
@router.get("", response_model=ApiResponse[ListData[CategoryRead]], summary="获取公开项目分类", description="使用场景：小程序项目列表展示分类；只列出存在上架项目的分类，按展示顺序和分类 ID 升序。")
async def list_public_categories(business_type: ServiceType | None = None, db: AsyncSession = Depends(get_db)):
    items = await category_crud.list_categories(db, business_type, public_only=True)
    return {"code": 0, "message": "查询成功。", "data": {"items": items}}


# 后台分类入口：管理员和运营可读取全部分类，包括尚无项目的分类，供下拉框选择。
# 使用场景：PC后台分类管理、项目列表筛选及新增和编辑的分类下拉框；后续小程序同类表单复用。
@admin_router.get("", response_model=ApiResponse[ListData[CategoryRead]], summary="获取后台项目分类（管理员、运营可用）", description="使用场景：PC后台分类管理、项目列表筛选及新增和编辑的分类下拉框；包含空分类，按展示顺序和分类 ID 升序。需后台凭证。")
async def list_admin_categories(business_type: ServiceType | None = None, db: AsyncSession = Depends(get_db)):
    items = await category_crud.list_categories(db, business_type)
    return {"code": 0, "message": "查询成功。", "data": {"items": items}}


# 创建分类入口：管理员和运营维护名称及顺序，数据库拒绝同类重名。
# 使用场景：PC后台新增分类表单；管理员和运营可用，后续小程序同类管理入口可复用。
@admin_router.post("", response_model=ApiResponse[CategoryRead], status_code=201, summary="新增项目分类（管理员、运营可用）", description="使用场景：PC后台新增分类表单；选择业务类型、填写名称，可设展示顺序，省略顺序时为 100。需后台凭证。")
async def create_category(data: CategoryCreate, db: AsyncSession = Depends(get_db)):
    category = await category_crud.create_category(db, data)
    return {"code": 0, "message": "分类已创建。", "data": category}


# 分类更新入口：更新名称或展示顺序，省略字段保留原值。
# 使用场景：PC后台分类编辑表单，管理员和运营可用。
@admin_router.put("/{category_id}", response_model=ApiResponse[CategoryRead], summary="修改项目分类（管理员、运营可用）", description="使用场景：PC后台编辑分类名称和展示顺序；只更新提交的字段，业务类型在创建时确定。需后台凭证。")
async def update_category(data: CategoryUpdate, category_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    category = await category_crud.update_category(db, category_id, data)
    return {"code": 0, "message": "分类已保存。", "data": category}


# 分类删除入口：仅管理员可删除空分类，有项目引用时必须先调整项目分类。
# 使用场景：PC后台分类删除确认框；仅管理员可删除无项目引用的分类。
@admin_router.delete("/{category_id}", response_model=ApiResponse[None], dependencies=[Depends(require_admin)], summary="删除空的项目分类（仅管理员）", description="使用场景：PC后台分类删除确认框；仅管理员可删除无项目引用的分类。")
async def delete_category(category_id: int = Path(ge=1), db: AsyncSession = Depends(get_db)):
    deleted = await category_crud.delete_category(db, category_id)
    if not deleted:
        raise BusinessError(ErrorCode.CATEGORY_NOT_FOUND)
    return {"code": 0, "message": "分类已删除。", "data": None}

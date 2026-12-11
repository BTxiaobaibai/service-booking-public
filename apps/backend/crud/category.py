"""分类读写：按顺序查询、创建、局部更新和删除空分类。"""

from error_codes import BusinessError, ErrorCode
from sqlalchemy import Select, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from models.category import ServiceCategory
from models.service import ServiceItem
from schemas.category import CategoryCreate, CategoryUpdate
from schemas.service import ServiceType


# 构造分类有序查询：后台包含空分类，公开查询过滤无上架项目的分类。
def _ordered_categories(business_type: ServiceType | None, *, public_only: bool) -> Select[tuple[ServiceCategory]]:
    statement = select(ServiceCategory)
    if business_type is not None:
        statement = statement.where(ServiceCategory.business_type == business_type)
    if public_only:
        statement = statement.where(ServiceCategory.id.in_(
            select(ServiceItem.category_id).where(ServiceItem.published.is_(True)),
        ))
    return statement.order_by(ServiceCategory.sort_order, ServiceCategory.id)


# 构造公开分类ID查询：首页推荐可以从有上架项目的分类中选第一条。
def list_public_category_ids(business_type: ServiceType) -> Select[tuple[int]]:
    return _ordered_categories(business_type, public_only=True).with_only_columns(ServiceCategory.id)


# 读取分类列表：公开目录和后台编辑共用分类排序。
async def list_categories(db: AsyncSession, business_type: ServiceType | None, *, public_only: bool = False):
    return list(await db.scalars(_ordered_categories(business_type, public_only=public_only)))


# 提交分类：新增和更新共用，数据库唯一约束防止并发写入同类同名分类。
async def commit_category(db: AsyncSession):
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        message = str(exc.orig)
        mysql_duplicate = exc.orig.args[0] == 1062 and "uq_category_type_name" in message
        sqlite_duplicate = message.startswith("UNIQUE constraint failed: service_category.business_type, service_category.name")
        if mysql_duplicate or sqlite_duplicate:
            raise BusinessError(ErrorCode.CATEGORY_NAME_EXISTS) from None
        raise
    except StaleDataError:
        await db.rollback()
        raise BusinessError(ErrorCode.CATEGORY_NOT_FOUND) from None


# 创建分类：先独立保存分类，之后项目才能选择其ID。
async def create_category(db: AsyncSession, data: CategoryCreate):
    category = ServiceCategory(**data.model_dump())
    db.add(category)
    await commit_category(db)
    await db.refresh(category)
    return category


# 更新已提交的分类字段：省略保留原值，空表单只读取现有分类。
async def update_category(db: AsyncSession, category_id: int, data: CategoryUpdate):
    category = await db.get(ServiceCategory, category_id)
    if category is None:
        raise BusinessError(ErrorCode.CATEGORY_NOT_FOUND)
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        return category
    for name, value in changes.items():
        setattr(category, name, value)
    await commit_category(db)
    await db.refresh(category)
    return category


# 删除空分类：外键禁止删除被项目引用的分类，也覆盖删除与新建项目同时发生的情况。
async def delete_category(db: AsyncSession, category_id: int):
    try:
        result = await db.execute(delete(ServiceCategory).where(ServiceCategory.id == category_id))
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if exc.orig.args[0] == 1451 or str(exc.orig) == "FOREIGN KEY constraint failed":
            raise BusinessError(ErrorCode.CATEGORY_IN_USE) from None
        raise
    return result.rowcount > 0

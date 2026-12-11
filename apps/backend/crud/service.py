"""项目读写：查询、同类名称查重、创建编辑，以及无预约项目的删除。"""

from error_codes import BusinessError, ErrorCode
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from crud.category import list_public_category_ids
from models.appointment import Appointment
from models.category import ServiceCategory
from models.service import ServiceItem
from schemas.service import ServiceFields, ServiceSave, ServiceType, ServiceUpdate


# 查询服务列表：供公开浏览和后台管理使用，按上架状态、分类及分页筛选。
async def list_services(
    db: AsyncSession, *, public_only: bool, business_type: ServiceType | None,
    category_id: int | None = None,
    offset: int, limit: int | None,
) -> tuple[list[ServiceItem], int]:
    # select先构造查询，尚未访问数据库；where逐步补充筛选条件。
    statement = select(ServiceItem)
    if public_only:
        statement = statement.where(ServiceItem.published.is_(True))
    if business_type is not None:
        statement = statement.where(ServiceItem.business_type == business_type)
    # 分类可单独筛选，也可与业务类型组合；在分页前筛选，保证每页内容正确。
    if category_id is not None:
        statement = statement.where(ServiceItem.category_id == category_id)
    # 用未分页的同一查询统计总数，公开可见性、业务类型和分类条件不会漏掉。
    total = await db.scalar(select(func.count()).select_from(statement.subquery()))
    # 排序后分页：offset跳过记录，未设置limit则取余下全部；id让同值结果保持稳定。
    statement = statement.order_by(ServiceItem.sort_order, ServiceItem.id).offset(offset).limit(limit)
    # await等待查询完成；取得结果后转普通列表，不需要再await。
    result = await db.scalars(statement)
    # 同时返回本页记录和总数；路由负责组装分页响应。
    return list(result), total


# 查询首页推荐：从有上架养生项目的首个分类中读取至多两个项目。
async def list_home_preview_services(db: AsyncSession) -> list[ServiceItem]:
    first_category_id = list_public_category_ids("wellness").limit(1).scalar_subquery()
    statement = (
        select(ServiceItem)
        .where(
            ServiceItem.category_id == first_category_id,
            ServiceItem.business_type == "wellness",
            ServiceItem.published.is_(True),
        )
        .order_by(ServiceItem.sort_order, ServiceItem.id)
        .limit(2)
    )
    return list(await db.scalars(statement))


# 查询服务详情：供公开详情和后台编辑回填使用，公开查询只允许读取上架项目。
async def get_service(db: AsyncSession, service_id: int, *, public_only: bool) -> ServiceItem | None:
    statement = select(ServiceItem).where(ServiceItem.id == service_id)
    if public_only:
        statement = statement.where(ServiceItem.published.is_(True))
    return await db.scalar(statement)


# 检查同类型名称：供新增和编辑复用；编辑时排除自己，下架项目同样参与查重。
async def check_service_name(db: AsyncSession, data: ServiceFields, exclude_id: int | None = None):
    statement = select(ServiceItem.id).where(
        ServiceItem.business_type == data.business_type, ServiceItem.name == data.name,
    )
    if exclude_id is not None:
        statement = statement.where(ServiceItem.id != exclude_id)
    if await db.scalar(statement.limit(1)) is not None:
        raise BusinessError(ErrorCode.SERVICE_NAME_EXISTS)


# 检查分类归属：新增和编辑复用，提前给出明确提示，数据库联合外键兜底并发变化。
async def check_category(db: AsyncSession, data: ServiceFields):
    category = await db.get(ServiceCategory, data.category_id)
    if category is None:
        raise BusinessError(ErrorCode.CATEGORY_NOT_FOUND)
    if category.business_type != data.business_type:
        raise BusinessError(ErrorCode.CATEGORY_TYPE_MISMATCH)


# 提交项目修改：供新增和编辑复用，将并发重名转换为业务提示，失败先回滚。
async def commit_service(db: AsyncSession, *, commit=True):
    try:
        if commit:
            await db.commit()
        else:
            await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        # orig是数据库原始错误；MySQL的1062表示唯一键冲突，仅处理项目名称这一约束。
        message = str(exc.orig)
        mysql_duplicate = exc.orig.args[0] == 1062 and "uq_service_type_name" in message
        # SQLite只用于隔离测试，其唯一约束错误以字段名表示。
        sqlite_duplicate = message.startswith("UNIQUE constraint failed: service_item.business_type, service_item.name")
        if mysql_duplicate or sqlite_duplicate:
            raise BusinessError(ErrorCode.SERVICE_NAME_EXISTS) from None
        if (exc.orig.args[0] == 1452 and "fk_service_category" in message) or message == "FOREIGN KEY constraint failed":
            raise BusinessError(ErrorCode.CATEGORY_CHANGED) from None
        raise
    except StaleDataError:
        # 编辑期间项目被另一个管理员删除，ORM更新不到记录，按不存在处理。
        await db.rollback()
        raise BusinessError(ErrorCode.SERVICE_UNAVAILABLE) from None


# 新建服务项目：先查重再保存，数据库唯一约束兜底两个请求同时通过查重的情况。
async def create_service(db: AsyncSession, data: ServiceSave, *, commit=True) -> ServiceItem:
    await check_category(db, data)
    await check_service_name(db, data)
    # **把字典展开为构造参数；model_dump只取schema中已经定义并校验的字段。
    service = ServiceItem(**data.model_dump(exclude={"cover_media_id", "detail_images", "poster_media_id"}))
    # add只登记对象，不需要await；提交和刷新访问数据库，需要await。
    db.add(service)
    await commit_service(db, commit=commit)
    if commit:
        await db.refresh(service)
    return service


# 更新服务项目：用于后台编辑和上下架流程，修改已有记录并提交数据库。
async def update_service(db: AsyncSession, service: ServiceItem, data: ServiceUpdate, *, commit=True) -> ServiceItem:
    """锁内合并后校验完整项目，只写实际提交的字段。"""
    values = data.model_dump(exclude={"cover_media_id", "detail_images", "poster_media_id"}, exclude_unset=True)
    complete = {field: getattr(service, field) for field in ServiceFields.model_fields}
    complete.update(values)
    checked = ServiceFields.model_validate(complete)
    await check_category(db, checked)
    await check_service_name(db, checked, exclude_id=service.id)
    for field, value in values.items():
        setattr(service, field, value)
    # 提交修改并重读结果；发生异常时由get_db统一回滚尚未提交的事务。
    await commit_service(db, commit=commit)
    if commit:
        await db.refresh(service)
    return service


# 删除无预约项目：供管理员清理误建项目；已有预约由查询提示和数据库外键共同保护。
async def delete_service(db: AsyncSession, service_id: int, *, commit=True) -> bool:
    if await db.scalar(select(ServiceItem.id).where(ServiceItem.id == service_id)) is None:
        return False
    appointment = await db.scalar(select(Appointment.id).where(Appointment.service_id == service_id).limit(1))
    if appointment is not None:
        raise BusinessError(ErrorCode.SERVICE_IN_USE)
    try:
        result = await db.execute(delete(ServiceItem).where(ServiceItem.id == service_id))
        if commit:
            await db.commit()
        else:
            await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        # 查询后若有新预约先提交，外键仍会阻止删除；1451是MySQL被关联记录引用的错误。
        if exc.orig.args[0] == 1451 or str(exc.orig) == "FOREIGN KEY constraint failed":
            raise BusinessError(ErrorCode.SERVICE_IN_USE) from None
        raise
    # 两个管理员同时删除同一项目，只有真正删除记录的请求成功，另一个按404处理。
    return result.rowcount > 0

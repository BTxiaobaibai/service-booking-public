"""门店与项目图片联动：复用原CRUD，把业务字段和图片关联放在同一事务提交。"""

from sqlalchemy import select
from sqlalchemy.orm import lazyload
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from pydantic import ValidationError
from crud import booking_control, service as service_crud, store as store_crud
from error_codes import BusinessError, ErrorCode
from models.service import ServiceItem
from schemas.service import ServiceDetailRead, ServiceRead
from schemas.store import StoreAdminRead, StoreRead
from services import booking, booking_operations, media

STORE_KINDS = {"logo", "exterior", "environment", "certificate", "poster"}
SERVICE_IMAGE_LOCATIONS = {"cover", "detail", "service_poster"}


# 批量组装项目响应：列表只签封面，详情增加详情图和单张海报，公开读取过滤隐藏图。
async def service_payloads(db, services, *, public_only, details=False, read_model=ServiceRead):
    usage_locations = SERVICE_IMAGE_LOCATIONS if details else {"cover"}
    model = ServiceDetailRead if details else read_model
    groups = await media.usage_views(db, "service_id", [item.id for item in services],
                                     public_only=public_only, usage_locations=usage_locations)
    result = []
    for item in services:
        try:
            data = model.model_validate(item).model_dump()
        except ValidationError as error:
            raise ResponseValidationError(error.errors()) from None
        images = groups.get(item.id, [])
        data["cover"] = next((image for image in images if image.usage_location == "cover"), None)
        data["detail_images"] = [image for image in images if image.usage_location == "detail"]
        if details:
            data["poster"] = next((image for image in images if image.usage_location == "service_poster"), None)
        result.append(data)
    return result


# 组装门店响应：只查当前暂停并复用工作台的状态计算，公开入口只返回允许展示的图片。
async def store_payload(db, store, *, public_only):
    model = StoreRead if public_only else StoreAdminRead
    try:
        data = {
            name: getattr(store, name) for name in model.model_fields
            if name not in {"images", "online_booking_state"}
        }
    except AttributeError:
        # ORM资料结构错误沿用原响应校验失败协议，记录中不带门店原始值。
        raise ResponseValidationError([{"loc": ("response",), "type": "model_attributes_type"}]) from None
    now = booking.now_in_store()
    closures = await booking_control.list_closures(db, booking.to_utc(now), active_only=True)
    data["online_booking_state"] = booking_operations.online_booking_state(store, now, closures)
    try:
        data = model.model_validate(data).model_dump()
    except ValidationError as error:
        raise ResponseValidationError(error.errors()) from None
    groups = await media.usage_views(db, "store_id", [store.id], public_only=public_only)
    data["images"] = groups.get(store.id, [])
    return data


# 保存门店及图片：沿用原门店行锁，再锁账号及文件；未提交images时保留原图。
async def save_store(db, identity, data):
    try:
        await store_crud.get_store(db, for_update=True)
        actor = await media.lock_actor(db, identity)
        if actor.role != "admin":
            raise BusinessError(ErrorCode.ADMIN_REQUIRED)
        store = await store_crud.save_store(db, data, commit=False)
        removed = set()
        if "images" in data.model_fields_set:
            desired = [(image.media_id, image.usage_location, image.caption, image.is_visible) for image in data.images]
            removed = await media.bind_images(db, {"store_id": store.id}, STORE_KINDS, desired, actor)
        await db.commit()
        return store, removed
    except ValidationError as error:
        # 合并数据库原值后的校验仍是请求错误，沿用全局中文字段提示，不落入服务端兜底码。
        await db.rollback()
        errors = [{**item, "loc": ("body", *item["loc"])} for item in error.errors()]
        raise RequestValidationError(errors) from None
    except Exception:
        await db.rollback()
        raise


# 保存项目及图片：当前账号→项目→文件依次锁定，新增/编辑继续复用原名称和分类校验。
async def save_service(db, identity, data, service_id=None):
    try:
        actor = await media.lock_actor(db, identity)
        if service_id is None:
            service = await service_crud.create_service(db, data, commit=False)
        else:
            # 锁项目时不联表锁分类，避免同一分类下不同项目被不必要地串行化。
            service = await db.scalar(select(ServiceItem).options(lazyload(ServiceItem.category)).where(ServiceItem.id == service_id)
                                      .with_for_update().execution_options(populate_existing=True))
            if service is None:
                raise BusinessError(ErrorCode.SERVICE_UNAVAILABLE)
            service = await service_crud.update_service(db, service, data, commit=False)
        usage_locations = set()
        desired = []
        if "cover_media_id" in data.model_fields_set:
            usage_locations.add("cover")
            if data.cover_media_id is not None:
                desired.append((data.cover_media_id, "cover", "", True))
        if "poster_media_id" in data.model_fields_set:
            usage_locations.add("service_poster")
            if data.poster_media_id is not None:
                desired.append((data.poster_media_id, "service_poster", "", True))
        if "detail_images" in data.model_fields_set:
            usage_locations.add("detail")
            desired.extend((image.media_id, "detail", image.caption, image.is_visible) for image in data.detail_images)
        removed = await media.bind_images(db, {"service_id": service.id}, usage_locations, desired, actor) if usage_locations else set()
        # 原提交函数仍把并发同名/分类变化转换成已审核错误；图片与项目在此一起提交。
        await service_crud.commit_service(db)
        # 重新加载joined分类，响应序列化不能隐式发起异步SQL。
        await db.refresh(service, attribute_names=["category"])
        return service, removed
    except ValidationError as error:
        # 合并后的业务校验沿用请求错误结构，整笔业务与图片关联一并回滚。
        await db.rollback()
        errors = [{**item, "loc": ("body", *item["loc"])} for item in error.errors()]
        raise RequestValidationError(errors) from None
    except Exception:
        await db.rollback()
        raise


# 删除无预约项目并解绑图片：预约保护复用原CRUD，失败时连同图片解绑一起回滚。
async def delete_service(db, identity, service_id):
    try:
        actor = await media.lock_actor(db, identity)
        if actor.role != "admin":
            raise BusinessError(ErrorCode.ADMIN_REQUIRED)
        service = await db.scalar(select(ServiceItem).options(lazyload(ServiceItem.category)).where(ServiceItem.id == service_id).with_for_update())
        if service is None:
            raise BusinessError(ErrorCode.SERVICE_UNAVAILABLE)
        removed = await media.bind_images(db, {"service_id": service_id}, SERVICE_IMAGE_LOCATIONS, [], actor)
        if not await service_crud.delete_service(db, service_id, commit=False):
            raise BusinessError(ErrorCode.SERVICE_UNAVAILABLE)
        await db.commit()
        return removed
    except Exception:
        await db.rollback()
        raise

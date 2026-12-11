"""门店读写：查询或保存固定id=1的资料，已有设置未提交时保留原值。"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.store import StoreProfile
from schemas.store import StoreFields, StoreSave


# 读取唯一门店：供公开展示和后台回填使用，找不到时返回None，不创建默认数据。
async def get_store(db: AsyncSession, *, for_update=False) -> StoreProfile | None:
    if for_update:
        # 与创建预约锁同一行；取得锁后刷新旧对象，配置保存与创建按事务先后生效。
        statement = select(StoreProfile).where(StoreProfile.id == 1)
        statement = statement.with_for_update().execution_options(populate_existing=True)
        return await db.scalar(statement)
    return await db.get(StoreProfile, 1)


# 保存门店资料：用于后台首次配置或修改门店，始终写入同一条门店记录。
async def save_store(db: AsyncSession, data: StoreSave, *, commit=True) -> StoreProfile:
    """首次保存创建一行，此后更新同一行，提交后才返回成功。"""
    store = await get_store(db, for_update=True)
    is_new = store is None
    # 已有门店只取实际提交项，0、空串和坐标null均保留；默认值仅用于首次创建。
    values = data.model_dump(exclude={"images"}, exclude_unset=not is_new)
    if is_new:
        # 未传占位不能充当首次必填值，由完整模型给出原有字段缺失错误。
        for name in ("name", "open_time", "close_time"):
            if name not in data.model_fields_set:
                values.pop(name)
        complete = {name: value for name, value in values.items() if name in StoreFields.model_fields}
    else:
        complete = {name: getattr(store, name) for name in StoreFields.model_fields}
        complete.update({name: value for name, value in values.items() if name in StoreFields.model_fields})
    # 在门店行锁内先合并、校验，再赋值；只改一个营业时间也不能绕过起止顺序检查。
    StoreFields.model_validate(complete)
    if is_new:
        store = StoreProfile(id=1)
        db.add(store)
    for field, value in values.items():
        setattr(store, field, value)
    # add和属性赋值只登记变化；提交与刷新访问数据库，需要await等待结果。
    if commit:
        await db.commit()
        await db.refresh(store)
    else:
        # 图片联动由业务服务统一提交；这里只发送SQL，失败仍可整体回滚。
        await db.flush()
    return store

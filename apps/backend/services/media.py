"""图片业务：登记文件、绑定使用位置、生成响应及可靠删除。

上传：读取UploadFile → 校验/去元信息 → 登记uploading并提交 → OSS上传 → 重验账号后标ready。
绑定：锁业务记录/账号 → 取得旧关联 → 按ID锁文件并检查归属/用途 → 替换usage → 调用方提交。
清理：新事务先锁文件 → 重查真实引用 → 标deleting并提交 → OSS删除 → 标deleted；失败保留。
metadata里的media_id是文件身份，usage里的外键是业务归属；临时URL从不作为持久引用。
"""

import asyncio
from datetime import datetime, timedelta, timezone
import logging
import re
import uuid

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import app_config
from crud.user import lock_users
from error_codes import BusinessError, ErrorCode
from integrations import oss
from models.media import MediaAsset, MediaUsage
from schemas.media import DisplayImage, MediaRead
from security import AUDIENCE, WECHAT_AUDIENCE
from services.auth import check_account_state, check_identity
from services.wechat_auth import check_wechat_binding
from services.images import validate_image

logger = logging.getLogger(__name__)
PREFIXES = {
    "avatar": "avatars/", "store_logo": "store/logo/", "store_gallery": "store/gallery/",
    "service_cover": "services/covers/", "service_detail": "services/details/",
}
PURPOSES = {
    "avatar": "avatar", "logo": "store_logo", "exterior": "store_gallery",
    "environment": "store_gallery", "certificate": "store_gallery", "poster": "store_gallery",
    "cover": "service_cover", "detail": "service_detail", "service_poster": "service_detail",
}
SINGLE_KINDS = {"avatar", "logo", "cover", "service_poster"}
# 封面跟随4:3卡片居中裁剪；其他位置限制长边，保留图片原有比例。
DISPLAY_RESIZES = {
    "avatar": "l_384", "logo": "l_512",
    "cover": "m_fill,w_480,h_360",
    "exterior": "l_1024", "environment": "l_1024",
    "certificate": "l_1200", "poster": "l_1200", "detail": "l_1200", "service_poster": "l_1200",
}


# 取得无时区UTC时间：供文件登记和未使用保留期限计算，与当前数据库时间约定一致。
def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# 在写事务中重验账号：identity由路由保存为(id, token_version, 已验证audience)，不能从请求体取得。
async def lock_actor(db, identity):
    user_id, token_version, audience = identity
    user = (await lock_users(db, [user_id])).get(user_id)
    if audience == WECHAT_AUDIENCE:
        check_account_state(user, token_version)
        check_wechat_binding(user)
    elif audience == AUDIENCE:
        check_identity(user, token_version)
        if user.must_change_password:
            raise BusinessError(ErrorCode.PASSWORD_CHANGE_REQUIRED)
    else:
        raise BusinessError(ErrorCode.TOKEN_INVALID, headers={"WWW-Authenticate": "Bearer"})
    return user


# 核对上传用途权限：门店只允许管理员，项目允许后台管理角色，头像只处理本人。
def check_purpose(user, upload_purpose):
    if upload_purpose not in PREFIXES:
        raise BusinessError(ErrorCode.MEDIA_PURPOSE_MISMATCH)
    if upload_purpose.startswith("store_") and user.role != "admin":
        raise BusinessError(ErrorCode.ADMIN_REQUIRED)
    if upload_purpose.startswith("service_") and user.role not in {"admin", "operator"}:
        raise BusinessError(ErrorCode.BACKEND_ACCESS_DENIED)


# 锁文件记录并刷新旧ORM值：用于绑定和删除，多个文件按id顺序锁定以减少死锁。
async def lock_assets(db, ids):
    if not ids:
        return {}
    rows = await db.scalars(select(MediaAsset).where(MediaAsset.id.in_(ids))
                            .order_by(MediaAsset.id).with_for_update()
                            .execution_options(populate_existing=True))
    return {asset.id: asset for asset in rows}


# 注销事务解除头像及上传者关联；共享门店/项目图继续保留，未完成上传走原失败清理。
async def detach_deleted_user(db, user_id, now):
    avatar_ids = list(await db.scalars(select(MediaUsage.media_id).where(
        MediaUsage.user_id == user_id,
    ).with_for_update()))
    assets = list(await db.scalars(select(MediaAsset).where(
        (MediaAsset.uploaded_by_user_id == user_id) | MediaAsset.id.in_(avatar_ids),
    ).order_by(MediaAsset.id).with_for_update().execution_options(populate_existing=True)))
    await db.execute(delete(MediaUsage).where(MediaUsage.user_id == user_id))
    referenced = set(await db.scalars(select(MediaUsage.media_id).where(
        MediaUsage.media_id.in_([asset.id for asset in assets]),
    ).with_for_update())) if assets else set()

    pending = []
    for asset in assets:
        if asset.uploaded_by_user_id == user_id:
            asset.uploaded_by_user_id = None
        if asset.id in referenced or asset.upload_purpose != "avatar":
            continue
        if asset.file_status in {"ready", "deleting"}:
            asset.file_status = "deleting"
            asset.unreferenced_since = now
            pending.append(asset.id)
    return pending


# 检查对象名确由本项目生成：清理只能处理已管理的UUID图片，不能凭数据库任意路径删OSS对象。
def managed_asset(asset):
    prefix = PREFIXES.get(asset.upload_purpose)
    return prefix is not None and re.fullmatch(re.escape(prefix) + r"[0-9a-f]{32}\.(jpg|png|webp)", asset.object_key) is not None


# 标记失败上传待清理：先前已登记Key，即使OSS响应丢失，也能在之后幂等删除该对象。
async def mark_upload_failed(db, media_id):
    await db.rollback()
    asset = (await lock_assets(db, [media_id])).get(media_id)
    if asset is not None and asset.file_status == "uploading":
        asset.file_status = "deleting"
        asset.cleanup_reason_code = "upload_failed"
        await db.commit()


# 上传并登记文件：参数image是UploadFile，读取上限+1字节后校验；外部网络不占业务行锁。
async def upload_file(db, identity, upload_purpose, image):
    oss.require_oss_config()
    try:
        raw = await image.read(app_config.IMAGE_MAX_BYTES + 1)
    finally:
        await image.close()
    # 图片解码是CPU/文件处理，放在线程执行；上传本身使用真正异步的OSS客户端。
    data, extension, mime_type, width_px, height_px = await asyncio.to_thread(validate_image, raw)
    user = await lock_actor(db, identity)
    check_purpose(user, upload_purpose)
    key = PREFIXES[upload_purpose] + uuid.uuid4().hex + "." + extension
    asset = MediaAsset(
        bucket_name=app_config.OSS_BUCKET_NAME, object_key=key,
        uploaded_by_user_id=user.id, upload_purpose=upload_purpose, mime_type=mime_type,
        byte_size=len(data), width_px=width_px, height_px=height_px, file_status="uploading",
        created_at=utc_now(), unreferenced_since=utc_now(),
    )
    db.add(asset)
    await db.commit()  # 短事务结束；此后等待OSS时没有用户、门店或项目行锁。
    media_id = asset.id
    try:
        await oss.put_object(asset.bucket_name, key, data, mime_type, media_id=media_id)
        # 上传期间可能撤权或停用，返回可引用文件前按原JWT身份重新检查。
        user = await lock_actor(db, identity)
        check_purpose(user, upload_purpose)
        asset = (await lock_assets(db, [media_id]))[media_id]
        if asset.file_status != "uploading":
            # 清理/删除已开始时不能把状态改回ready；迟到的上传也登记为待删除。
            asset.file_status = "deleting"
            asset.unreferenced_since = utc_now()
            asset.cleanup_reason_code = "upload_interrupted"
            await db.commit()
            raise BusinessError(ErrorCode.MEDIA_UNAVAILABLE)
        asset.file_status = "ready"
        asset.unreferenced_since = utc_now()
        await db.commit()
        return asset
    except Exception:
        try:
            await mark_upload_failed(db, media_id)
        except Exception:
            # 登记行仍保留uploading，清理命令也会检查其保留期限；不覆盖原上传失败原因。
            await db.rollback()
            logger.warning("Could not mark failed media upload; media_id=%s", media_id)
        raise


# 生成归属条件：owner由服务代码构造，三个外键只允许选择其中一个，不接受前端指定归属。
def owner_condition(owner):
    field, owner_id = next(iter(owner.items()))
    if len(owner) != 1 or field not in {"user_id", "store_id", "service_id"}:
        raise ValueError("图片关联必须指定唯一归属。")
    return getattr(MediaUsage, field) == owner_id


# 替换指定图片组：调用方先锁业务行和当前账号；本函数只flush，业务资料与图片由调用方一起commit。
async def bind_images(db, owner, usage_locations, desired, actor):
    # desired每项是(media_id, usage_location, caption, is_visible)，顺序直接转为组内position。
    counts = {}
    seen = set()
    for media_id, usage_location, caption, is_visible in desired:
        counts[usage_location] = counts.get(usage_location, 0) + 1
        maximum = 1 if usage_location in SINGLE_KINDS else app_config.IMAGE_GROUP_MAX_COUNT
        if usage_location not in usage_locations or counts[usage_location] > maximum:
            raise BusinessError(ErrorCode.IMAGE_COUNT_EXCEEDED)
        if (usage_location, media_id) in seen:
            raise BusinessError(ErrorCode.DATA_CONFLICT)
        seen.add((usage_location, media_id))
    # 业务行锁串行化同一份资料；当前读取得最新关联，避免旧表单/旧会话拿到过期关联。
    old = list(await db.scalars(select(MediaUsage).where(owner_condition(owner), MediaUsage.usage_location.in_(usage_locations))
                               .with_for_update().execution_options(populate_existing=True)))
    old_ids = {row.media_id for row in old}
    wanted_ids = {row[0] for row in desired}
    assets = await lock_assets(db, old_ids | wanted_ids)
    for media_id, usage_location, caption, is_visible in desired:
        asset = assets.get(media_id)
        if asset is None or asset.file_status != "ready" or not managed_asset(asset):
            raise BusinessError(ErrorCode.MEDIA_UNAVAILABLE)
        # 已在该位置使用的合法图片可由其他运营继续维护；新增关联只能使用本人上传的文件。
        if media_id not in old_ids and asset.uploaded_by_user_id != actor.id:
            raise BusinessError(ErrorCode.MEDIA_UNAVAILABLE)
        if asset.upload_purpose != PURPOSES[usage_location]:
            raise BusinessError(ErrorCode.MEDIA_PURPOSE_MISMATCH)
    for row in old:
        await db.delete(row)
    await db.flush()  # 先释放旧位置唯一约束，再按新顺序插入，不提前提交。
    group_positions = {}
    for media_id, usage_location, caption, is_visible in desired:
        group_sort_order = group_positions.get(usage_location, 0)
        group_positions[usage_location] = group_sort_order + 1
        db.add(MediaUsage(media_id=media_id, **owner, usage_location=usage_location, group_sort_order=group_sort_order,
                          caption=caption, is_visible=is_visible))
        assets[media_id].unreferenced_since = None
    removed = old_ids - wanted_ids
    for media_id in removed:
        # 这里只登记候选；文件可能仍有别处引用，真正删除时在全新事务里再次核实。
        assets[media_id].unreferenced_since = utc_now()
    await db.flush()
    return removed


# 批量组装存图与展示图地址：尚未绑定位置的草稿只有存图地址。
async def asset_views(images):
    assets = {asset.id: asset for asset, _ in images}
    processes = {}
    for asset, location in images:
        resize = DISPLAY_RESIZES.get(location)
        if resize is None:
            continue
        process = f"image/resize,{resize},limit_1"
        # 展示图沿用存图格式，只为支持质量参数的JPEG和WebP设置质量。
        if asset.mime_type in {"image/jpeg", "image/webp"}:
            process += "/quality,Q_85"
        processes[asset.id, location] = process
    urls = await oss.signed_urls(
        list(assets.values()),
        display_processes={(media_id, process) for (media_id, _), process in processes.items()},
    )
    result = {}
    for asset, location in images:
        url, expires_at = urls[asset.id, None]
        process = processes.get((asset.id, location))
        display = urls[asset.id, process] if process else None
        result[asset.id, location] = MediaRead(
            media_id=asset.id, url=url, expires_at=expires_at,
            mime_type=asset.mime_type, byte_size=asset.byte_size, width_px=asset.width_px, height_px=asset.height_px,
            display_image=DisplayImage(url=display[0], expires_at=display[1]) if display else None,
        )
    return result


# 批量读取资料图片：列表也只追加一次关联查询；公开查询必须过滤展示开关。
async def usage_views(db, owner_field, owner_ids, *, public_only=False, usage_locations=None):
    if not owner_ids:
        return {}
    statement = select(MediaUsage, MediaAsset).join(MediaAsset, MediaUsage.media_id == MediaAsset.id).where(
        getattr(MediaUsage, owner_field).in_(owner_ids), MediaAsset.file_status == "ready",
    )
    if public_only:
        statement = statement.where(MediaUsage.is_visible.is_(True))
    if usage_locations is not None:
        statement = statement.where(MediaUsage.usage_location.in_(usage_locations))
    rows = list((await db.execute(statement.order_by(MediaUsage.usage_location, MediaUsage.group_sort_order, MediaUsage.id))).all())
    images = {(asset.id, usage.usage_location): asset for usage, asset in rows}
    views = await asset_views([(asset, location) for (_, location), asset in images.items()])
    result = {owner_id: [] for owner_id in owner_ids}
    for usage, asset in rows:
        view = views[asset.id, usage.usage_location].model_copy(update={
            "usage_location": usage.usage_location, "group_sort_order": usage.group_sort_order, "caption": usage.caption,
            "is_visible": usage.is_visible,
        })
        result[getattr(usage, owner_field)].append(view)
    return result


# 分页查看登记与关联：管理员路由传筛选条件，所有判断在数据库完成，不查询OSS对象。
async def list_media(db, *, media_id, upload_purpose, file_status, is_referenced, offset, limit):
    statement = select(MediaAsset)
    if media_id is not None:
        statement = statement.where(MediaAsset.id == media_id)
    if upload_purpose is not None:
        statement = statement.where(MediaAsset.upload_purpose == upload_purpose)
    # 四个可选筛选都只在明确传值时追加条件；省略状态也包含deleted，不暗加默认过滤。
    if file_status is not None:
        statement = statement.where(MediaAsset.file_status == file_status)
    # EXISTS检查真实关联；隐藏图片仍有usage，不能被当作未使用文件。
    referenced = select(MediaUsage.id).where(MediaUsage.media_id == MediaAsset.id).exists()
    if is_referenced is True:
        statement = statement.where(referenced)
    elif is_referenced is False:
        statement = statement.where(~referenced)
    total = await db.scalar(select(func.count()).select_from(statement.subquery()))
    assets = list(await db.scalars(statement.order_by(MediaAsset.id.desc()).offset(offset).limit(limit)))
    groups = {asset.id: [] for asset in assets}
    if groups:
        # 本页关联一次取完，不为每张图片分别查询。
        usages = await db.scalars(select(MediaUsage).where(MediaUsage.media_id.in_(groups)).order_by(MediaUsage.id))
        for usage in usages:
            if usage.user_id is not None:
                resource_type, resource_id = "user", usage.user_id
            elif usage.store_id is not None:
                resource_type, resource_id = "store", usage.store_id
            else:
                resource_type, resource_id = "service", usage.service_id
            groups[usage.media_id].append({
                "resource_type": resource_type, "resource_id": resource_id, "usage_location": usage.usage_location,
            })
    # 只翻译已有安全标记；未知值不原样返回，避免维护字段变成异常泄露出口。
    reasons = {
        "upload_failed": "上传未确认成功，等待清理。",
        "upload_interrupted": "上传已中断，等待清理。",
        "900009": "存储配置或权限异常，等待重试。",
        "900010": "存储服务暂不可用，等待重试。",
        "storage_failure": "清理失败，请查看后端终端日志。",
    }
    items = []
    for asset in assets:
        usages = groups[asset.id]
        reason = None
        if asset.cleanup_reason_code:
            reason = reasons.get(asset.cleanup_reason_code, "清理失败，请查看后端终端日志。")
        items.append({
            "media_id": asset.id, "upload_purpose": asset.upload_purpose, "file_status": asset.file_status,
            "uploaded_by_user_id": asset.uploaded_by_user_id, "created_at": asset.created_at,
            "unreferenced_since": asset.unreferenced_since, "usage_count": len(usages), "usages": usages,
            "can_delete": not usages and asset.file_status in {"ready", "deleting"} and managed_asset(asset),
            "cleanup_reason": reason,
        })
    return items, total


# 删除一份无引用文件：必须使用全新会话；首条SQL锁文件，随后首次一致性读看到锁取得前的最新引用。
async def delete_registered(bind, media_id, *, reject_in_use=False):
    async with AsyncSession(bind=bind, expire_on_commit=False, join_transaction_mode="create_savepoint") as db:
        asset = (await lock_assets(db, [media_id])).get(media_id)
        if asset is None:
            if reject_in_use:
                raise BusinessError(ErrorCode.MEDIA_UNAVAILABLE)
            return False
        if asset.file_status == "deleted":
            return True
        if asset.file_status == "uploading" and reject_in_use:
            # 普通删除入口不打断正在进行的上传，过期登记由维护命令处理。
            raise BusinessError(ErrorCode.MEDIA_UNAVAILABLE)
        # 这里不锁usage行；所有绑定在改变引用前都锁文件，因此引用不会在检查后偷偷插入。
        # 全新事务此前没有普通SELECT快照，当前这次读取包含取得文件锁之前已提交的引用。
        referenced = await db.scalar(select(MediaUsage.id).where(MediaUsage.media_id == media_id).limit(1))
        if referenced is not None:
            asset.unreferenced_since = None
            await db.commit()
            if reject_in_use:
                raise BusinessError(ErrorCode.MEDIA_IN_USE)
            return False
        if not managed_asset(asset):
            await db.rollback()
            if reject_in_use:
                raise BusinessError(ErrorCode.MEDIA_UNAVAILABLE)
            return False
        asset.file_status = "deleting"
        bucket, key = asset.bucket_name, asset.object_key
        await db.commit()  # 禁止新引用后释放文件锁，不能拿着锁等OSS网络。
        try:
            await oss.delete_object(bucket, key, media_id=media_id)
        except Exception as error:
            await db.rollback()
            asset = (await lock_assets(db, [media_id]))[media_id]
            asset.cleanup_reason_code = str(int(error.code)) if isinstance(error, BusinessError) else "storage_failure"
            await db.commit()  # 保留deleting与安全错误类别，下次清理会重试。
            # 删除失败与“仍在使用所以跳过”分开：批量清理捕获此异常计入失败，管理员仍收到原安全码。
            if isinstance(error, BusinessError):
                raise
            raise BusinessError(ErrorCode.OSS_UNAVAILABLE) from None
        asset = (await lock_assets(db, [media_id]))[media_id]
        asset.file_status = "deleted"
        asset.cleanup_reason_code = None
        await db.commit()
        return True


# 清理指定ID并统计真实结果：响应后台任务忽略返回值，CLI用它显示成功、跳过和失败。
async def cleanup_ids(bind, media_ids):
    stats = {"checked": 0, "deleted": 0, "skipped": 0, "failed": 0, "failures": []}
    for media_id in sorted(set(media_ids)):
        stats["checked"] += 1
        try:
            deleted = await delete_registered(bind, media_id)
            if deleted:
                # 已不存在也是幂等成功，表示该目标已确认删除；不代表本次一定释放了文件字节。
                stats["deleted"] += 1
            else:
                stats["skipped"] += 1
        except Exception as error:
            category = str(int(error.code)) if isinstance(error, BusinessError) else type(error).__name__
            stats["failed"] += 1
            stats["failures"].append({"media_id": media_id, "error": category})
            logger.warning("Media cleanup failed; media_id=%s error_category=%s", media_id, category)
    return stats


# 登记响应后的清理动作：头像、门店与项目保存提交成功后共用，不影响已生效的新关联。
def schedule_cleanup(background_tasks, db, media_ids):
    if media_ids:
        background_tasks.add_task(cleanup_ids, db.bind, sorted(media_ids))


# 按ID分批处理完整本轮候选：固定截止时间和最大候选ID，失败也前移，不追新上传或反复重试。
async def cleanup_expired(bind, limit=100):
    cutoff = utc_now() - timedelta(hours=app_config.MEDIA_UNBOUND_TTL_HOURS)
    eligible = or_(
        MediaAsset.file_status == "deleting",
        (MediaAsset.file_status.in_(["uploading", "ready"])) & (MediaAsset.unreferenced_since <= cutoff),
    )
    async with AsyncSession(bind=bind) as db:
        upper_id = await db.scalar(select(func.max(MediaAsset.id)).where(eligible))
    totals = {"checked": 0, "deleted": 0, "skipped": 0, "failed": 0, "failures": []}
    last_id = 0
    while upper_id is not None and last_id < upper_id:
        # 每批短会话只查编号；不一次载入所有候选，也不在等待OSS时保持查询事务。
        async with AsyncSession(bind=bind) as db:
            ids = list(await db.scalars(select(MediaAsset.id).where(
                eligible, MediaAsset.id > last_id, MediaAsset.id <= upper_id,
            ).order_by(MediaAsset.id).limit(limit)))
        if not ids:
            break
        batch = await cleanup_ids(bind, ids)
        for name in ("checked", "deleted", "skipped", "failed"):
            totals[name] += batch[name]
        totals["failures"].extend(batch["failures"])
        # 失败仍为deleting，但本轮不再选到它；下次运行命令才重试。
        last_id = ids[-1]
    return totals

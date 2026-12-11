"""两端个人资料业务：复用显示名称和头像保存，登录身份由各端路由提供。"""

from services import media


# 查询本人资料图片：本人GET、显示名称保存及头像保存共用，不查询其他用户的头像。
async def profile_payload(db, user):
    groups = await media.usage_views(db, "user_id", [user.id], usage_locations={"avatar"})
    avatar = next(iter(groups.get(user.id, [])), None)
    return {"id": user.id, "display_name": user.display_name, "avatar": avatar}


# 修改本人显示名称：账号行锁内重验原JWT，不改变登录名、角色或Token版本。
async def save_profile(db, identity, data):
    try:
        user = await media.lock_actor(db, identity)
        user.display_name = data.display_name
        await db.commit()
        return user
    except Exception:
        await db.rollback()
        raise


# 上传并更换本人头像：OSS上传先完成，再用短事务原子替换关联；旧文件在响应后清理。
async def save_avatar(db, identity, image, background_tasks):
    asset = await media.upload_file(db, identity, "avatar", image)
    try:
        # 签名在本地完成，先准备展示结果，避免配置错误发生在关联提交之后。
        view = (await media.asset_views([(asset, "avatar")]))[asset.id, "avatar"]
        actor = await media.lock_actor(db, identity)
        removed = await media.bind_images(
            db, {"user_id": actor.id}, {"avatar"},
            [(asset.id, "avatar", "", True)], actor,
        )
        await db.commit()
    except Exception:
        await db.rollback()
        # 新文件若尚未使用可以清理；清理事务仍重查引用，不会误删已成功绑定的文件。
        media.schedule_cleanup(background_tasks, db, [asset.id])
        raise
    media.schedule_cleanup(background_tasks, db, removed)
    view = view.model_copy(update={"usage_location": "avatar"})
    return {"id": actor.id, "display_name": actor.display_name, "avatar": view}

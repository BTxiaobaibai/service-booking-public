"""图片MySQL专项：仅显式启用的test_库，验证真实行锁、旧快照及并发绑定/删除，不访问OSS。"""

import asyncio
import os
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import delete, func, select

from config import app_config
from error_codes import BusinessError, ErrorCode
from integrations import oss
from models.media import MediaAsset, MediaUsage
from models.user import User
from services import media
from test_appointments_mysql import mysql_booking
from test_media import picture

pytestmark = [pytest.mark.anyio, pytest.mark.skipif(os.getenv("TEST_MYSQL") != "1", reason="需独立MySQL测试库")]


# 在原独立MySQL夹具上补虚构OSS设置与传输；每个用例结束清理自身媒体引用和记录。
@pytest.fixture
async def mysql_media(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, headers = mysql_booking
    for name, value in {
        "OSS_ACCESS_KEY_ID": "example-mysql-media-id", "OSS_ACCESS_KEY_SECRET": "example-mysql-media-secret",
        "OSS_REGION": "cn-hangzhou", "OSS_BUCKET_NAME": "service-booking-dev-example",
        "OSS_ENDPOINT": "https://media.example.test", "OSS_USE_CNAME": True,
    }.items():
        monkeypatch.setattr(app_config, name, value)
    monkeypatch.setattr(oss, "put_object", AsyncMock())
    monkeypatch.setattr(oss, "delete_object", AsyncMock())
    try:
        yield client, factory, service_id, user_id, headers
    finally:
        async with factory() as db:
            ids = select(MediaAsset.id).where(MediaAsset.uploaded_by_user_id == user_id)
            await db.execute(delete(MediaUsage).where(MediaUsage.media_id.in_(ids)))
            await db.execute(delete(MediaAsset).where(MediaAsset.uploaded_by_user_id == user_id))
            await db.commit()


# 20次真实独立事务同时换头像：最多一个当前头像，清理后的旧文件不能仍被引用。
async def test_mysql_concurrent_avatar_replacement(mysql_media):
    client, factory, service_id, user_id, headers = mysql_media
    responses = await asyncio.gather(*[
        client.post("/api/admin/profile/avatar", headers=headers, files={"image": ("x.jpg", picture(), "image/jpeg")})
        for _ in range(20)
    ])
    assert all(response.status_code == 200 for response in responses)
    async with factory() as db:
        usages = list(await db.scalars(select(MediaUsage).where(MediaUsage.user_id == user_id)))
        assert len(usages) == 1
        assert (await db.get(MediaAsset, usages[0].media_id)).file_status == "ready"
        assert await db.scalar(select(func.count()).select_from(MediaAsset).where(MediaAsset.file_status == "ready")) == 1


# 构造两种文件锁先后次序：绑定先成功则不能删，删除先标记则绑定必须拒绝。
@pytest.mark.parametrize("binding_first", [True, False])
async def test_mysql_binding_and_deletion_share_file_lock(mysql_media, monkeypatch, binding_first):
    client, factory, service_id, user_id, headers = mysql_media
    uploaded = await client.post("/api/admin/media", headers=headers, data={"upload_purpose": "service_cover"},
                                 files={"image": ("x.jpg", picture(), "image/jpeg")})
    media_id = uploaded.json()["data"]["media_id"]
    async with factory() as db:
        from models.service import ServiceItem
        service = await db.get(ServiceItem, service_id)
        body = {"name": service.name, "business_type": service.business_type, "category_id": service.category_id,
                "price_cent": service.price_cent, "duration_minutes": service.duration_minutes, "published": True,
                "cover_media_id": media_id}
    engine = factory.kw["bind"]
    held, second_attempt, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    original = media.lock_assets
    calls = 0

    # 第一任务拿到文件锁后暂停，第二任务先尝试同一文件锁，再放行第一任务。
    async def gated_lock(db, ids):
        nonlocal calls
        target = media_id in ids
        if target:
            calls += 1
            if calls == 2:
                second_attempt.set()
        result = await original(db, ids)
        if target and not held.is_set():
            held.set()
            await release.wait()
        return result

    monkeypatch.setattr(media, "lock_assets", gated_lock)

    # 在独立事务直接执行删除，避免后台角色检查的用户锁掩盖文件锁竞态。
    async def remove():
        return await media.delete_registered(engine, media_id)

    # 经真实HTTP保存资料，使绑定方在等待文件锁前已经取得旧一致性读快照。
    async def bind():
        return await client.put(f"/api/admin/services/{service_id}", headers=headers, json=body)

    first = asyncio.create_task(bind() if binding_first else remove())
    second = None
    try:
        await asyncio.wait_for(held.wait(), 10)
        second = asyncio.create_task(remove() if binding_first else bind())
        await asyncio.wait_for(second_attempt.wait(), 10)
        release.set()
        first_result, second_result = await asyncio.wait_for(asyncio.gather(first, second), 15)
        response, deleted = (first_result, second_result) if binding_first else (second_result, first_result)
        assert response.status_code == (200 if binding_first else 404)
        assert deleted is (not binding_first)
        async with factory() as db:
            count = await db.scalar(select(func.count()).select_from(MediaUsage).where(MediaUsage.media_id == media_id))
            assert count == (1 if binding_first else 0)
            assert (await db.get(MediaAsset, media_id)).file_status == ("ready" if binding_first else "deleted")
    finally:
        release.set()
        for task in (first, second):
            if task is not None and not task.done():
                task.cancel()
        await asyncio.gather(*(task for task in (first, second) if task is not None), return_exceptions=True)


# 上传网络等待时撤销Token：上传结束后重验当前账号，不能把旧凭据绑定为新头像。
async def test_mysql_revoked_during_upload_cannot_bind(mysql_media, monkeypatch):
    client, factory, service_id, user_id, headers = mysql_media
    entered, release = asyncio.Event(), asyncio.Event()

    # 模拟OSS网络等待，数据库登记已提交，不应持有用户行锁。
    async def held_upload(*args, **kwargs):
        entered.set()
        await release.wait()

    monkeypatch.setattr(oss, "put_object", held_upload)
    task = asyncio.create_task(client.post("/api/admin/profile/avatar", headers=headers,
                                          files={"image": ("x.jpg", picture(), "image/jpeg")}))
    try:
        await asyncio.wait_for(entered.wait(), 10)
        async with factory() as db:
            user = await db.get(User, user_id)
            user.token_version += 1
            await db.commit()
        release.set()
        response = await asyncio.wait_for(task, 10)
        assert response.status_code == 401 and response.json()["code"] == 200003
        async with factory() as db:
            assert await db.scalar(select(func.count()).select_from(MediaUsage)) == 0
            assert (await db.scalar(select(MediaAsset))).file_status == "deleting"
    finally:
        release.set()
        await asyncio.gather(task, return_exceptions=True)


# 在真实MySQL验证EXISTS筛选、总数与批量映射；查询结果不绕过原删除引用保护。
async def test_mysql_media_management_filter_and_delete(mysql_media):
    client, factory, service_id, user_id, headers = mysql_media
    ids = []
    for number in range(2):
        uploaded = await client.post("/api/admin/media", headers=headers, data={"upload_purpose": "service_cover"},
                                     files={"image": ("cover.jpg", picture(), "image/jpeg")})
        assert uploaded.status_code == 201
        ids.append(uploaded.json()["data"]["media_id"])
    from models.service import ServiceItem
    async with factory() as db:
        category_id = (await db.get(ServiceItem, service_id)).category_id
    saved = await client.put(f"/api/admin/services/{service_id}", headers=headers, json={
        "name": "并发测试项目", "business_type": "wellness", "category_id": category_id,
        "price_cent": 9900, "duration_minutes": 45, "published": True, "cover_media_id": ids[0],
    })
    assert saved.status_code == 200
    used = await client.get("/api/admin/media?is_referenced=true&limit=1", headers=headers)
    assert used.status_code == 200
    data = used.json()["data"]
    assert data["total"] == 1 and data["items"][0]["media_id"] == ids[0]
    assert data["items"][0]["usages"] == [{
        "resource_type": "service", "resource_id": service_id, "usage_location": "cover",
    }]
    unused = await client.get("/api/admin/media?is_referenced=false&limit=1", headers=headers)
    assert unused.json()["data"]["total"] == 1 and unused.json()["data"]["items"][0]["media_id"] == ids[1]
    assert (await client.delete(f"/api/admin/media/{ids[0]}", headers=headers)).status_code == 409
    assert (await client.delete(f"/api/admin/media/{ids[1]}", headers=headers)).status_code == 200
    history = await client.get("/api/admin/media?file_status=deleted", headers=headers)
    assert history.json()["data"]["total"] == 1

# 真实MySQL下精确ID不隐含状态筛选；删除后仍可查询，其他条件继续取交集。
async def test_mysql_media_omitted_filters_include_deleted(mysql_media):
    client, factory, service_id, user_id, headers = mysql_media
    uploaded = await client.post("/api/admin/media", headers=headers, data={"upload_purpose": "service_detail"},
                                 files={"image": ("detail.jpg", picture(), "image/jpeg")})
    media_id = uploaded.json()["data"]["media_id"]
    assert (await client.delete(f"/api/admin/media/{media_id}", headers=headers)).status_code == 200
    exact = (await client.get(f"/api/admin/media?media_id={media_id}", headers=headers)).json()["data"]
    assert exact["total"] == 1 and exact["items"][0]["file_status"] == "deleted"
    unused = (await client.get("/api/admin/media?is_referenced=false", headers=headers)).json()["data"]
    assert unused["total"] == 1
    mismatch = (await client.get(f"/api/admin/media?media_id={media_id}&file_status=ready",
                                 headers=headers)).json()["data"]
    assert mismatch["items"] == [] and mismatch["total"] == 0


# 真实MySQL分批前移游标：失败记录保留待下轮，后续批次的成功文件都能处理完。
async def test_mysql_cleanup_full_round_attempts_each_id_once(mysql_media, monkeypatch):
    from datetime import timedelta
    client, factory, service_id, user_id, headers = mysql_media
    ids = []
    for number in range(3):
        uploaded = await client.post("/api/admin/media", headers=headers, data={"upload_purpose": "service_detail"},
                                     files={"image": ("detail.jpg", picture(), "image/jpeg")})
        ids.append(uploaded.json()["data"]["media_id"])
    async with factory() as db:
        for media_id in ids:
            (await db.get(MediaAsset, media_id)).unreferenced_since = media.utc_now() - timedelta(hours=25)
        await db.commit()

    # 只让第一个ID失败，不访问真实OSS；后面的文件删除应继续。
    async def fail_first(bucket, key, *, media_id=None):
        if media_id == ids[0]:
            raise BusinessError(ErrorCode.OSS_UNAVAILABLE)

    mocked_delete = AsyncMock(side_effect=fail_first)
    monkeypatch.setattr(oss, "delete_object", mocked_delete)
    stats = await media.cleanup_expired(factory.kw["bind"], limit=1)
    assert stats["checked"] == 3 and stats["deleted"] == 2 and stats["failed"] == 1
    assert [call.kwargs["media_id"] for call in mocked_delete.await_args_list] == ids

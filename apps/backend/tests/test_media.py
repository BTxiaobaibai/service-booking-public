"""图片回归：独立SQLite实际提交，模拟OSS传输并使用真实SDK本地签名，不访问云端或业务库。"""

from datetime import time, timedelta
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import parse_qs, urlsplit

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image, PngImagePlugin
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from config import app_config
from db.base import Base
from db.connection import get_db
from error_codes import BusinessError, ErrorCode
from integrations import oss
from main import app
from models.category import ServiceCategory
from models.media import MediaAsset, MediaUsage
from models.service import ServiceItem
from models.store import StoreProfile
from models.user import User
from security import AUDIENCE, WECHAT_AUDIENCE, create_access_token
from services import media

pytestmark = pytest.mark.anyio


# 生成真实小图片：参数可切换格式或像素，用于内容识别与规范化测试。
def picture(format="JPEG", size=(12, 8)):
    output = BytesIO()
    image = Image.new("RGB", size, "red")
    options = {}
    if format == "PNG":
        info = PngImagePlugin.PngInfo()
        info.add_text("private_comment", "remove-this-metadata")
        options["pnginfo"] = info
    image.save(output, format=format, **options)
    return output.getvalue()


# 为隔离用户签发对应端凭据：真实依赖和数据库重验仍运行，不绕过角色或归属。
def auth(user, wechat=False):
    audience = WECHAT_AUDIENCE if wechat else AUDIENCE
    return {"Authorization": "Bearer " + create_access_token(user.id, user.token_version, audience=audience)}


# 创建独立提交型测试环境：背景清理使用新会话，不嵌入旧测试的外层保存点。
@pytest.fixture
async def environment(tmp_path, monkeypatch):
    values = {
        "JWT_SECRET_KEY": "media-isolated-jwt-key-" * 4, "WECHAT_APP_ID": "wx_media_isolated",
        "OSS_ACCESS_KEY_ID": "example-media-key-id", "OSS_ACCESS_KEY_SECRET": "example-media-key-secret",
        "OSS_REGION": "cn-hangzhou", "OSS_BUCKET_NAME": "service-booking-dev-example",
        "OSS_ENDPOINT": "https://media.example.test", "OSS_USE_CNAME": True,
    }
    for name, value in values.items():
        monkeypatch.setattr(app_config, name, value)
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'media.db'}")

    # 开启SQLite外键：验证归属三选一和项目删除保护，MySQL并发另行专项验证。
    @event.listens_for(engine.sync_engine, "connect")
    def foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as db:
        await db.run_sync(Base.metadata.create_all)
    async with factory() as db:
        users = {
            "admin": User(username="media_admin", password_hash="test-only", role="admin"),
            "operator": User(username="media_operator", password_hash="test-only", role="operator"),
            "customer": User(wechat_appid="wx_media_isolated", wechat_openid="media_customer"),
        }
        db.add_all(users.values())
        category = ServiceCategory(name="测试分类", business_type="wellness")
        db.add(category)
        db.add(StoreProfile(id=1, name="测试门店", introduction="", address="", phone="",
                            open_time=time(7, 30), close_time=time(21, 30)))
        await db.commit()
        service = ServiceItem(name="图片测试项目", business_type="wellness", category_id=category.id,
                              description="", price_cent=9900, duration_minutes=45, published=True)
        db.add(service)
        await db.commit()
        service_id, category_id = service.id, category.id
    objects = {}

    # 只替换OSS上传传输：仍检查后端确实发送实际图片内容和生成的Key。
    async def put(bucket, key, data, mime, *, media_id=None):
        objects[(bucket, key)] = data

    # 只替换OSS删除传输：不存在也成功，模拟OSS幂等删除。
    async def remove(bucket, key, *, media_id=None):
        objects.pop((bucket, key), None)

    put_mock = AsyncMock(side_effect=put)
    delete_mock = AsyncMock(side_effect=remove)
    monkeypatch.setattr(oss, "put_object", put_mock)
    monkeypatch.setattr(oss, "delete_object", delete_mock)

    # 每个请求有独立会话，正式提交到临时文件，方便验证新会话背景清理。
    async def test_db():
        async with factory() as db:
            try:
                yield db
            except Exception:
                await db.rollback()
                raise

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = test_db
    try:
        transport = ASGITransport(app=app, client=("127.0.0.1", 50000))
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            yield SimpleNamespace(client=client, factory=factory, engine=engine, users=users, objects=objects,
                                  put=put_mock, delete=delete_mock, service_id=service_id, category_id=category_id)
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous
        await engine.dispose()


# 上传一张合法管理图片：返回新文件ID，供后面的真实表单关联使用。
async def upload(env, purpose="service_cover", role="admin", data=None):
    response = await env.client.post("/api/admin/media", headers=auth(env.users[role]),
                                    data={"upload_purpose": purpose}, files={"image": ("photo.jpg", data or picture(), "image/jpeg")})
    assert response.status_code == 201, response.text
    return response.json()["data"]["media_id"]


# 准备原有项目完整业务字段：图片字段在每个用例显式追加，验证遗漏不清空旧图。
def service_body(env, **changes):
    return {"name": "图片测试项目", "business_type": "wellness", "category_id": env.category_id,
            "description": "", "price_cent": 9900, "duration_minutes": 45, "published": True, **changes}


# 检查两端显示名称都能保存，登录名不变、Token仍可用，返回只包含本人资料。
@pytest.mark.parametrize("wechat", [False, True])
async def test_profile_name_is_shared_logic(environment, wechat):
    env = environment
    user = env.users["customer" if wechat else "operator"]
    path = "/api/wechat/profile" if wechat else "/api/admin/profile"
    me = "/api/wechat/auth/me" if wechat else "/api/admin/auth/me"
    response = await env.client.put(path, json={"display_name": "  新的显示名称  "}, headers=auth(user, wechat))
    assert response.status_code == 200 and response.json()["data"]["display_name"] == "新的显示名称"
    data = (await env.client.get(me, headers=auth(user, wechat))).json()["data"]
    assert data["display_name"] == "新的显示名称" and data["avatar"] is None
    async with env.factory() as db:
        saved = await db.get(User, user.id)
        assert saved.username == user.username and saved.token_version == 0


# 显示名称仍走统一参数校验，不允许空白、超长或提交角色。
@pytest.mark.parametrize("body", [{"display_name": " "}, {"display_name": "x" * 51}, {"display_name": "正常", "role": "admin"}])
async def test_profile_validation(environment, body):
    response = await environment.client.put("/api/admin/profile", json=body, headers=auth(environment.users["admin"]))
    assert response.status_code == 422 and response.json()["code"] == 100001


# 两端头像均走实际绑定、SDK本地签名和更换清理，原图删除后新图仍有效。
@pytest.mark.parametrize("wechat", [False, True])
async def test_avatar_upload_replace_and_signed_url(environment, wechat):
    env = environment
    user = env.users["customer" if wechat else "admin"]
    path = "/api/wechat/profile/avatar" if wechat else "/api/admin/profile/avatar"
    headers = auth(user, wechat)
    first = await env.client.post(path, headers=headers, files={"image": ("avatar.png", picture("PNG"), "image/png")})
    assert first.status_code == 200, first.text
    avatar = first.json()["data"]["avatar"]
    assert "x-oss-signature=" in avatar["url"] and avatar["url"].startswith("https://media.example.test/avatars/")
    assert "example-media-key-secret" not in first.text and avatar["mime_type"] == "image/png"
    assert set(avatar) == {"media_id", "url", "expires_at", "mime_type", "byte_size", "width_px", "height_px",
                           "usage_location", "group_sort_order", "caption", "is_visible", "display_image"}
    preview_query = parse_qs(urlsplit(avatar["display_image"]["url"]).query)
    assert preview_query["x-oss-process"] == ["image/resize,l_384,limit_1"]
    assert urlsplit(avatar["url"]).path == urlsplit(avatar["display_image"]["url"]).path
    assert "x-oss-process" not in parse_qs(urlsplit(avatar["url"]).query)
    assert avatar["usage_location"] == "avatar" and avatar["group_sort_order"] == 0 and avatar["is_visible"] is True
    stored = next(iter(env.objects.values()))
    with Image.open(BytesIO(stored)) as image:
        assert "private_comment" not in image.info
    second = await env.client.post(path, headers=headers, files={"image": ("avatar.jpg", picture(), "image/jpeg")})
    assert second.status_code == 200
    async with env.factory() as db:
        usages = list(await db.scalars(select(MediaUsage).where(MediaUsage.user_id == user.id)))
        assert len(usages) == 1 and usages[0].media_id == second.json()["data"]["avatar"]["media_id"]
        assert (await db.get(MediaAsset, avatar["media_id"])).file_status == "deleted"
    assert len(env.objects) == 1


# 上传校验覆盖伪装文件、不支持格式、损坏、字节及像素上限，拒绝时不调用OSS。
@pytest.mark.parametrize("case,code", [("broken", 600003), ("svg", 600002), ("gif", 600002), ("bytes", 600001), ("pixels", 600004)])
async def test_image_content_limits(environment, monkeypatch, case, code):
    env = environment
    data = {"broken": b"not-an-image", "svg": b"<svg></svg>", "gif": picture("GIF")}.get(case, picture())
    if case == "bytes":
        monkeypatch.setattr(app_config, "IMAGE_MAX_BYTES", 10)
    if case == "pixels":
        monkeypatch.setattr(app_config, "IMAGE_MAX_PIXELS", 2)
    response = await env.client.post("/api/admin/profile/avatar", headers=auth(env.users["admin"]),
                                    files={"image": ("pretend.jpg", data, "image/jpeg")})
    assert response.json()["code"] == code
    env.put.assert_not_awaited()


# 验证角色、登录端与用途边界：微信不能进入后台媒体接口，运营不能上传门店图。
async def test_upload_permissions_and_credentials(environment):
    env = environment
    denied = await env.client.post("/api/admin/media", headers=auth(env.users["operator"]), data={"upload_purpose": "store_gallery"},
                                   files={"image": ("x.jpg", picture(), "image/jpeg")})
    assert denied.status_code == 403 and denied.json()["code"] == 200007
    denied = await env.client.post("/api/admin/profile/avatar", headers=auth(env.users["customer"], True),
                                  files={"image": ("x.jpg", picture(), "image/jpeg")})
    assert denied.status_code == 401
    env.put.assert_not_awaited()


# 图片与项目同事务保存；列表只带封面，隐藏详情只允许后台看到，旧客户端不传图片保留。
async def test_service_images_visibility_and_omission(environment):
    env = environment
    cover = await upload(env)
    detail = await upload(env, "service_detail")
    body = service_body(env, cover_media_id=cover, detail_images=[{"media_id": detail, "caption": "详情", "is_visible": False}])
    path = f"/api/admin/services/{env.service_id}"
    response = await env.client.put(path, headers=auth(env.users["admin"]), json=body)
    assert response.status_code == 200, response.text
    saved_detail = response.json()["data"]["detail_images"][0]
    assert (saved_detail["media_id"], saved_detail["usage_location"], saved_detail["is_visible"]) == (detail, "detail", False)
    public = (await env.client.get(f"/api/services/{env.service_id}")).json()["data"]
    assert public["cover"]["media_id"] == cover and public["detail_images"] == []
    cover_url = urlsplit(public["cover"]["display_image"]["url"])
    assert parse_qs(cover_url.query)["x-oss-process"] == ["image/resize,m_fill,w_480,h_360,limit_1/quality,Q_85"]
    admin_cover = urlsplit(response.json()["data"]["cover"]["display_image"]["url"])
    assert parse_qs(admin_cover.query)["x-oss-process"] == ["image/resize,m_fill,w_480,h_360,limit_1/quality,Q_85"]
    assert "x-oss-process" not in parse_qs(urlsplit(public["cover"]["url"]).query)
    detail_url = urlsplit(saved_detail["display_image"]["url"])
    assert parse_qs(detail_url.query)["x-oss-process"] == ["image/resize,l_1200,limit_1/quality,Q_85"]
    preview = (await env.client.get("/api/services/home-preview")).json()["data"]["items"]
    assert len(preview) == 1 and preview[0]["id"] == env.service_id
    assert preview[0]["cover"]["media_id"] == cover and preview[0]["detail_images"] == []
    await env.client.put(path, headers=auth(env.users["operator"]), json={"cover_media_id": cover})
    saved = (await env.client.get(path, headers=auth(env.users["admin"]))).json()["data"]
    assert saved["cover"]["media_id"] == cover and saved["detail_images"][0]["media_id"] == detail
    await env.client.put(path, headers=auth(env.users["admin"]), json={"cover_media_id": None})
    saved = (await env.client.get(path, headers=auth(env.users["admin"]))).json()["data"]
    assert saved["cover"] is None and len(saved["detail_images"]) == 1


# 海报为单图独立保存：复用详情图上传，验证部分更新、公开响应、用途与替换清理。
async def test_service_poster_can_change_independently(environment):
    env = environment
    headers = auth(env.users["admin"])
    path = f"/api/admin/services/{env.service_id}"
    public_path = f"/api/services/{env.service_id}"
    cover = await upload(env, "service_cover")
    detail = await upload(env, "service_detail")
    first_poster = await upload(env, "service_detail")
    second_poster = await upload(env, "service_detail")

    initial = await env.client.put(path, headers=headers, json={
        "cover_media_id": cover, "detail_images": [{"media_id": detail}],
    })
    assert initial.status_code == 200 and initial.json()["data"]["poster"] is None
    saved = await env.client.put(path, headers=headers, json={"poster_media_id": first_poster})
    assert saved.status_code == 200
    data = saved.json()["data"]
    assert data["poster"]["media_id"] == first_poster
    assert data["poster"]["usage_location"] == "service_poster"
    assert data["poster"]["group_sort_order"] == 0
    assert data["cover"]["media_id"] == cover and data["detail_images"][0]["media_id"] == detail

    public = (await env.client.get(public_path)).json()["data"]
    assert public["poster"]["media_id"] == first_poster
    assert parse_qs(urlsplit(public["poster"]["display_image"]["url"]).query)["x-oss-process"] == [
        "image/resize,l_1200,limit_1/quality,Q_85"
    ]
    for route in ("/api/services", "/api/services/home-preview", "/api/admin/services"):
        result = await env.client.get(route, headers=headers)
        assert "poster" not in result.json()["data"]["items"][0]

    managed = await env.client.get(f"/api/admin/media?media_id={first_poster}", headers=headers)
    assert managed.json()["data"]["items"][0]["usages"][0]["usage_location"] == "service_poster"
    wrong = await env.client.put(path, headers=headers, json={"poster_media_id": cover, "description": "不应保存"})
    assert wrong.status_code == 409 and wrong.json()["code"] == 600006
    retained = await env.client.put(path, headers=headers, json={"description": "更新服务介绍"})
    assert retained.json()["data"]["poster"]["media_id"] == first_poster

    swapped = await env.client.put(path, headers=headers, json={"poster_media_id": second_poster})
    assert swapped.json()["data"]["poster"]["media_id"] == second_poster
    cleared = await env.client.put(path, headers=headers, json={"poster_media_id": None})
    assert cleared.json()["data"]["poster"] is None
    async with env.factory() as db:
        assert (await db.get(MediaAsset, first_poster)).file_status == "deleted"
        assert (await db.get(MediaAsset, second_poster)).file_status == "deleted"
        assert (await db.get(MediaAsset, detail)).file_status == "ready"


# 非本人新图片、错误用途或不存在文件均不能绑定；原业务字段不被部分覆盖。
@pytest.mark.parametrize("case,code", [("other", 600005), ("purpose", 600006), ("missing", 600005)])
async def test_binding_ownership_purpose_and_atomicity(environment, case, code):
    env = environment
    media_id = 9999 if case == "missing" else await upload(env, "service_detail" if case == "purpose" else "service_cover")
    actor = env.users["operator" if case == "other" else "admin"]
    response = await env.client.put(f"/api/admin/services/{env.service_id}", headers=auth(actor),
                                    json=service_body(env, name="不应保存的新名称", cover_media_id=media_id))
    assert response.json()["code"] == code
    async with env.factory() as db:
        assert (await db.get(ServiceItem, env.service_id)).name == "图片测试项目"
        assert list(await db.scalars(select(MediaUsage))) == []


# 门店分区、说明和开关随原表单保存，未传保留、[]清空；公开资质只展示管理员显式发布的图。
async def test_store_images_edit_and_public_filter(environment):
    env = environment
    first, second = await upload(env, "store_gallery"), await upload(env, "store_gallery")
    body = {"name": "测试门店", "open_time": "07:30", "close_time": "21:30",
            "images": [{"media_id": first, "usage_location": "exterior", "caption": "门头"},
                       {"media_id": second, "usage_location": "certificate", "is_visible": False}]}
    path = "/api/admin/store"
    saved = await env.client.put(path, headers=auth(env.users["admin"]), json=body)
    assert saved.status_code == 200, saved.text
    assert len(saved.json()["data"]["images"]) == 2
    public_images = (await env.client.get("/api/store")).json()["data"]["images"]
    assert len(public_images) == 1 and public_images[0]["usage_location"] == "exterior"
    photo = urlsplit(public_images[0]["display_image"]["url"])
    assert parse_qs(photo.query)["x-oss-process"] == ["image/resize,l_1024,limit_1/quality,Q_85"]
    assert "x-oss-process" not in parse_qs(urlsplit(public_images[0]["url"]).query)
    body.pop("images")
    await env.client.put(path, headers=auth(env.users["admin"]), json=body)
    assert len((await env.client.get(path, headers=auth(env.users["operator"]))).json()["data"]["images"]) == 2
    body["images"] = []
    await env.client.put(path, headers=auth(env.users["admin"]), json=body)
    assert (await env.client.get("/api/store")).json()["data"]["images"] == []


# 仍被引用时拒绝物理删除；同一文件用于两个项目时移除一个不会误删另一个。
async def test_shared_reference_delete_protection(environment):
    env = environment
    cover = await upload(env)
    body = service_body(env, cover_media_id=cover)
    await env.client.put(f"/api/admin/services/{env.service_id}", headers=auth(env.users["admin"]), json=body)
    created = await env.client.post("/api/admin/services", headers=auth(env.users["admin"]), json={**body, "name": "另一项目"})
    assert created.status_code == 201
    second_id = created.json()["data"]["id"]
    denied = await env.client.delete(f"/api/admin/media/{cover}", headers=auth(env.users["admin"]))
    assert denied.status_code == 409 and denied.json()["code"] == 600007
    await env.client.put(f"/api/admin/services/{env.service_id}", headers=auth(env.users["admin"]),
                         json=service_body(env, cover_media_id=None))
    async with env.factory() as db:
        assert (await db.get(MediaAsset, cover)).file_status == "ready"
    await env.client.delete(f"/api/admin/services/{second_id}", headers=auth(env.users["admin"]))
    async with env.factory() as db:
        assert (await db.get(MediaAsset, cover)).file_status == "deleted"


# 删除失败只影响清理状态，不影响新头像；清理命令之后可以重试成功。
async def test_failed_old_file_deletion_is_retryable(environment, monkeypatch):
    env = environment
    path = "/api/admin/profile/avatar"
    first = await env.client.post(path, headers=auth(env.users["admin"]), files={"image": ("x.jpg", picture(), "image/jpeg")})
    old_id = first.json()["data"]["avatar"]["media_id"]
    env.delete.side_effect = BusinessError(ErrorCode.OSS_UNAVAILABLE)
    second = await env.client.post(path, headers=auth(env.users["admin"]), files={"image": ("x.jpg", picture(), "image/jpeg")})
    assert second.status_code == 200
    async with env.factory() as db:
        old = await db.get(MediaAsset, old_id)
        assert old.file_status == "deleting" and old.cleanup_reason_code == "900010"
    env.delete.side_effect = None
    await media.cleanup_expired(env.engine)
    async with env.factory() as db:
        assert (await db.get(MediaAsset, old_id)).file_status == "deleted"
        usages = list(await db.scalars(select(MediaUsage)))
        assert len(usages) == 1 and usages[0].media_id == second.json()["data"]["avatar"]["media_id"]


# OSS上传失败后登记仍在；新图不绑定，老头像不改变，日志及API不回显厂商异常。
async def test_failed_upload_preserves_old_avatar(environment):
    env = environment
    env.put.side_effect = BusinessError(ErrorCode.OSS_UNAVAILABLE)
    response = await env.client.post("/api/admin/profile/avatar", headers=auth(env.users["admin"]),
                                    files={"image": ("x.jpg", picture(), "image/jpeg")})
    assert response.status_code == 503 and response.json()["code"] == 900010
    async with env.factory() as db:
        assert list(await db.scalars(select(MediaUsage))) == []
        assert (await db.scalar(select(MediaAsset))).file_status == "deleting"


# 清理只处理登记的过期无引用文件，仍在使用或不属于本项目Key的记录不会被物理删除。
async def test_cleanup_expiry_and_managed_prefix(environment):
    env = environment
    normal = await upload(env)
    unmanaged = await upload(env)
    async with env.factory() as db:
        for media_id in (normal, unmanaged):
            asset = await db.get(MediaAsset, media_id)
            asset.unreferenced_since = media.utc_now() - timedelta(hours=25)
        (await db.get(MediaAsset, unmanaged)).object_key = "someone-else/file.jpg"
        await db.commit()
    await media.cleanup_expired(env.engine)
    async with env.factory() as db:
        assert (await db.get(MediaAsset, normal)).file_status == "deleted"
        assert (await db.get(MediaAsset, unmanaged)).file_status == "ready"
    assert env.delete.await_count == 1


# 一组图片数量和重复项有边界；被拒绝时不产生任何使用记录。
async def test_group_count_and_duplicate_ids(environment, monkeypatch):
    env = environment
    first, second = await upload(env, "service_detail"), await upload(env, "service_detail")
    monkeypatch.setattr(app_config, "IMAGE_GROUP_MAX_COUNT", 1)
    response = await env.client.put(f"/api/admin/services/{env.service_id}", headers=auth(env.users["admin"]),
        json=service_body(env, detail_images=[{"media_id": first}, {"media_id": second}]))
    assert response.json()["code"] == 600008
    monkeypatch.setattr(app_config, "IMAGE_GROUP_MAX_COUNT", 20)
    response = await env.client.put(f"/api/admin/services/{env.service_id}", headers=auth(env.users["admin"]),
        json=service_body(env, detail_images=[{"media_id": first}, {"media_id": first}]))
    assert response.json()["code"] == 900003


# 缺少OSS配置时只有图片操作返回503；无图旧资料、登录及基本业务仍可查询。
async def test_missing_storage_config_does_not_block_old_reads(environment, monkeypatch):
    env = environment
    monkeypatch.setattr(app_config, "OSS_ACCESS_KEY_ID", "")
    assert (await env.client.get("/api/store")).status_code == 200
    assert (await env.client.get("/api/services")).status_code == 200
    response = await env.client.post("/api/admin/profile/avatar", headers=auth(env.users["admin"]),
                                    files={"image": ("x.jpg", picture(), "image/jpeg")})
    assert response.status_code == 503 and response.json()["code"] == 900009

# 绑定阶段数据库失败会整体回滚，原头像仍在；新上传文件保留登记等待维护清理。
async def test_binding_database_failure_preserves_previous_avatar(environment, monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError
    env = environment
    path = "/api/admin/profile/avatar"
    first = await env.client.post(path, headers=auth(env.users["admin"]), files={"image": ("x.jpg", picture(), "image/jpeg")})
    old_id = first.json()["data"]["avatar"]["media_id"]
    original = media.bind_images
    monkeypatch.setattr(media, "bind_images", AsyncMock(side_effect=SQLAlchemyError("test-only")))
    failed = await env.client.post(path, headers=auth(env.users["admin"]), files={"image": ("x.jpg", picture(), "image/jpeg")})
    assert failed.status_code == 503 and failed.json()["code"] == 900002
    async with env.factory() as db:
        usage = await db.scalar(select(MediaUsage))
        assert usage.media_id == old_id
        assets = list(await db.scalars(select(MediaAsset).order_by(MediaAsset.id)))
        assert len(assets) == 2 and assets[1].unreferenced_since is not None
    monkeypatch.setattr(media, "bind_images", original)


# 上传结果迟到时不允许把已经进入删除流程的文件恢复为ready，避免“删除后又复活”。
async def test_interrupted_upload_is_not_resurrected(environment, monkeypatch):
    import asyncio
    env = environment
    entered, release = asyncio.Event(), asyncio.Event()

    # 在OSS传输处暂停，独立会话模拟维护端已处理该上传登记。
    async def wait_upload(*args, **kwargs):
        entered.set()
        await release.wait()

    env.put.side_effect = wait_upload
    task = asyncio.create_task(env.client.post("/api/admin/profile/avatar", headers=auth(env.users["admin"]),
                                               files={"image": ("x.jpg", picture(), "image/jpeg")}))
    try:
        await asyncio.wait_for(entered.wait(), 5)
        async with env.factory() as db:
            asset = await db.scalar(select(MediaAsset))
            asset.file_status = "deleted"
            await db.commit()
        release.set()
        response = await task
        assert response.status_code == 404 and response.json()["code"] == 600005
        async with env.factory() as db:
            assert (await db.scalar(select(MediaAsset))).file_status == "deleting"
            assert list(await db.scalars(select(MediaUsage))) == []
    finally:
        release.set()
        await asyncio.gather(task, return_exceptions=True)


# 厂商错误只映射到已审安全码，日志和返回异常都不能携带原始请求URL或凭据。
async def test_storage_error_mapping_is_safe(environment, caplog):
    error = RuntimeError("NEVER_LOG_SECRET_OR_SIGNED_URL")
    converted = oss.storage_error(error)
    assert converted.code == 900010
    error = SimpleNamespace(code="PublicEndpointForbidden", status_code=400)
    assert oss.storage_error(error).code == 900009
    assert "NEVER_LOG_SECRET_OR_SIGNED_URL" not in caplog.text


# 透明调色板PNG应保留透明通道，同时移除文本元信息。
async def test_palette_transparency_survives_normalization(environment):
    from services.images import validate_image
    image = Image.new("P", (2, 2))
    output = BytesIO()
    image.save(output, format="PNG", transparency=0)
    data, extension, mime_type, width, height = validate_image(output.getvalue())
    with Image.open(BytesIO(data)) as saved:
        assert saved.mode == "RGBA" and saved.getpixel((0, 0))[3] == 0


# 入口校验后角色变化也必须生效：锁内重读发现已非管理员，不得继续删除文件。
async def test_delete_rechecks_current_admin_role(environment, monkeypatch):
    env = environment
    media_id = await upload(env)
    original = media.lock_actor

    # 模拟入口读到管理员后，另一事务将其降为运营；不依赖版本递增兜底角色检查。
    async def downgrade_before_lock(db, identity):
        async with env.factory() as other:
            actor = await other.get(User, identity[0])
            actor.role = "operator"
            await other.commit()
        return await original(db, identity)

    monkeypatch.setattr(media, "lock_actor", downgrade_before_lock)
    response = await env.client.delete(f"/api/admin/media/{media_id}", headers=auth(env.users["admin"]))
    assert response.status_code == 403 and response.json()["code"] == 200007
    env.delete.assert_not_awaited()
    async with env.factory() as db:
        assert (await db.get(MediaAsset, media_id)).file_status == "ready"


# 管理查询先检查身份：未登录、运营和微信顾客均不能查看全店文件登记。
@pytest.mark.parametrize("identity,expected", [(None, 401), ("operator", 403), ("customer", 401)])
async def test_media_management_requires_admin(environment, identity, expected):
    env = environment
    headers = {} if identity is None else auth(env.users[identity], identity == "customer")
    response = await env.client.get("/api/admin/media", headers=headers)
    assert response.status_code == expected
    assert response.json()["data"] is None


# 筛选在分页前生效、省略状态包含已删记录；管理不要求OSS可用，也不暴露存储或账号私密字段。
async def test_media_management_filter_paging_and_storage_independence(environment, monkeypatch):
    env = environment
    first = await upload(env)
    removed = await upload(env, "service_detail")
    third = await upload(env, "service_cover", role="operator")
    deleted = await env.client.delete(f"/api/admin/media/{removed}", headers=auth(env.users["admin"]))
    assert deleted.status_code == 200
    monkeypatch.setattr(app_config, "OSS_ACCESS_KEY_ID", "")
    monkeypatch.setattr(oss, "signed_urls", AsyncMock(side_effect=AssertionError("管理查询不应访问签名")))
    response = await env.client.get("/api/admin/media?is_referenced=false&limit=1", headers=auth(env.users["admin"]))
    data = response.json()["data"]
    assert response.status_code == 200 and data["total"] == 3
    item = data["items"][0]
    assert item["media_id"] == third and item["uploaded_by_user_id"] == env.users["operator"].id
    assert item["file_status"] == "ready" and item["can_delete"] is True and item["usages"] == []
    assert set(item) == {
        "media_id", "upload_purpose", "file_status", "uploaded_by_user_id", "created_at",
        "unreferenced_since", "usage_count", "usages", "can_delete", "cleanup_reason",
    }
    assert item["created_at"].endswith("+00:00") and item["unreferenced_since"].endswith("+00:00")
    assert not any(key in response.text for key in ("password_hash", "wechat_openid", "bucket_name", "object_key", "x-oss-signature"))
    next_page = (await env.client.get("/api/admin/media?is_referenced=false&offset=1&limit=1",
                                    headers=auth(env.users["admin"]))).json()["data"]
    assert next_page["total"] == 3 and next_page["items"][0]["media_id"] == removed
    history = (await env.client.get(f"/api/admin/media?file_status=deleted&media_id={removed}",
                                   headers=auth(env.users["admin"]))).json()["data"]
    assert history["total"] == 1 and history["items"][0]["can_delete"] is False
    empty = (await env.client.get("/api/admin/media?offset=100", headers=auth(env.users["admin"]))).json()["data"]
    assert empty["items"] == [] and empty["total"] == 3
    purpose = (await env.client.get("/api/admin/media?upload_purpose=service_detail",
                                   headers=auth(env.users["admin"]))).json()["data"]
    assert purpose["total"] == 1 and purpose["items"][0]["media_id"] == removed


# 用户、门店和项目三种关联都按真实usage显示；隐藏图也是有效引用，删除接口仍会拒绝。
async def test_media_management_usage_mapping_and_reference_guard(environment):
    env = environment
    avatar_response = await env.client.post("/api/admin/profile/avatar", headers=auth(env.users["admin"]),
                                           files={"image": ("avatar.jpg", picture(), "image/jpeg")})
    avatar_id = avatar_response.json()["data"]["avatar"]["media_id"]
    store_id = await upload(env, "store_gallery")
    saved_store = await env.client.put("/api/admin/store", headers=auth(env.users["admin"]), json={
        "name": "测试门店", "open_time": "07:30", "close_time": "21:30",
        "images": [{"media_id": store_id, "usage_location": "environment", "is_visible": False}],
    })
    assert saved_store.status_code == 200
    cover_id = await upload(env)
    first = await env.client.put(f"/api/admin/services/{env.service_id}", headers=auth(env.users["admin"]),
                                 json=service_body(env, cover_media_id=cover_id))
    assert first.status_code == 200
    second = await env.client.post("/api/admin/services", headers=auth(env.users["admin"]),
                                  json=service_body(env, name="共享封面项目", cover_media_id=cover_id))
    assert second.status_code == 201
    response = await env.client.get("/api/admin/media?is_referenced=true", headers=auth(env.users["admin"]))
    data = response.json()["data"]
    assert data["total"] == 3
    items = {item["media_id"]: item for item in data["items"]}
    assert items[avatar_id]["usages"] == [{
        "resource_type": "user", "resource_id": env.users["admin"].id, "usage_location": "avatar",
    }]
    assert items[store_id]["usages"] == [{
        "resource_type": "store", "resource_id": 1, "usage_location": "environment",
    }]
    assert items[cover_id]["usage_count"] == 2
    assert {usage["resource_id"] for usage in items[cover_id]["usages"]} == {env.service_id, second.json()["data"]["id"]}
    assert all(item["can_delete"] is False and item["unreferenced_since"] is None for item in items.values())
    denied = await env.client.delete(f"/api/admin/media/{store_id}", headers=auth(env.users["admin"]))
    assert denied.status_code == 409 and denied.json()["code"] == 600007
    unbound = (await env.client.get("/api/admin/media?is_referenced=false", headers=auth(env.users["admin"]))).json()["data"]
    assert unbound["total"] == 0


# 上传中不能人工删除；已失败记录可重试清理，未知维护错误不回显原文。
async def test_media_management_pending_states_and_safe_reason(environment):
    env = environment
    uploading, failed, unknown = await upload(env), await upload(env), await upload(env)
    async with env.factory() as db:
        (await db.get(MediaAsset, uploading)).file_status = "uploading"
        pending = await db.get(MediaAsset, failed)
        pending.file_status, pending.cleanup_reason_code = "deleting", "upload_failed"
        (await db.get(MediaAsset, unknown)).cleanup_reason_code = "PRIVATE_UPSTREAM_TEXT"
        await db.commit()
    response = await env.client.get("/api/admin/media", headers=auth(env.users["admin"]))
    items = {item["media_id"]: item for item in response.json()["data"]["items"]}
    assert items[uploading]["can_delete"] is False
    assert items[failed]["can_delete"] is True and items[failed]["cleanup_reason"] == "上传未确认成功，等待清理。"
    assert "PRIVATE_UPSTREAM_TEXT" not in response.text
    rejected = await env.client.delete(f"/api/admin/media/{uploading}", headers=auth(env.users["admin"]))
    assert rejected.status_code == 404
    accepted = await env.client.delete(f"/api/admin/media/{failed}", headers=auth(env.users["admin"]))
    assert accepted.status_code == 200
    repeated = await env.client.delete(f"/api/admin/media/{failed}", headers=auth(env.users["admin"]))
    assert repeated.status_code == 200


# 列表不是删除授权：查询可删后若已被绑定，原DELETE必须重新检查并拒绝。
async def test_media_management_list_does_not_bypass_delete_recheck(environment):
    env = environment
    media_id = await upload(env)
    listed = await env.client.get(f"/api/admin/media?media_id={media_id}", headers=auth(env.users["admin"]))
    assert listed.json()["data"]["items"][0]["can_delete"] is True
    saved = await env.client.put(f"/api/admin/services/{env.service_id}", headers=auth(env.users["admin"]),
                                 json=service_body(env, cover_media_id=media_id))
    assert saved.status_code == 200
    denied = await env.client.delete(f"/api/admin/media/{media_id}", headers=auth(env.users["admin"]))
    assert denied.status_code == 409 and denied.json()["code"] == 600007


# 新GET的参数错误仍使用已有422协议，不自行添加错误编号。
@pytest.mark.parametrize("query", [
    "media_id=0", "upload_purpose=invalid", "file_status=invalid", "is_referenced=invalid",
    "offset=-1", "limit=0", "limit=101",
])
async def test_media_management_query_validation(environment, query):
    env = environment
    response = await env.client.get("/api/admin/media?" + query, headers=auth(env.users["admin"]))
    assert response.status_code == 422 and response.json()["code"] == 100001


# 用真实登记/引用验证统计：成功、被引用、非法Key和OSS故障不能都算作删除成功。
async def test_cleanup_counts_real_outcomes_and_keeps_failed_record(environment):
    env = environment
    good, used, unmanaged, failed = [await upload(env) for _ in range(4)]
    saved = await env.client.put(f"/api/admin/services/{env.service_id}", headers=auth(env.users["admin"]),
                                 json=service_body(env, cover_media_id=used))
    assert saved.status_code == 200
    async with env.factory() as db:
        for media_id in (good, used, unmanaged, failed):
            (await db.get(MediaAsset, media_id)).unreferenced_since = media.utc_now() - timedelta(hours=25)
        (await db.get(MediaAsset, unmanaged)).object_key = "not-managed/test.jpg"
        failed_key = (await db.get(MediaAsset, failed)).object_key
        await db.commit()
    original = env.delete.side_effect

    # 仅指定文件模拟存储失败；其他删除继续使用原模拟对象存储。
    async def delete_except_one(bucket, key, *, media_id=None):
        if key == failed_key:
            raise BusinessError(ErrorCode.OSS_UNAVAILABLE)
        await original(bucket, key, media_id=media_id)

    env.delete.side_effect = delete_except_one
    stats = await media.cleanup_expired(env.engine)
    assert stats == {
        "checked": 4, "deleted": 1, "skipped": 2, "failed": 1,
        "failures": [{"media_id": failed, "error": "900010"}],
    }
    async with env.factory() as db:
        assert (await db.get(MediaAsset, good)).file_status == "deleted"
        assert (await db.get(MediaAsset, used)).file_status == "ready"
        assert (await db.get(MediaAsset, used)).unreferenced_since is None
        assert (await db.get(MediaAsset, failed)).file_status == "deleting"
    env.delete.side_effect = original
    retried = await media.cleanup_expired(env.engine)
    assert retried["deleted"] == 1 and retried["failed"] == 0


# CLI提供清晰统计和失败ID；有失败退出码非零，明确告诉维护者没有独立日志文件。
@pytest.mark.parametrize("failed", [0, 1])
async def test_cleanup_command_statistics_and_exit_code(monkeypatch, capsys, failed):
    from tasks import cleanup_media
    fake_engine = SimpleNamespace(dispose=AsyncMock())
    monkeypatch.setattr(cleanup_media, "engine", fake_engine)
    monkeypatch.setattr(cleanup_media, "cleanup_expired", AsyncMock(return_value={
        "checked": 3, "deleted": 2, "skipped": 1 - failed, "failed": failed,
        "failures": [{"media_id": 77, "error": "900010"}] if failed else [],
    }))
    result = await cleanup_media.main(100)
    output = capsys.readouterr().out
    assert result == failed and "实际检查3项" in output and "删除确认成功2项" in output
    assert f"失败{failed}项" in output and "未生成独立日志文件" in output
    assert ("失败图片ID=77" in output) is bool(failed)
    fake_engine.dispose.assert_awaited_once()


# 可配置超时按秒传给SDK；只改变等待时间，不开启未经确认的重复上传。
async def test_sdk_uses_configured_timeouts_without_retry(environment, monkeypatch):
    monkeypatch.setattr(app_config, "OSS_CONNECT_TIMEOUT_SECONDS", 7)
    monkeypatch.setattr(app_config, "OSS_READ_TIMEOUT_SECONDS", 35)
    config = oss.sdk_config()
    assert config.connect_timeout == 7 and config.readwrite_timeout == 35 and config.retry_max_attempts == 1


# 真实对接包装函数在三个操作失败时都输出可定位元数据，不回显原异常、Key或签名URL。
@pytest.mark.parametrize("operation", ["upload", "delete", "sign"])
async def test_oss_operation_diagnostic_metadata_is_safe(monkeypatch, caplog, operation):
    failure = TimeoutError("https://private.example/a?secret=DO_NOT_PRINT&x-oss-signature=PRIVATE")
    failure.code, failure.request_id, failure.status_code = "RequestTimeout", "EXAMPLE_REQUEST_123", 503
    client = MagicMock()
    client.__aenter__.return_value = client
    client.put_object = AsyncMock(side_effect=failure)
    client.delete_object = AsyncMock(side_effect=failure)
    client.presign = AsyncMock(side_effect=failure)
    monkeypatch.setattr(oss, "sdk_config", MagicMock(return_value=SimpleNamespace()))
    monkeypatch.setattr(oss.oss_aio, "AsyncClient", MagicMock(return_value=client))
    with pytest.raises(BusinessError) as caught:
        if operation == "upload":
            await oss.put_object("example", "PRIVATE_KEY", b"test", "image/jpeg", media_id=77)
        elif operation == "delete":
            await oss.delete_object("example", "PRIVATE_KEY", media_id=77)
        else:
            await oss.signed_urls([SimpleNamespace(id=77, bucket_name="example", object_key="PRIVATE_KEY")])
    assert caught.value.code == 900010
    assert f"operation={operation}" in caplog.text and "media_id=77" in caplog.text
    assert "exception_type=TimeoutError" in caplog.text
    assert "cloud_error_code=RequestTimeout" in caplog.text and "oss_request_id=EXAMPLE_REQUEST_123" in caplog.text
    assert not any(secret in caplog.text for secret in ("DO_NOT_PRINT", "x-oss-signature", "PRIVATE_KEY", "https://"))


# 即使厂商标识字段含URL、换行或当前密钥，也不能绕过脱敏日志白名单。
async def test_oss_diagnostic_identifiers_reject_sensitive_values(environment, caplog):
    error = SimpleNamespace(
        code="https://private.example/NEVER_PRINT",
        request_id=app_config.OSS_ACCESS_KEY_SECRET,
        status_code=503,
    )
    oss.storage_error(error, operation="upload", media_id=88)
    assert "cloud_error_code=-" in caplog.text and "oss_request_id=-" in caplog.text
    assert "NEVER_PRINT" not in caplog.text and app_config.OSS_ACCESS_KEY_SECRET not in caplog.text

# 四个可选筛选省略即全选；明确传false仍筛未关联，多条件始终取交集。
async def test_media_optional_filters_are_all_when_omitted(environment):
    env = environment
    ready = await upload(env, "service_cover")
    deleted = await upload(env, "service_detail")
    uploading = await upload(env, "store_gallery")
    deleting = await upload(env, "service_detail")
    saved = await env.client.put(f"/api/admin/services/{env.service_id}", headers=auth(env.users["admin"]),
                                 json=service_body(env, cover_media_id=ready))
    assert saved.status_code == 200
    assert (await env.client.delete(f"/api/admin/media/{deleted}", headers=auth(env.users["admin"]))).status_code == 200
    async with env.factory() as db:
        (await db.get(MediaAsset, uploading)).file_status = "uploading"
        (await db.get(MediaAsset, deleting)).file_status = "deleting"
        await db.commit()
    headers = auth(env.users["admin"])
    all_items = (await env.client.get("/api/admin/media", headers=headers)).json()["data"]
    assert all_items["total"] == 4
    assert {item["file_status"] for item in all_items["items"]} == {"ready", "deleted", "uploading", "deleting"}
    exact = (await env.client.get(f"/api/admin/media?media_id={deleted}", headers=headers)).json()["data"]
    assert exact["total"] == 1 and exact["items"][0]["file_status"] == "deleted"
    for status, media_id in (("ready", ready), ("deleted", deleted), ("uploading", uploading), ("deleting", deleting)):
        filtered = (await env.client.get(f"/api/admin/media?file_status={status}", headers=headers)).json()["data"]
        assert filtered["total"] == 1 and filtered["items"][0]["media_id"] == media_id
    referenced = (await env.client.get("/api/admin/media?is_referenced=true", headers=headers)).json()["data"]
    assert referenced["total"] == 1 and referenced["items"][0]["media_id"] == ready
    unreferenced = (await env.client.get("/api/admin/media?is_referenced=false", headers=headers)).json()["data"]
    assert unreferenced["total"] == 3 and all(item["usage_count"] == 0 for item in unreferenced["items"])
    purpose = (await env.client.get("/api/admin/media?upload_purpose=service_detail", headers=headers)).json()["data"]
    assert purpose["total"] == 2
    combined = (await env.client.get("/api/admin/media?upload_purpose=service_detail&file_status=deleting&is_referenced=false",
                                     headers=headers)).json()["data"]
    assert combined["total"] == 1 and combined["items"][0]["media_id"] == deleting
    mismatch = (await env.client.get(f"/api/admin/media?media_id={deleted}&file_status=ready",
                                     headers=headers)).json()["data"]
    assert mismatch["items"] == [] and mismatch["total"] == 0


# 候选超过批大小也全部处理；第一条持续失败不会卡住游标，本轮每个ID只尝试一次。
async def test_cleanup_runs_all_batches_and_attempts_failure_once(environment):
    env = environment
    ids = [await upload(env) for number in range(5)]
    async with env.factory() as db:
        for media_id in ids:
            (await db.get(MediaAsset, media_id)).unreferenced_since = media.utc_now() - timedelta(hours=25)
        await db.commit()
    original = env.delete.side_effect

    # 第一条失败，其余照常删；统计应包含后面全部批次，不能反复选第一条。
    async def fail_first(bucket, key, *, media_id=None):
        if media_id == ids[0]:
            raise BusinessError(ErrorCode.OSS_UNAVAILABLE)
        await original(bucket, key, media_id=media_id)

    env.delete.side_effect = fail_first
    stats = await media.cleanup_expired(env.engine, limit=2)
    assert stats["checked"] == 5 and stats["deleted"] == 4 and stats["failed"] == 1
    assert stats["failures"] == [{"media_id": ids[0], "error": "900010"}]
    attempted = [call.kwargs["media_id"] for call in env.delete.await_args_list]
    assert attempted == ids and len(set(attempted)) == 5
    async with env.factory() as db:
        assert (await db.get(MediaAsset, ids[0])).file_status == "deleting"
    env.delete.side_effect = original
    next_round = await media.cleanup_expired(env.engine, limit=2)
    assert next_round["checked"] == 1 and next_round["deleted"] == 1 and next_round["failed"] == 0


# 本轮固定时间与ID边界：运行中新增的待删文件和刚跨过保留期的文件留到下一次处理。
async def test_cleanup_freezes_round_time_and_id_boundary(environment, monkeypatch):
    env = environment
    first = await upload(env)
    fresh = await upload(env)
    last = await upload(env)
    started = media.utc_now()
    async with env.factory() as db:
        for media_id in (first, last):
            (await db.get(MediaAsset, media_id)).unreferenced_since = started - timedelta(hours=25)
        await db.commit()
    original = env.delete.side_effect
    late_ids = []

    # 首批处理时模拟新上传和时钟前移；后续分页不能把这些新候选无限追进来。
    async def delete_and_add(bucket, key, *, media_id=None):
        await original(bucket, key, media_id=media_id)
        if media_id == first:
            late_id = await upload(env)
            late_ids.append(late_id)
            async with env.factory() as db:
                (await db.get(MediaAsset, late_id)).file_status = "deleting"
                await db.commit()
            monkeypatch.setattr(media, "utc_now", lambda: started + timedelta(days=2))

    env.delete.side_effect = delete_and_add
    stats = await media.cleanup_expired(env.engine, limit=1)
    assert stats["checked"] == stats["deleted"] == 2 and stats["failed"] == 0
    assert [call.kwargs["media_id"] for call in env.delete.await_args_list] == [first, last]
    async with env.factory() as db:
        assert (await db.get(MediaAsset, fresh)).file_status == "ready"
        assert (await db.get(MediaAsset, late_ids[0])).file_status == "deleting"


# 没有候选时返回零统计，不调用对象存储；完整一轮也能正常结束。
async def test_cleanup_empty_round_has_zero_statistics(environment):
    env = environment
    await upload(env)
    stats = await media.cleanup_expired(env.engine, limit=1)
    assert stats == {"checked": 0, "deleted": 0, "skipped": 0, "failed": 0, "failures": []}
    env.delete.assert_not_awaited()

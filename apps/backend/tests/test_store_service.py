"""业务接口测试：覆盖门店保存、项目上下架、参数校验和浏览器跨域。"""

import pytest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from sqlalchemy.exc import IntegrityError, OperationalError

from db.connection import get_db
from main import app
from models.user import User
from routers import dependencies


# 使用现有AnyIO插件执行异步用例，后端固定为asyncio。
pytestmark = pytest.mark.anyio


# 仅用于独立测试的虚构请求，不作为门店默认资料写入开发数据库。
STORE = {"name": "示例门店", "open_time": "07:30", "close_time": "21:30"}
SERVICE = {
    "name": "肩背舒缓", "business_type": "wellness", "category_id": 1, "description": "日常肩背放松",
    "price_cent": 9900, "duration_minutes": 45, "published": True,
}


# 为原有业务回归提供管理员身份：本文件专测业务，真实JWT和角色边界另见test_permissions。
@pytest.fixture(autouse=True)
async def admin_identity(service_categories):
    # 持久化虚构身份，新增的写事务重验也使用真实测试行，不绕过行锁后的安全检查。
    from contextlib import aclosing
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        actor = User(username="test_admin", password_hash="business-test-only", role="admin", is_active=True)
        db.add(actor)
        await db.commit()

    # 身份入口仍作替身，真正JWT边界由权限测试覆盖。
    def authenticated_admin():
        return actor

    app.dependency_overrides[dependencies.get_current_user] = authenticated_admin
    try:
        yield
    finally:
        app.dependency_overrides.pop(dependencies.get_current_user, None)


# 空库有表时仍然就绪；没有门店配置返回404，空项目列表正常返回[]。
async def test_empty_database_and_ready(api_client):
    assert (await api_client.get("/ready")).status_code == 200
    assert (await api_client.get("/api/store")).status_code == 404
    assert (await api_client.get("/api/services")).json()["data"]["items"] == []


# 连续保存门店始终操作id=1，防止修改时误插入第二家门店。
async def test_store_create_and_update_same_record(api_client):
    created = (await api_client.put("/api/admin/store", json=STORE))
    assert created.status_code == 200
    assert created.json()["data"]["id"] == 1
    assert created.json()["data"]["booking_min_advance_minutes"] == 120
    optional = {"introduction": "非医疗养生服务", "address": "测试地址", "phone": "12345678"}
    assert (await api_client.put("/api/admin/store", json={**STORE, **optional})).status_code == 200
    changed = {**STORE, "name": "修改后的门店"}
    assert (await api_client.put("/api/admin/store", json=changed)).status_code == 200
    saved = (await api_client.get("/api/store")).json()["data"]
    assert saved["name"] == changed["name"]
    assert {field: saved[field] for field in optional} == optional
    assert (await api_client.put("/api/admin/store", json={**changed, "phone": None})).status_code == 422
    assert (await api_client.get("/api/store")).json()["data"]["phone"] == optional["phone"]
    clear = dict.fromkeys(optional, "")
    assert (await api_client.put("/api/admin/store", json={**changed, **clear})).status_code == 200
    saved = (await api_client.get("/api/admin/store")).json()["data"]
    assert saved["id"] == 1 and {field: saved[field] for field in optional} == clear


# 提前量写入数据库；旧编辑请求未传时保留当前值，0、小时和天数都以分钟表达。
@pytest.mark.parametrize("minutes", [0, 60, 120, 1440])
async def test_store_booking_advance_is_persisted(api_client, minutes):
    response = await api_client.put("/api/admin/store", json={**STORE, "booking_min_advance_minutes": minutes})
    assert response.status_code == 200 and response.json()["data"]["booking_min_advance_minutes"] == minutes
    await api_client.put("/api/admin/store", json={**STORE, "name": "只修改名称"})
    assert (await api_client.get("/api/store")).json()["data"]["booking_min_advance_minutes"] == minutes


# 非整数、负数和显式null不是“未提交”，拒绝修改且保留旧配置。
@pytest.mark.parametrize("value", [-1, None, 1.5, True, "60", 2147483648])
async def test_invalid_store_advance_preserves_configuration(api_client, value):
    await api_client.put("/api/admin/store", json={**STORE, "booking_min_advance_minutes": 60})
    response = await api_client.put("/api/admin/store", json={**STORE, "booking_min_advance_minutes": value})
    assert response.status_code == 422
    assert (await api_client.get("/api/store")).json()["data"]["booking_min_advance_minutes"] == 60


# 逐组替换字段，确认非法名称、时间和未知参数被拒绝且没有写入记录。
@pytest.mark.parametrize("changes", [
    {"name": " "}, {"open_time": "22:00"}, {"close_time": "07:30"},
    {"open_time": "07:31"}, {"open_time": "07:30:01"},
    {"open_time": "07:30:00+08:00"}, {"unknown": "不接受额外字段"},
])
async def test_invalid_store_is_not_saved(api_client, changes):
    assert (await api_client.put("/api/admin/store", json={**STORE, **changes})).status_code == 422
    assert (await api_client.get("/api/store")).status_code == 404


# 验证新增、公开查询、下架闭环；下架后公开不可见，后台仍能编辑。
async def test_service_create_update_and_unpublish(api_client):
    response = await api_client.post("/api/admin/services", json={**SERVICE, "sort_order": 9})
    assert response.status_code == 201
    service_id = response.json()["data"]["id"]
    assert response.json()["data"]["price_cent"] == 9900
    assert (await api_client.get(f"/api/services/{service_id}")).status_code == 200
    assert len((await api_client.get("/api/services")).json()["data"]["items"]) == 1
    optional = {"description", "published", "sort_order"}
    edit = {key: value for key, value in SERVICE.items() if key not in optional}
    path = f"/api/admin/services/{service_id}"
    saved = await api_client.put(path, json={**edit, "price_cent": 8900})
    assert saved.status_code == 200 and saved.json()["data"]["price_cent"] == 8900
    public = (await api_client.get(f"/api/services/{service_id}")).json()["data"]
    assert (public["description"], public["published"], public["sort_order"]) == (SERVICE["description"], True, 9)
    assert (await api_client.put(path, json={**edit, "description": None})).status_code == 422
    assert (await api_client.get(path)).json()["data"]["description"] == SERVICE["description"]
    updated = await api_client.put(path, json={**edit, "published": False, "description": "", "sort_order": 0})
    assert updated.status_code == 200
    assert (updated.json()["data"]["description"], updated.json()["data"]["sort_order"]) == ("", 0)
    assert (await api_client.get(f"/api/services/{service_id}")).status_code == 404
    assert (await api_client.get("/api/services")).json()["data"]["items"] == []
    assert len((await api_client.get("/api/admin/services")).json()["data"]["items"]) == 1
    assert (await api_client.get(f"/api/admin/services/{service_id}")).json()["data"]["published"] is False


# 未主动上架的新项目保持私有，避免创建草稿就对外展示。
async def test_new_service_is_unpublished_by_default(api_client):
    data = {key: value for key, value in SERVICE.items() if key != "published"}
    assert (await api_client.post("/api/admin/services", json=data)).json()["data"]["published"] is False
    assert (await api_client.get("/api/services")).json()["data"]["items"] == []


# 用两类项目验证类型筛选、排序及offset/limit分页结果。
async def test_service_type_sort_and_pagination(api_client):
    (await api_client.post("/api/admin/services", json={**SERVICE, "sort_order": 2}))
    life = {**SERVICE, "name": "理发", "business_type": "life_service", "category_id": 3, "duration_minutes": None}
    assert (await api_client.post("/api/admin/services", json=life)).status_code == 201
    assert (await api_client.get("/api/services?limit=1")).json()["data"]["items"][0]["name"] == "理发"
    assert (await api_client.get("/api/services?offset=1&limit=1")).json()["data"]["items"][0]["name"] == SERVICE["name"]
    assert len((await api_client.get("/api/services?business_type=wellness")).json()["data"]["items"]) == 1
    assert len((await api_client.get("/api/admin/services?business_type=life_service")).json()["data"]["items"]) == 1


# 覆盖金额、时长、类型和排序的错误组合，失败后列表仍应为空。
@pytest.mark.parametrize("changes", [
    {"name": ""}, {"business_type": "other"}, {"price_cent": -1}, {"price_cent": 1.5},
    {"price_cent": 2147483648}, {"duration_minutes": None}, {"duration_minutes": 16},
    {"business_type": "life_service"}, {"sort_order": -1}, {"unknown": 1},
])
async def test_invalid_service_is_not_saved(api_client, changes):
    assert (await api_client.post("/api/admin/services", json={**SERVICE, **changes})).status_code == 422
    assert (await api_client.get("/api/admin/services")).json()["data"]["items"] == []


# 不存在的项目返回404，越界或非法查询参数返回422。
async def test_unknown_service_and_invalid_query(api_client):
    assert (await api_client.get("/api/services/999999")).status_code == 404
    assert (await api_client.get("/api/admin/services/999999")).status_code == 404
    assert (await api_client.put("/api/admin/services/999999", json=SERVICE)).status_code == 404
    for query in ("limit=101", "offset=-1", "business_type=other"):
        assert (await api_client.get(f"/api/services?{query}")).status_code == 422


# 浏览器来源未配置时，管理写入预检拒绝跨域请求。
async def test_unlisted_browser_origin_is_rejected(api_client):
    response = await api_client.options("/api/admin/store", headers={
        "Origin": "https://unlisted.example", "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "authorization",
    })
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


# 浏览器跨域PUT先发OPTIONS预检，确认合法来源的预检和实际请求都能通过。
async def test_allowed_browser_can_write(api_client):
    origin = "http://127.0.0.1:5174"
    preflight = (await api_client.options("/api/admin/store", headers={
        "Origin": origin, "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "content-type",
    }))
    assert preflight.status_code == 200
    assert "PUT" in preflight.headers["access-control-allow-methods"]
    assert (await api_client.put("/api/admin/store", json=STORE, headers={"Origin": origin})).status_code == 200


# 注入数据库异常而非破坏真实数据库，验证状态码及敏感信息脱敏。
@pytest.mark.parametrize("error_type, status", [(OperationalError, 503), (IntegrityError, 409)])
async def test_database_errors_do_not_leak_details(api_client, error_type, status):
    # 模拟数据库依赖失败：用于异常响应回归，不对真实数据库制造故障。
    async def broken_db():
        # 模拟连接或约束错误，让应用统一异常处理器接管。
        raise error_type("sensitive_sql", {}, Exception("sensitive_connection"))
        yield

    app.dependency_overrides[get_db] = broken_db
    response = (await api_client.get("/api/store"))
    assert response.status_code == status
    assert "sensitive" not in response.text
    assert (await api_client.get("/health")).status_code == 200


# 暂时取消测试连接覆盖，确认缺配置时读库返回503，但进程存活接口仍可用。
async def test_missing_database_configuration_is_not_fake_success(api_client, monkeypatch):
    from db import connection

    app.dependency_overrides.pop(get_db)
    monkeypatch.setattr(connection, "engine", None)
    assert (await api_client.get("/ready")).status_code == 503
    assert (await api_client.get("/api/store")).status_code == 503
    assert (await api_client.get("/health")).status_code == 200


# 直接验证真实get_db依赖：正常结束关闭会话，异常时先异步回滚再关闭。
@pytest.mark.parametrize("fail", [False, True])
async def test_async_database_session_cleanup(monkeypatch, fail):
    from db import connection

    session = AsyncMock()
    context = AsyncMock()
    context.__aenter__.return_value = session
    context.__aexit__.return_value = False
    monkeypatch.setattr(connection, "engine", object())
    # 替换会话工厂：用于清理流程回归，返回可检查关闭和回滚行为的测试对象。
    monkeypatch.setattr(connection, "SessionLocal", lambda: context)

    dependency = get_db()
    assert await anext(dependency) is session
    if fail:
        with pytest.raises(RuntimeError, match="test failure"):
            await dependency.athrow(RuntimeError("test failure"))
        session.rollback.assert_awaited_once()
    else:
        await dependency.aclose()
        session.rollback.assert_not_awaited()
    context.__aexit__.assert_awaited_once()


# 应用生命周期结束时释放异步连接池，不连接真实数据库。
async def test_shutdown_disposes_async_engine(monkeypatch):
    from db import connection

    engine = SimpleNamespace(dispose=AsyncMock())
    monkeypatch.setattr(connection, "engine", engine)
    async with app.router.lifespan_context(app):
        engine.dispose.assert_not_awaited()
    engine.dispose.assert_awaited_once()

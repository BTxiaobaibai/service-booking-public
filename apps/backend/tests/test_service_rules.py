"""项目规则回归：验证重名限制、编辑排除自身、管理员删除及预约关联保护。"""

from contextlib import aclosing
from datetime import datetime, time, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from error_codes import BusinessError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from config import app_config
from crud import service as crud
from db.connection import get_db
from main import app
from models.appointment import Appointment
from models.service import ServiceItem
from models.store import StoreProfile
from models.user import User
from security import AUDIENCE, WECHAT_AUDIENCE, create_access_token
from services import booking


pytestmark = pytest.mark.anyio
SERVICE = {"name": "肩背舒缓", "business_type": "wellness", "category_id": 1, "price_cent": 9900, "duration_minutes": 45, "published": True}


# 准备三种角色及真实测试JWT：仅写隔离测试库，沿用实际权限检查。
@pytest.fixture
async def staff(api_client, monkeypatch, service_categories):
    monkeypatch.setattr(app_config, "JWT_SECRET_KEY", "isolated-service-rules-test-key-" * 3)
    monkeypatch.setattr(app_config, "WECHAT_APP_ID", "wx_isolated_service_rules")
    users = {}
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        for role in ("admin", "operator", "customer"):
            users[role] = User(
                username=f"service_{role}", role=role, is_active=True, booking_phone="13800000000",
                wechat_appid=app_config.WECHAT_APP_ID, wechat_openid=f"service_{role}",
            )
            db.add(users[role])
        await db.commit()
    return users


# 为指定测试角色生成请求头：便于验证管理员删除与运营维护的权限差异。
def auth(staff, role="admin", *, audience=AUDIENCE):
    return {"Authorization": f"Bearer {create_access_token(staff[role].id, audience=audience)}"}


# 同类型名称即使只改价格或两端空格也重复；下架项目仍保留名称。
@pytest.mark.parametrize("changes", [{}, {"price_cent": 6800}, {"name": " 肩背舒缓 "}, {"published": False}, {"category_id": 2}])
async def test_duplicate_service_is_rejected(api_client, staff, changes):
    first = await api_client.post("/api/admin/services", json={**SERVICE, "published": False}, headers=auth(staff))
    duplicate = await api_client.post("/api/admin/services", json={**SERVICE, **changes}, headers=auth(staff))
    assert first.status_code == 201 and duplicate.status_code == 409
    assert duplicate.json()["code"] == 400002
    assert len((await api_client.get("/api/admin/services", headers=auth(staff))).json()["data"]["items"]) == 1


# 不同业务类型可以同名；运营仍能创建和编辑，修改自己时不误判重复。
async def test_type_scope_and_edit_self(api_client, staff):
    response = await api_client.post("/api/admin/services", json=SERVICE, headers=auth(staff, "operator"))
    service_id = response.json()["data"]["id"]
    life = {**SERVICE, "business_type": "life_service", "category_id": 3, "duration_minutes": None}
    assert (await api_client.post("/api/admin/services", json=life, headers=auth(staff))).status_code == 201
    edited = await api_client.put(f"/api/admin/services/{service_id}", json={**SERVICE, "price_cent": 12900}, headers=auth(staff, "operator"))
    assert edited.status_code == 200 and edited.json()["data"]["price_cent"] == 12900
    conflict = await api_client.put(f"/api/admin/services/{service_id}", json=life, headers=auth(staff))
    assert conflict.status_code == 409
    current = (await api_client.get(f"/api/admin/services/{service_id}", headers=auth(staff))).json()["data"]
    assert current["business_type"] == "wellness" and current["price_cent"] == 12900


# 编辑成其他项目的名称应拒绝，失败后原项目内容保持不变。
async def test_edit_name_conflict_preserves_record(api_client, staff):
    await api_client.post("/api/admin/services", json=SERVICE, headers=auth(staff))
    second = await api_client.post("/api/admin/services", json={**SERVICE, "name": "腰背舒缓"}, headers=auth(staff))
    service_id = second.json()["data"]["id"]
    assert (await api_client.put(f"/api/admin/services/{service_id}", json=SERVICE, headers=auth(staff))).status_code == 409
    assert (await api_client.get(f"/api/admin/services/{service_id}", headers=auth(staff))).json()["data"]["name"] == "腰背舒缓"


# 管理员能删除无预约项目，公开/后台详情随即404，重复删除也404。
async def test_delete_unreferenced_service(api_client, staff):
    created = await api_client.post("/api/admin/services", json=SERVICE, headers=auth(staff))
    service_id = created.json()["data"]["id"]
    assert (await api_client.delete(f"/api/admin/services/{service_id}", headers=auth(staff))).status_code == 200
    assert (await api_client.get(f"/api/services/{service_id}")).status_code == 404
    assert (await api_client.get(f"/api/admin/services/{service_id}", headers=auth(staff))).status_code == 404
    assert (await api_client.delete(f"/api/admin/services/{service_id}", headers=auth(staff))).status_code == 404
    # 删除后名称可以重新使用，新项目仍有自己的ID。
    assert (await api_client.post("/api/admin/services", json=SERVICE, headers=auth(staff))).status_code == 201


# 未登录、运营和普通用户都不能删除项目，原内容应保持可见。
@pytest.mark.parametrize("role,status", [(None, 401), ("operator", 403), ("customer", 403)])
async def test_delete_requires_admin(api_client, staff, role, status):
    created = await api_client.post("/api/admin/services", json=SERVICE, headers=auth(staff))
    service_id = created.json()["data"]["id"]
    headers = {} if role is None else auth(staff, role)
    assert (await api_client.delete(f"/api/admin/services/{service_id}", headers=headers)).status_code == status
    assert (await api_client.get(f"/api/services/{service_id}")).status_code == 200


# 项目有关联预约时拒绝删除；下架后仍能查询原预约快照。
async def test_referenced_service_cannot_be_deleted(api_client, staff):
    created = await api_client.post("/api/admin/services", json=SERVICE, headers=auth(staff))
    service_id = created.json()["data"]["id"]
    start = datetime(2026, 10, 30, 2)
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        db.add(Appointment(user_id=staff["admin"].id, service_id=service_id, service_name_snapshot=SERVICE["name"], price_cent_snapshot=9900,
                           start_at=start, end_at=start + timedelta(minutes=45), occupied_until=start + timedelta(hours=1),
                           request_id=str(uuid4()), check_in_code="123456"))
        await db.commit()
    denied = await api_client.delete(f"/api/admin/services/{service_id}", headers=auth(staff))
    assert denied.status_code == 409 and "下架" in denied.json()["message"]
    assert (await api_client.put(f"/api/admin/services/{service_id}", json={**SERVICE, "published": False}, headers=auth(staff))).status_code == 200
    appointment = (await api_client.get("/api/bookings", headers=auth(staff, audience=WECHAT_AUDIENCE))).json()["data"]["items"][0]
    assert appointment["service_name_snapshot"] == SERVICE["name"] and appointment["price_cent_snapshot"] == 9900


# 项目删除允许合法网页来源预检，实际请求仍需后台令牌。
async def test_delete_cors_and_authentication(api_client):
    response = await api_client.options("/api/admin/services/1", headers={"Origin": "http://127.0.0.1:5174", "Access-Control-Request-Method": "DELETE", "Access-Control-Request-Headers": "authorization"})
    assert response.status_code == 200 and "DELETE" in response.headers["access-control-allow-methods"]
    assert (await api_client.delete("/api/admin/services/1")).status_code == 401


# 跳过前置查重模拟并发窗口，确认SQLite真实唯一约束阻止第二次写入且会话可继续使用。
async def test_database_unique_constraint_and_recovery(api_client, staff, monkeypatch):
    monkeypatch.setattr(crud, "check_service_name", AsyncMock())
    assert (await api_client.post("/api/admin/services", json=SERVICE, headers=auth(staff))).status_code == 201
    assert (await api_client.post("/api/admin/services", json=SERVICE, headers=auth(staff))).status_code == 409
    assert (await api_client.post("/api/admin/services", json={**SERVICE, "name": "其他项目"}, headers=auth(staff))).status_code == 201


# 原始错误分类只转换名称唯一冲突；其他数据库异常须继续交给统一处理器。
@pytest.mark.parametrize("original,expected", [(Exception(1062, "uq_service_type_name"), BusinessError), (Exception(3819, "ck_service_price"), IntegrityError)])
async def test_commit_error_rolls_back(original, expected):
    db = AsyncMock()
    db.commit.side_effect = IntegrityError("test-only", {}, original)
    with pytest.raises(expected):
        await crud.commit_service(db)
    db.rollback.assert_awaited_once()


# 编辑目标在提交前被删除时返回不存在，避免将并发删除误认为成功编辑。
async def test_concurrent_delete_during_update_rolls_back():
    db = AsyncMock()
    db.commit.side_effect = StaleDataError("test-only")
    with pytest.raises(BusinessError) as failure:
        await crud.commit_service(db)
    assert failure.value.code == 400001
    db.rollback.assert_awaited_once()


# 创建必须选择分类，编辑可省略保留；显式非法ID仍不能保存。
@pytest.mark.parametrize("method", ["POST", "PUT"])
@pytest.mark.parametrize("value", ["missing", None, 0, -1, "类别", 1.5])
async def test_category_id_creation_and_partial_update(api_client, staff, method, value):
    data = SERVICE.copy()
    path = "/api/admin/services"
    if method == "PUT":
        created = await api_client.post(path, json=data, headers=auth(staff))
        path += f"/{created.json()["data"]['id']}"
    if value == "missing":
        data.pop("category_id")
    else:
        data["category_id"] = value
    response = await api_client.request(method, path, json=data, headers=auth(staff))
    expected_status = 200 if method == "PUT" and value == "missing" else 422
    assert response.status_code == expected_status
    if method == "PUT":
        assert (await api_client.get(path, headers=auth(staff))).json()["data"]["category_id"] == 1
    else:
        assert (await api_client.get(path, headers=auth(staff))).json()["data"]["items"] == []


# 前后台列表在分页前按分类ID筛选，公开列表只返回上架项目。
async def test_category_filter_and_pagination(api_client, staff):
    records = [
        {**SERVICE, "name": "单项养生"},
        {**SERVICE, "name": "组合养生", "category_id": 2},
        {**SERVICE, "name": "下架组合", "category_id": 2, "published": False},
        {**SERVICE, "name": "组合生活", "business_type": "life_service", "category_id": 4, "duration_minutes": None},
    ]
    for order, data in enumerate(records):
        response = await api_client.post("/api/admin/services", json={**data, "sort_order": order}, headers=auth(staff))
        assert response.status_code == 201 and response.json()["data"]["category_id"] == data["category_id"]
    query = {"business_type": "wellness", "category_id": 2}
    assert [item["name"] for item in (await api_client.get("/api/services", params=query)).json()["data"]["items"]] == ["组合养生"]
    admin = await api_client.get("/api/admin/services", params={**query, "offset": 1, "limit": 1}, headers=auth(staff))
    assert [item["name"] for item in admin.json()["data"]["items"]] == ["下架组合"]
    assert (await api_client.get("/api/services?category_id=999999")).json()["data"]["items"] == []
    assert (await api_client.get("/api/services?category_id=0")).status_code == 422


# 局部编辑保留未提交资料，明确的0、false和空串按字段类型保存。
async def test_service_partial_fields_preserve_unsupplied_values(api_client, staff):
    headers = auth(staff, "operator")
    created = await api_client.post("/api/admin/services", headers=headers,
                                    json={**SERVICE, "description": "保留的介绍", "sort_order": 7})
    assert created.status_code == 201
    expected = created.json()["data"]
    path = f"/api/admin/services/{expected['id']}"
    for changes in ({"price_cent": 0}, {"published": False}, {"sort_order": 0},
                    {"description": ""}, {"name": "局部编辑项目"}, {"duration_minutes": 30},
                    {"category_id": 2}, {}):
        saved = await api_client.put(path, headers=headers, json=changes)
        assert saved.status_code == 200, saved.text
        expected.update(changes)
        if "category_id" in changes:
            expected["category_name"] = saved.json()["data"]["category_name"]
        assert saved.json()["data"] == expected

    # 创建仍须提供完整业务字段，编辑放宽省略不会放宽创建。
    incomplete = await api_client.post("/api/admin/services", headers=headers, json={"price_cent": 0})
    assert incomplete.status_code == 422


# 锁内合并后仍检查业务类型、分类和时长；校验失败不能改动其他提交项。
async def test_partial_service_merge_validates_business_rules(api_client, staff):
    headers = auth(staff)
    created = await api_client.post("/api/admin/services", headers=headers, json=SERVICE)
    original = created.json()["data"]
    path = f"/api/admin/services/{original['id']}"
    for changes in ({"business_type": "life_service"}, {"duration_minutes": None},
                    {"category_id": 3}, {"name": "不应写入", "duration_minutes": None}):
        failed = await api_client.put(path, headers=headers, json=changes)
        assert failed.status_code in (409, 422), failed.text
        assert (await api_client.get(path, headers=headers)).json()["data"] == original

    changed = await api_client.put(path, headers=headers, json={
        "business_type": "life_service", "category_id": 3, "duration_minutes": None,
    })
    assert changed.status_code == 200, changed.text
    saved = changed.json()["data"]
    assert saved["business_type"] == "life_service" and saved["duration_minutes"] is None
    assert saved["price_cent"] == original["price_cent"] and saved["name"] == original["name"]


# 允许省略仍拒绝非法空值和额外字段，合并错误保留统一中文响应。
@pytest.mark.parametrize("changes", [
    {"name": None}, {"business_type": None}, {"category_id": None},
    {"price_cent": None}, {"description": None}, {"published": None}, {"sort_order": None},
    {"detail_images": None}, {"name": ""}, {"role": "admin"},
])
async def test_partial_service_invalid_values_are_not_saved(api_client, staff, changes):
    headers = auth(staff)
    created = await api_client.post("/api/admin/services", headers=headers, json=SERVICE)
    original = created.json()["data"]
    path = f"/api/admin/services/{original['id']}"
    failed = await api_client.put(path, headers=headers, json=changes)
    assert failed.status_code == 422 and failed.json()["code"] == 100001
    assert (await api_client.get(path, headers=headers)).json()["data"] == original


# 验证分类排序默认值、运营权限和只改一个字段时的保存边界。
async def test_category_sort_order_create_and_partial_update(api_client, staff):
    path = "/api/admin/services/categories"
    headers = auth(staff, "operator")
    body = {"name": "首页优先", "business_type": "wellness"}
    created = await api_client.post(path, headers=headers, json=body)
    assert created.status_code == 201
    category = created.json()["data"]
    assert category["sort_order"] == 100
    detail = f"{path}/{category['id']}"

    for patch, expected in (({"sort_order": 0}, ("首页优先", 0)), ({"name": "推荐"}, ("推荐", 0)), ({}, ("推荐", 0))):
        response = await api_client.put(detail, headers=headers, json=patch)
        assert response.status_code == 200
        saved = response.json()["data"]
        assert (saved["name"], saved["sort_order"]) == expected

    for patch in ({"sort_order": None}, {"sort_order": -1}, {"sort_order": 2147483648}, {"name": None}, {"business_type": "life_service"}):
        response = await api_client.put(detail, headers=headers, json=patch)
        assert (response.status_code, response.json()["code"]) == (422, 100001)
    for value in (None, -1, 2147483648):
        response = await api_client.post(path, headers=headers, json={**body, "sort_order": value})
        assert response.status_code == 422

    categories = (await api_client.get(path, headers=headers, params={"business_type": "wellness"})).json()["data"]["items"]
    assert [item["id"] for item in categories] == [category["id"], *sorted(item["id"] for item in categories[1:])]
    assert categories[0] == {**category, "name": "推荐", "sort_order": 0}


# 公开列表省略 limit 时取齐；显式分页和后台默认页大小继续按原协议。
async def test_public_services_can_return_all_matching_items(api_client, staff, service_categories):
    category_id = service_categories[("wellness", "单项")]
    await api_client.put(
        f"/api/admin/services/categories/{category_id}", headers=auth(staff), json={"sort_order": 8},
    )
    body = {**SERVICE, "category_id": category_id, "description": ""}
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        db.add_all([ServiceItem(**{**body, "name": f"展示项目 {index:02}"}) for index in range(23)])
        db.add(ServiceItem(**{**body, "name": "下架项目", "published": False}))
        await db.commit()

    filters = {"business_type": "wellness", "category_id": category_id}
    for params, expected_offset, expected_limit, expected_count in (
        ({}, 0, None, 23), ({"offset": 20}, 20, None, 3), ({"offset": 30}, 30, None, 0),
        ({"offset": 20, "limit": 2}, 20, 2, 2), ({"limit": 2}, 0, 2, 2),
    ):
        response = await api_client.get("/api/services", params={**filters, **params})
        assert response.status_code == 200
        page = response.json()["data"]
        assert list(page) == ["total", "offset", "limit", "items"]
        assert (page["total"], page["offset"], page["limit"]) == (23, expected_offset, expected_limit)
        assert [item["name"] for item in page["items"]] == [
            f"展示项目 {index:02}" for index in range(expected_offset, expected_offset + expected_count)
        ]
        assert all(item["category_sort_order"] == 8 for item in page["items"])
    page = (await api_client.get("/api/services", params={"category_id": 999999})).json()["data"]
    assert page == {"total": 0, "offset": 0, "limit": None, "items": []}
    for value in ("0", "101", "", "null"):
        assert (await api_client.get("/api/services", params={"limit": value})).status_code == 422

    admin_page = (await api_client.get("/api/admin/services", params=filters, headers=auth(staff))).json()["data"]
    assert admin_page["total"] == 24 and admin_page["limit"] == 20 and len(admin_page["items"]) == 20
    assert "category_sort_order" not in admin_page["items"][0]


# 首页先选有上架项目的首个养生分类，再取组内前两项，单项目分类不跨组补齐。
async def test_home_preview_selects_the_first_eligible_wellness_category(api_client, staff, service_categories):
    homes = "/api/services/home-preview"
    headers = auth(staff)
    initial = await api_client.get(homes)
    assert initial.status_code == 200 and initial.json()["data"] == {"category": None, "items": []}

    categories = "/api/admin/services/categories"
    for key, order in ((("wellness", "组合"), 0), (("life_service", "单项"), 0), (("wellness", "单项"), 1)):
        response = await api_client.put(f"{categories}/{service_categories[key]}", headers=headers, json={"sort_order": order})
        assert response.status_code == 200
    featured = await api_client.post(
        categories, headers=headers, json={"name": "推荐", "business_type": "wellness", "sort_order": 9},
    )
    later = await api_client.post(
        categories, headers=headers, json={"name": "备用养生", "business_type": "wellness", "sort_order": 9},
    )
    assert (featured.status_code, later.status_code) == (201, 201)
    selected, next_category = (response.json()["data"] for response in (featured, later))
    assert selected["id"] < next_category["id"]

    records = [
        {**SERVICE, "name": "仅下架分类", "category_id": service_categories[("wellness", "单项")], "published": False},
        {**SERVICE, "name": "生活服务", "business_type": "life_service", "category_id": service_categories[("life_service", "单项")], "duration_minutes": None},
        {**SERVICE, "name": "下一组的首项", "category_id": next_category["id"], "sort_order": 0},
        {**SERVICE, "name": "推荐较后", "category_id": selected["id"], "sort_order": 20},
        {**SERVICE, "name": "推荐在前一", "category_id": selected["id"], "sort_order": 5},
        {**SERVICE, "name": "推荐在前二", "category_id": selected["id"], "sort_order": 5},
        {**SERVICE, "name": "已下架推荐", "category_id": selected["id"], "sort_order": 0, "published": False},
    ]
    projects = []
    for body in records:
        response = await api_client.post("/api/admin/services", json=body, headers=headers)
        assert response.status_code == 201
        projects.append((response.json()["data"]["id"], body))

    preview = (await api_client.get(homes)).json()["data"]
    assert preview["category"] == selected
    assert [item["name"] for item in preview["items"]] == ["推荐在前一", "推荐在前二"]
    assert all(item["detail_images"] == [] for item in preview["items"])
    public_categories = (await api_client.get("/api/services/categories", params={"business_type": "wellness"})).json()["data"]["items"]
    assert public_categories == [selected, next_category]

    response = await api_client.put(
        f"{categories}/{next_category['id']}", headers=headers, json={"sort_order": 2},
    )
    assert response.status_code == 200
    preview = (await api_client.get(homes)).json()["data"]
    assert preview["category"] == {**next_category, "sort_order": 2}
    assert [item["name"] for item in preview["items"]] == ["下一组的首项"]

    project_id, body = projects[2]
    response = await api_client.put(f"/api/admin/services/{project_id}", json={**body, "published": False}, headers=headers)
    assert response.status_code == 200
    assert (await api_client.get(homes)).json()["data"]["category"] == selected


# 更换分类仍直接使用请求价格和时长，不从单项/组合推导，也不新增子项目。
@pytest.mark.parametrize("category_id", [1, 2])
async def test_classification_does_not_change_booking(api_client, staff, monkeypatch, category_id):
    monkeypatch.setattr(booking, "now_in_store", lambda: datetime(2026, 10, 30, 6, tzinfo=booking.BOOKING_ZONE))
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        db.add(StoreProfile(id=1, name="分类测试门店", introduction="", address="", phone="", open_time=time(7, 30), close_time=time(21, 30)))
        await db.commit()
    data = {**SERVICE, "category_id": category_id, "price_cent": 12345, "duration_minutes": 30}
    created = await api_client.post("/api/admin/services", json=data, headers=auth(staff))
    service_id = created.json()["data"]["id"]
    cards = (await api_client.get(f"/api/services/{service_id}/time-slots?date=2026-10-31")).json()["data"]["slots"]
    assert cards[0]["start_time"] == "07:30" and cards[0]["end_time"] == "08:00"
    request = {"service_id": service_id, "date": "2026-10-31", "start_time": "10:00", "request_id": str(uuid4())}
    response = await api_client.post("/api/bookings", json=request, headers=auth(staff, audience=WECHAT_AUDIENCE))
    assert response.status_code == 201
    assert response.json()["data"]["price_cent_snapshot"] == 12345
    assert response.json()["data"]["end_at"] == "2026-10-31T10:30:00+08:00"
    assert response.json()["data"]["occupied_until"] == "2026-10-31T10:45:00+08:00"
    assert "category_id" not in response.json()["data"] and "replayed" not in response.json()["data"]

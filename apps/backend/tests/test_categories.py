"""独立分类回归：验证自定义名称、权限、类型归属、统一改名和引用保护。"""

from contextlib import aclosing

import pytest
from sqlalchemy.exc import IntegrityError

from db.connection import get_db
from main import app
from models.service import ServiceItem
from test_service_rules import SERVICE, auth, staff


pytestmark = pytest.mark.anyio
PATH = "/api/admin/services/categories"


# 独立分类先于项目存在，后台可选空分类，公开不展示空分类；运营可维护分类名称。
async def test_category_create_rename_and_visibility(api_client, staff):
    data = {"name": " 肩颈专项 / A ", "business_type": "wellness"}
    created = await api_client.post(PATH, json=data, headers=auth(staff, "operator"))
    assert created.status_code == 201
    category = created.json()["data"]
    assert category["name"] == "肩颈专项 / A"
    assert category in (await api_client.get(PATH, headers=auth(staff))).json()["data"]["items"]
    assert (await api_client.get("/api/services/categories")).json()["data"]["items"] == []
    response = await api_client.post("/api/admin/services", json={**SERVICE, "category_id": category["id"]}, headers=auth(staff))
    service_id = response.json()["data"]["id"]
    assert (await api_client.get("/api/services/categories")).json()["data"]["items"] == [category]
    renamed = await api_client.put(f"{PATH}/{category['id']}", json={"name": "新的专项"}, headers=auth(staff, "operator"))
    assert renamed.status_code == 200
    service = (await api_client.get(f"/api/services/{service_id}")).json()["data"]
    assert service["category_name"] == "新的专项" and service["category_id"] == category["id"]
    assert service["price_cent"] == 9900 and service["duration_minutes"] == 45
    assert "service_kind" not in service


# 分类名称独立校验，自定义中文、英文和符号可用，但空白、控制字符和超长值不能保存。
@pytest.mark.parametrize("name", ["", "  ", None, 123, "类" * 33, "护理\n项目", "护理\t项目"])
async def test_invalid_category_name(api_client, staff, name):
    response = await api_client.post(PATH, json={"name": name, "business_type": "wellness"}, headers=auth(staff))
    assert response.status_code == 422


# 同类型分类重名拒绝，不同类型可同名；改名冲突回滚且不改变业务类型。
async def test_category_name_scope_and_rename_conflict(api_client, staff):
    duplicate = await api_client.post(PATH, json={"name": " 单项 ", "business_type": "wellness"}, headers=auth(staff))
    assert duplicate.status_code == 409
    assert (await api_client.put(f"{PATH}/1", json={"name": "组合"}, headers=auth(staff))).status_code == 409
    assert (await api_client.get(PATH, params={"business_type": "wellness"}, headers=auth(staff))).json()["data"]["items"][0]["name"] == "单项"
    response = await api_client.put(f"{PATH}/1", json={"name": "改名", "business_type": "life_service"}, headers=auth(staff))
    assert response.status_code == 422
    response = await api_client.put(f"{PATH}/999999", json={"name": "改名"}, headers=auth(staff))
    assert response.status_code == 404


# 删除分类仅管理员可做；下架项目仍引用分类，须先移走项目才能删除。
async def test_category_delete_requires_empty_and_admin(api_client, staff):
    assert (await api_client.delete(f"{PATH}/2", headers=auth(staff, "operator"))).status_code == 403
    service = await api_client.post("/api/admin/services", json={**SERVICE, "published": False}, headers=auth(staff))
    assert (await api_client.delete(f"{PATH}/1", headers=auth(staff))).status_code == 409
    assert (await api_client.delete(f"/api/admin/services/{service.json()["data"]['id']}", headers=auth(staff))).status_code == 200
    assert (await api_client.delete(f"{PATH}/1", headers=auth(staff))).status_code == 200
    assert (await api_client.delete(f"{PATH}/1", headers=auth(staff))).status_code == 404


# 项目不能选择不存在或业务类型不匹配的分类，直接写数据库也受联合外键保护。
async def test_category_membership_and_database_constraint(api_client, staff):
    missing = await api_client.post("/api/admin/services", json={**SERVICE, "category_id": 999999}, headers=auth(staff))
    mismatch = await api_client.post("/api/admin/services", json={**SERVICE, "category_id": 3}, headers=auth(staff))
    assert missing.status_code == 404 and mismatch.status_code == 409
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        db.add(ServiceItem(**{**SERVICE, "category_id": 3, "description": ""}))
        with pytest.raises(IntegrityError):
            await db.commit()
        await db.rollback()
    assert (await api_client.get("/api/services")).json()["data"]["items"] == []


# 新管理入口全部复用JWT和角色保护，未登录401，普通用户403。
@pytest.mark.parametrize("method,suffix,data", [
    ("GET", "", None),
    ("POST", "", {"name": "新分类", "business_type": "wellness"}),
    ("PUT", "/1", {"name": "新名称"}),
    ("DELETE", "/1", None),
])
async def test_category_authentication(api_client, staff, method, suffix, data):
    assert (await api_client.request(method, PATH + suffix, json=data)).status_code == 401
    assert (await api_client.request(method, PATH + suffix, json=data, headers=auth(staff, "customer"))).status_code == 403

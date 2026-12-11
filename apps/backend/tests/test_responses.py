"""成功响应回归：验证统一外层、分页总数与权限筛选，以及保留原格式的接口。"""

import pytest

from test_permissions import accounts, auth_headers, SERVICE, TEST_PASSWORD


pytestmark = pytest.mark.anyio


# 检查所有已实现业务接口的文档外层，令牌和运行检查保留原协议。
async def test_success_schema_and_exceptions(api_client):
    schema = (await api_client.get("/openapi.json")).json()
    exceptions = {"/health", "/ready", "/api/admin/auth/login"}
    for path, operations in schema["paths"].items():
        if path in exceptions:
            continue
        for operation in operations.values():
            response = next(value for status, value in operation["responses"].items() if status in {"200", "201"})
            reference = response["content"]["application/json"]["schema"]["$ref"]
            model = schema["components"]["schemas"][reference.split("/")[-1]]
            assert set(model["properties"]) == {"code", "message", "data"}
            assert model["properties"]["code"]["const"] == 0
    assert (await api_client.get("/ready")).json() == {"status": "ok", "database": "ok"}
    health = (await api_client.get("/health")).json()
    assert health["status"] == "ok" and "code" not in health


# 登录仍返回顶层令牌；本人资料放入data且严格使用原白名单。
async def test_token_and_current_account(api_client, accounts):
    login = await api_client.post("/api/admin/auth/login", data={"username": "test_admin", "password": TEST_PASSWORD})
    assert login.status_code == 200
    assert "access_token" in login.json() and "data" not in login.json()
    me = (await api_client.get("/api/admin/auth/me", headers=auth_headers(accounts, "admin"))).json()
    assert set(me) == {"code", "message", "data"} and me["code"] == 0
    assert set(me["data"]) == {"id", "username", "role", "is_active", "must_change_password", "display_name", "avatar"}


# 无数据动作仍使用HTTP200，重复删除使用统一分类不存在错误。
async def test_no_data_action_and_original_error(api_client, accounts):
    path = "/api/admin/services/categories/2"
    response = await api_client.delete(path, headers=auth_headers(accounts, "admin"))
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "分类已删除。", "data": None}
    repeated = await api_client.delete(path, headers=auth_headers(accounts, "admin"))
    assert repeated.status_code == 404 and repeated.json()["code"] == 410001


# 分类少量数据不分页，保留空列表成功语义，不伪造分页总数和参数。
async def test_non_paginated_categories(api_client, accounts):
    public = (await api_client.get("/api/services/categories")).json()
    assert public == {"code": 0, "message": "查询成功。", "data": {"items": []}}
    private = (await api_client.get("/api/admin/services/categories", headers=auth_headers(accounts, "admin"))).json()
    assert set(private["data"]) == {"items"} and len(private["data"]["items"]) == 4


# 账号越界页保留实际总数和原offset，不能把空页误报成没有任何账号。
async def test_user_page_and_out_of_range(api_client, accounts):
    for offset, expected_count in ((0, 1), (100, 0)):
        response = await api_client.get("/api/admin/users", params={"offset": offset, "limit": 1}, headers=auth_headers(accounts, "admin"))
        assert response.status_code == 200
        page = response.json()["data"]
        assert page["total"] == 3 and page["offset"] == offset and page["limit"] == 1
        assert len(page["items"]) == expected_count


# 公开总数不能包含下架项目；总数和本页共同遵守业务类型及分类筛选。
@pytest.mark.parametrize("path,query,expected_total", [
    ("/api/services", {"business_type": "wellness", "category_id": 1}, 1),
    ("/api/admin/services", {"business_type": "wellness", "category_id": 1}, 2),
    ("/api/services", {"business_type": "wellness"}, 2),
    ("/api/admin/services", {"business_type": "wellness"}, 3),
    ("/api/services", {"business_type": "life_service", "category_id": 1}, 0),
    ("/api/services", {"category_id": 999999}, 0),
])
async def test_service_page_counts_use_same_filters(api_client, accounts, path, query, expected_total):
    auth = auth_headers(accounts, "admin")
    changes = [
        {"name": "公开单项", "category_id": 1},
        {"name": "下架单项", "category_id": 1, "published": False},
        {"name": "公开组合", "category_id": 2},
        {"name": "理发", "business_type": "life_service", "category_id": 3, "duration_minutes": None},
    ]
    for change in changes:
        assert (await api_client.post("/api/admin/services", json={**SERVICE, **change}, headers=auth)).status_code == 201
    for offset in (0, 100):
        response = await api_client.get(path, params={**query, "offset": offset, "limit": 1}, headers=auth)
        assert response.status_code == 200
        page = response.json()["data"]
        assert page["total"] == expected_total
        assert page["offset"] == offset and page["limit"] == 1
        assert len(page["items"]) == (1 if offset == 0 and expected_total else 0)


# 实际JSON与OpenAPI使用同一顺序，长图片与列表明细置后。
async def test_response_field_order_matches_openapi_and_json(api_client, accounts):
    from schemas.auth import WechatUserRead
    from schemas.booking_control import RestrictionListRead
    from schemas.media import MediaAdminRead
    admin = auth_headers(accounts, "admin")
    await api_client.put("/api/admin/store", json={"name": "排序测试", "open_time": "07:30", "close_time": "21:30"}, headers=admin)
    schemas = (await api_client.get("/openapi.json")).json()["components"]["schemas"]
    for path, model_name in (("/api/store", "StoreRead"), ("/api/admin/store", "StoreAdminRead")):
        data = (await api_client.get(path, headers=admin)).json()["data"]
        assert list(data) == list(schemas[model_name]["properties"])
        assert list(data)[0] == "id" and list(data)[-2:] == ["introduction", "images"]
    page = (await api_client.get("/api/admin/users", headers=admin)).json()["data"]
    assert list(page) == ["total", "offset", "limit", "items"]
    me = (await api_client.get("/api/admin/auth/me", headers=admin)).json()["data"]
    assert list(me)[-1] == "avatar"
    for model, last in ((WechatUserRead, "avatar"), (MediaAdminRead, "usages"), (RestrictionListRead, "items")):
        assert list(model.model_fields)[-1] == last
        assert list(schemas[model.__name__]["properties"])[-1] == last
    request = schemas["StoreSave"]
    assert not request.get("required")
    for field in ("name", "open_time", "close_time"):
        assert request["properties"][field]["type"] == "string"
        assert "default" not in request["properties"][field]

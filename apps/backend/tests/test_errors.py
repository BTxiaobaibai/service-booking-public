"""错误协议回归：用隔离请求验证已审核编号、中文、脱敏、响应头及服务端兜底。"""

from contextlib import aclosing
from pathlib import Path
import re
from unittest.mock import AsyncMock, Mock

from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from config import app_config
from crud import store as store_crud, user as user_crud
from db.connection import get_db
from error_codes import BusinessError, ERROR_DEFINITIONS, ErrorCode
from main import app
from models.user import User
from security import WECHAT_AUDIENCE, create_access_token
from test_permissions import accounts, auth_headers, SERVICE, STORE, TEST_PASSWORD


pytestmark = pytest.mark.anyio


# 冻结审核编号：禁止漏登记、重复编号或未经审核悄悄增加协议编号。
def test_approved_code_inventory():
    expected = (
        set(range(100001, 100005)) | {100099} | set(range(100101, 100118)) | {100199}
        | set(range(200001, 200018)) | set(range(200019, 200023)) | set(range(300001, 300004))
        | set(range(400001, 400006)) | set(range(410001, 410006))
        | set(range(500001, 500032)) | set(range(600001, 600009)) | set(range(900001, 900011)) | {900099}
    )
    assert len(expected) == 107
    assert {int(code) for code in ErrorCode} == expected | {0}
    assert {int(code) for code in ERROR_DEFINITIONS} == expected
    assert all(status >= 400 and message for status, message in ERROR_DEFINITIONS.values())


# 验证框架和业务错误的文档使用同一失败模型，422不能继续描述旧detail。
async def test_error_openapi_models(api_client):
    schema = (await api_client.get("/openapi.json")).json()
    for path, operations in schema["paths"].items():
        if not path.startswith("/api/"):
            continue
        for operation in operations.values():
            for status, response in operation["responses"].items():
                if status in {"400", "401", "403", "404", "405", "409", "413", "422", "429", "500", "503"}:
                    assert response["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorResponse")
    error = schema["components"]["schemas"]["ErrorResponse"]
    assert set(error["properties"]) == {"code", "message", "data"}


# 验证实际字段错误：沿用原校验边界，用编号和位置定位，不回显输入。
@pytest.mark.parametrize("changes,removed,expected,field", [
    ({}, "category_id", 100101, "category_id"),
    ({"duration_minutes": ""}, None, 100104, "duration_minutes"),
    ({"published": "invalid-state"}, None, 100105, "published"),
    ({"name": 123}, None, 100106, "name"),
    ({"business_type": "invalid-kind"}, None, 100107, "business_type"),
    ({"name": "  "}, None, 100108, "name"),
    ({"name": "x" * 101}, None, 100109, "name"),
    ({"price_cent": -1}, None, 100110, "price_cent"),
    ({"duration_minutes": 1455}, None, 100111, "duration_minutes"),
    ({"duration_minutes": 31}, None, 100112, "duration_minutes"),
    ({"id": 123}, None, 100117, "id"),
    ({"duration_minutes": None}, None, 400004, None),
    ({"business_type": "life_service", "category_id": 3}, None, 400005, None),
])
async def test_field_error_codes(api_client, accounts, changes, removed, expected, field):
    payload = {**SERVICE, **changes}
    if removed:
        payload.pop(removed)
    response = await api_client.post("/api/admin/services", json=payload, headers=auth_headers(accounts, "admin"))
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == 100001 and body["message"] == "请检查填写内容。"
    errors = body["data"]["errors"]
    assert any(error["code"] == expected and (field is None or error["loc"][-1] == field) for error in errors)
    assert all(set(error) == {"code", "loc", "message"} for error in errors)


# 验证格式和结构类错误，包括非法JSON、多余字段以外的真实请求边界。
@pytest.mark.parametrize("path,payload,expected", [
    ("/api/admin/services/categories", {"name": "bad\nname", "business_type": "wellness"}, 100113),
    ("/api/bookings", {"service_id": 1, "date": "not-date", "start_time": "10:00", "request_id": "773e6c12-5c4f-482e-a90f-ea3748e372e1"}, 100114),
    ("/api/bookings", {"service_id": 1, "date": "2026-11-05", "start_time": "bad-time", "request_id": "773e6c12-5c4f-482e-a90f-ea3748e372e1"}, 100115),
    ("/api/bookings", {"service_id": 1, "date": "2026-11-05", "start_time": "10:00", "request_id": "bad-uuid"}, 100116),
    ("/api/bookings", {"service_id": 1, "date": "2026-11-05", "start_time": "10:00:01", "request_id": "773e6c12-5c4f-482e-a90f-ea3748e372e1"}, 500008),
])
async def test_format_error_codes(api_client, accounts, path, payload, expected, monkeypatch):
    auth = auth_headers(accounts, "admin")
    if path == "/api/bookings":
        appid = "wx_isolated_error_codes"
        monkeypatch.setattr(app_config, "WECHAT_APP_ID", appid)
        async with aclosing(app.dependency_overrides[get_db]()) as sessions:
            db = await anext(sessions)
            customer = User(wechat_appid=appid, wechat_openid="validation_customer")
            db.add(customer)
            await db.commit()
        auth = {"Authorization": f"Bearer {create_access_token(customer.id, audience=WECHAT_AUDIENCE)}"}
    response = await api_client.post(path, json=payload, headers=auth)
    assert response.status_code == 422 and response.json()["code"] == 100001
    assert expected in {error["code"] for error in response.json()["data"]["errors"]}


# 验证跨字段门店规则仍由原Schema执行，返回可识别业务原因且不写入。
@pytest.mark.parametrize("changes,expected", [
    ({"open_time": "07:31"}, 300002),
    ({"close_time": "07:30"}, 300003),
])
async def test_store_rule_codes(api_client, accounts, changes, expected):
    response = await api_client.put("/api/admin/store", json={**STORE, **changes}, headers=auth_headers(accounts, "admin"))
    assert response.status_code == 422
    assert response.json()["data"]["errors"][0]["code"] == expected
    assert (await api_client.get("/api/store")).json()["code"] == 300001


# 验证错误正文和列表正文都不回显原始密码，保留所有字段问题。
async def test_json_body_and_multiple_errors(api_client, accounts):
    auth = auth_headers(accounts, "admin")
    broken = await api_client.post("/api/admin/users", content='{"password":"SECRET"', headers={**auth, "Content-Type": "application/json"})
    assert broken.status_code == 422 and broken.json()["data"]["errors"][0]["code"] == 100102
    assert "SECRET" not in broken.text
    array = await api_client.post("/api/admin/users", json=[{"password": "SECRET"}], headers=auth)
    assert array.status_code == 422 and array.json()["data"]["errors"][0]["code"] == 100103
    assert "SECRET" not in array.text
    multiple = await api_client.post("/api/admin/services", json={**SERVICE, "duration_minutes": 31, "price_cent": -1}, headers=auth)
    assert {error["code"] for error in multiple.json()["data"]["errors"]} == {100110, 100112}


# 验证缺少凭据、角色与版本失效分别编码，注销后不能误用旧JWT。
async def test_authentication_codes(api_client, accounts):
    missing = await api_client.get("/api/admin/auth/me")
    assert missing.status_code == 401 and missing.json()["code"] == 200001
    assert missing.headers["www-authenticate"] == "Bearer"
    invalid = await api_client.get("/api/admin/auth/me", headers={"Authorization": "Bearer invalid-token"})
    assert invalid.status_code == 401 and invalid.json()["code"] == 200002
    customer = await api_client.get("/api/admin/auth/me", headers=auth_headers(accounts, "customer"))
    assert customer.status_code == 403 and customer.json()["code"] == 200006
    denied = await api_client.put("/api/admin/store", json=STORE, headers=auth_headers(accounts, "operator"))
    assert denied.status_code == 403 and denied.json()["code"] == 200007
    auth = auth_headers(accounts, "admin")
    assert (await api_client.post("/api/admin/auth/logout", headers=auth)).json()["code"] == 0
    revoked = await api_client.get("/api/admin/auth/me", headers=auth)
    assert revoked.status_code == 401 and revoked.json()["code"] == 200003
    assert revoked.json()["message"] == "当前登录已失效，请重新登录。"


# 验证冷却错误编号和浏览器可读等待头，失败状态仍在错误响应前持久化。
async def test_rate_limit_headers_and_code(api_client, accounts):
    headers = {"Origin": "http://127.0.0.1:5174"}
    for attempt in range(5):
        response = await api_client.post("/api/admin/auth/login", headers=headers, data={"username": "test_admin", "password": "Wrong isolated test password!"})
        assert response.json()["code"] == (200005 if attempt < 4 else 200009)
    assert response.status_code == 429 and 0 < int(response.headers["retry-after"]) <= 600
    assert "Retry-After" in response.headers["access-control-expose-headers"]
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        stored = await user_crud.get_user(await anext(sessions), accounts["admin"].id)
        assert stored.login_failed_count == 5 and stored.login_locked_until is not None


# 验证业务拒绝区分资源类别，框架不存在与错误方法也走统一协议。
async def test_resource_and_http_codes(api_client, accounts):
    assert (await api_client.get("/api/store")).json()["code"] == 300001
    assert (await api_client.get("/api/services/999")).json()["code"] == 400001
    category = await api_client.delete("/api/admin/services/categories/999", headers=auth_headers(accounts, "admin"))
    assert category.json()["code"] == 410001
    missing = await api_client.get("/api/not-a-real-route")
    assert missing.status_code == 404 and missing.json()["code"] == 100002
    method = await api_client.delete("/api/admin/auth/me")
    assert method.status_code == 405 and method.json()["code"] == 100003 and "GET" in method.headers["allow"]


# 验证数据库唯一错误仅在确认为用户名冲突时转换，其他约束继续交由数据库处理器。
@pytest.mark.parametrize("original,expected", [
    (Exception(1062, "uq_users_username"), BusinessError),
    (Exception(3819, "ck_users_role"), IntegrityError),
])
async def test_username_constraint_classification(original, expected):
    db = AsyncMock()
    db.add = Mock()
    db.commit.side_effect = IntegrityError("test-only", {}, original)
    with pytest.raises(expected) as failure:
        await user_crud.create_user(db, "isolated_user", "fake-hash", "operator")
    if expected is BusinessError:
        assert failure.value.code == 200014
    db.rollback.assert_awaited_once()


# 验证未知程序异常及响应模型错误属于服务端500，对外与应用日志均不带异常正文。
@pytest.mark.parametrize("kind,expected,status", [
    ("unknown", 900099, 500),
    ("response", 900006, 500),
    ("database", 900002, 503),
    ("constraint", 900003, 409),
])
@pytest.mark.parametrize("origin", ["http://127.0.0.1:5174", "https://untrusted.invalid"])
async def test_server_error_safety_and_cors(api_client, monkeypatch, caplog, kind, expected, status, origin):
    secret = "NEVER_ECHO_TEST_SECRET"
    if kind == "response":
        replacement = AsyncMock(return_value={"id": "bad-id"})
    else:
        failure = {
            "unknown": RuntimeError(secret),
            "database": SQLAlchemyError(secret),
            "constraint": IntegrityError(secret, {"password": secret}, Exception(secret)),
        }[kind]
        replacement = AsyncMock(side_effect=failure)
    monkeypatch.setattr(store_crud, "get_store", replacement)
    transport = ASGITransport(app=app, client=("127.0.0.1", 50000), raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        response = await client.get("/api/store", headers={"Origin": origin})
    assert response.status_code == status and response.json()["code"] == expected
    assert response.json()["data"] is None
    assert secret not in response.text and secret not in caplog.text
    if origin.startswith("http://127.0.0.1"):
        assert response.headers["access-control-allow-origin"] == origin
    else:
        assert "access-control-allow-origin" not in response.headers


# 验证新响应没有扩展创建成功内容，分类空交集保持成功。
async def test_success_and_conflict_regression(api_client, accounts):
    auth = auth_headers(accounts, "admin")
    first = await api_client.post("/api/admin/services", json=SERVICE, headers=auth)
    assert first.status_code == 201 and first.json()["code"] == 0
    duplicate = await api_client.post("/api/admin/services", json=SERVICE, headers=auth)
    assert duplicate.status_code == 409 and duplicate.json()["code"] == 400002
    mismatch = await api_client.post("/api/admin/services", json={**SERVICE, "name": "分类不匹配测试", "category_id": 3}, headers=auth)
    assert mismatch.status_code == 409 and mismatch.json()["code"] == 410004
    empty = await api_client.get("/api/services", params={"business_type": "life_service", "category_id": 1})
    assert empty.status_code == 200 and empty.json()["code"] == 0 and empty.json()["data"]["items"] == []


# 验证未登录检查仍早于数据库访问，数据库未配置也不能改变原来的401优先级。
async def test_missing_token_before_database_dependency(api_client, monkeypatch):
    from db import connection
    override = app.dependency_overrides.pop(get_db)
    try:
        monkeypatch.setattr(connection, "engine", None)
        response = await api_client.get("/api/admin/auth/me")
        assert response.status_code == 401 and response.json()["code"] == 200001
        database = await api_client.get("/api/store")
        assert database.status_code == 503 and database.json()["code"] == 900001
        ready = await api_client.get("/ready")
        assert ready.status_code == 503 and set(ready.json()) == {"detail"}
    finally:
        app.dependency_overrides[get_db] = override


# 验证手工凭据校验与框架的密码长度限制使用同一码，同时不回显口令。
@pytest.mark.parametrize("path,payload", [
    ("/api/admin/users", {"username": "isolated_new", "password": "short"}),
    ("/api/admin/auth/change-password", {"old_password": TEST_PASSWORD, "new_password": "x" * 129}),
    ("/api/admin/users/2/reset-password", {"admin_password": TEST_PASSWORD, "temporary_password": "x" * 129}),
])
async def test_password_length_code_consistency(api_client, accounts, path, payload):
    response = await api_client.post(path, json=payload, headers=auth_headers(accounts, "admin"))
    assert response.status_code == 422
    body = response.json()
    codes = {error["code"] for error in body["data"]["errors"]} if body["data"] else {body["code"]}
    assert 200011 in codes
    assert TEST_PASSWORD not in response.text and "x" * 129 not in response.text


# 验证接口查表和实际编号一致，不允许只改代码或只改文档。
def test_documented_codes_match_runtime():
    document = Path(__file__).resolve().parents[3] / "docs/reference/api-contract-v1.md"
    pattern = r'^\| <a id="err-([1-9][0-9]{5})"></a> `\1`'
    numbers = re.findall(pattern, document.read_text(encoding="utf-8"), re.MULTILINE)
    assert len(numbers) == len(ERROR_DEFINITIONS)
    assert {int(number) for number in numbers} == {int(code) for code in ERROR_DEFINITIONS}

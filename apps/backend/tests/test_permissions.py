"""后台权限测试：使用真实测试JWT和隔离数据库，验证角色、授权与停用即时生效。"""

from contextlib import aclosing

from httpx import ASGITransport, AsyncClient
import pytest

from config import app_config
from db.connection import get_db
from main import app
from models.user import User
from security import create_access_token, hash_password, verify_password


pytestmark = pytest.mark.anyio
# 仅用于隔离回归的虚构凭据，不创建真实账号，不作为初始化默认密码。
TEST_PASSWORD = "Only used by isolated permission tests!"
TEST_HASH = hash_password(TEST_PASSWORD)
STORE = {"name": "权限测试门店", "open_time": "07:30", "close_time": "21:30"}
SERVICE = {
    "name": "肩背舒缓", "business_type": "wellness", "category_id": 1, "price_cent": 9900,
    "duration_minutes": 45, "published": True,
}
CREATE_USER = {"username": "new_operator", "password": TEST_PASSWORD, "role": "operator"}


# 创建三种虚构角色：用于权限回归，全部数据仅写入当前隔离测试事务。
@pytest.fixture
async def accounts(api_client, monkeypatch, service_categories):
    monkeypatch.setattr(app_config, "JWT_SECRET_KEY", "isolated-permission-test-key-" * 3)
    users = {}
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        for role in ("admin", "operator", "customer"):
            user = User(username=f"test_{role}", password_hash=TEST_HASH, role=role, is_active=True)
            db.add(user)
            users[role] = user
        await db.commit()
        for user in users.values():
            await db.refresh(user)
    return users


# 生成指定角色的测试凭证：供接口回归使用真实JWT依赖，不覆盖身份或权限检查。
def auth_headers(accounts, role):
    return {"Authorization": f"Bearer {create_access_token(accounts[role].id)}"}


# 验证现有与新增管理入口：本机请求也必须登录，不能只凭本机地址操作。
@pytest.mark.parametrize("method,path,data", [
    ("GET", "/api/admin/store", None), ("PUT", "/api/admin/store", STORE),
    ("GET", "/api/admin/services", None), ("POST", "/api/admin/services", SERVICE),
    ("GET", "/api/admin/services/1", None), ("PUT", "/api/admin/services/1", SERVICE),
    ("GET", "/api/admin/users", None),
    ("POST", "/api/admin/users", CREATE_USER),
    ("PUT", "/api/admin/users/2/access", {"role": "operator", "is_active": True}),
])
async def test_all_admin_routes_require_token(api_client, method, path, data):
    response = await api_client.request(method, path, json=data)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


# 验证角色分工：管理员可修改门店，运营只可读取门店，普通用户不能进入后台。
@pytest.mark.parametrize("role,read_status,write_status", [
    ("admin", 200, 200), ("operator", 200, 403), ("customer", 403, 403),
])
async def test_store_permissions(api_client, accounts, role, read_status, write_status):
    assert (await api_client.put("/api/admin/store", json=STORE, headers=auth_headers(accounts, "admin"))).status_code == 200
    headers = auth_headers(accounts, role)
    assert (await api_client.get("/api/admin/store", headers=headers)).status_code == read_status
    changed = {**STORE, "name": "尝试修改门店"}
    assert (await api_client.put("/api/admin/store", json=changed, headers=headers)).status_code == write_status
    expected = changed["name"] if role == "admin" else STORE["name"]
    assert (await api_client.get("/api/store")).json()["data"]["name"] == expected


# 验证项目维护闭环：管理员与运营都能创建、编辑和下架，普通用户始终被拒绝。
@pytest.mark.parametrize("role,allowed", [("admin", True), ("operator", True), ("customer", False)])
async def test_service_permissions(api_client, accounts, role, allowed):
    headers = auth_headers(accounts, role)
    response = await api_client.post("/api/admin/services", json=SERVICE, headers=headers)
    assert response.status_code == (201 if allowed else 403)
    service_id = response.json()["data"]["id"] if allowed else 1
    assert (await api_client.get("/api/admin/services", headers=headers)).status_code == (200 if allowed else 403)
    assert (await api_client.get(f"/api/admin/services/{service_id}", headers=headers)).status_code == (200 if allowed else 403)
    response = await api_client.put(
        f"/api/admin/services/{service_id}", json={**SERVICE, "published": False}, headers=headers,
    )
    assert response.status_code == (200 if allowed else 403)
    assert (await api_client.get("/api/services")).json()["data"]["items"] == []


# 验证账号管理隔离：运营和普通用户既不能查看账号列表，也不能给自己或别人提权。
@pytest.mark.parametrize("role,status", [("admin", 200), ("operator", 403), ("customer", 403)])
async def test_only_admin_can_list_and_manage_accounts(api_client, accounts, role, status):
    headers = auth_headers(accounts, role)
    response = await api_client.get("/api/admin/users", headers=headers)
    assert response.status_code == status
    if status == 200:
        assert len(response.json()["data"]["items"]) == 3
        assert all(set(user) == {
            "id", "username", "role", "is_active", "must_change_password", "display_name",
            "has_wechat_identity", "booking_phone_masked",
        } for user in response.json()["data"]["items"])
        assert "password_hash" not in response.text and TEST_HASH not in response.text
    target = accounts["customer"]
    response = await api_client.put(
        f"/api/admin/users/{target.id}/access", headers=headers,
        json={"role": "operator", "is_active": True},
    )
    assert response.status_code == status
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        user = await (await anext(sessions)).get(User, target.id)
        assert user.role == ("operator" if status == 200 else "customer")
        assert user.password_hash == TEST_HASH


# 验证权限更新即时生效：撤权或停用后，旧JWT的下一次管理请求必须被拒绝。
@pytest.mark.parametrize("data,status", [
    ({"role": "customer", "is_active": True}, 401),
    ({"role": "operator", "is_active": False}, 401),
])
async def test_access_changes_apply_to_existing_token(api_client, accounts, data, status):
    admin_headers = auth_headers(accounts, "admin")
    operator_headers = auth_headers(accounts, "operator")
    assert (await api_client.get("/api/admin/services", headers=operator_headers)).status_code == 200
    path = f"/api/admin/users/{accounts['operator'].id}/access"
    response = await api_client.put(path, json=data, headers=admin_headers)
    assert response.status_code == 200
    assert response.json()["data"]["role"] == data["role"] and response.json()["data"]["is_active"] == data["is_active"]
    assert (await api_client.get("/api/admin/services", headers=operator_headers)).status_code == status
    assert (await api_client.get("/api/admin/auth/me", headers=operator_headers)).status_code == status
    login = await api_client.post("/api/admin/auth/login", data={"username": "test_operator", "password": TEST_PASSWORD})
    assert login.status_code == 403
    # 第3.3版本变更后，恢复权限不再复活旧JWT，需要重新登录。
    assert (await api_client.put(path, json={"role": "operator", "is_active": True}, headers=admin_headers)).status_code == 200
    assert (await api_client.get("/api/admin/services", headers=operator_headers)).status_code == 401
    login = await api_client.post("/api/admin/auth/login", data={"username": "test_operator", "password": TEST_PASSWORD})
    assert login.status_code == 200
    fresh_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert (await api_client.get("/api/admin/services", headers=fresh_headers)).status_code == 200


# 验证管理员检查也读取当前角色：数据库降为运营后，旧JWT不能保留管理员权限。
async def test_admin_check_does_not_keep_old_role(api_client, accounts):
    headers = auth_headers(accounts, "admin")
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        user = await db.get(User, accounts["admin"].id)
        user.role = "operator"
        await db.commit()
    assert (await api_client.get("/api/admin/services", headers=headers)).status_code == 200
    assert (await api_client.get("/api/admin/users", headers=headers)).status_code == 403
    assert (await api_client.put("/api/admin/store", json=STORE, headers=headers)).status_code == 403


# 验证管理员保护：即使管理员主键不是1，也不能通过账号接口撤权或停用。
async def test_admin_accounts_cannot_be_changed(api_client, accounts):
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        another = User(username="another_admin", password_hash=TEST_HASH, role="admin", is_active=True)
        db.add(another)
        await db.commit()
        await db.refresh(another)
    for user_id in (accounts["admin"].id, another.id):
        response = await api_client.put(
            f"/api/admin/users/{user_id}/access", json={"role": "customer", "is_active": False},
            headers=auth_headers(accounts, "admin"),
        )
        assert response.status_code == 409
    assert (await api_client.get("/api/admin/auth/me", headers=auth_headers(accounts, "admin"))).status_code == 200


# 验证账号更新白名单：禁止管理员提权值、多传凭据、空值和非布尔值，失败不写入。
@pytest.mark.parametrize("data", [
    {"role": "admin", "is_active": True}, {"role": "other", "is_active": True},
    {"role": None, "is_active": True}, {"role": "operator", "is_active": None},
    {"role": "operator", "is_active": "false"}, {"role": "operator", "is_active": 1},
    {"role": None}, {"is_active": None},
    {"role": "operator", "is_active": True, "username": "renamed_user"},
    {"role": "operator", "is_active": True, "password_hash": "not-allowed"},
])
async def test_invalid_access_updates_are_not_saved(api_client, accounts, data):
    target = accounts["customer"]
    response = await api_client.put(
        f"/api/admin/users/{target.id}/access", json=data, headers=auth_headers(accounts, "admin"),
    )
    assert response.status_code == 422
    users = (await api_client.get("/api/admin/users", headers=auth_headers(accounts, "admin"))).json()["data"]["items"]
    current = next(user for user in users if user["id"] == target.id)
    assert current["role"] == "customer" and current["is_active"] is True


# 单字段权限修改读取锁内最新值，相同值与空表单不重复作废旧令牌。
async def test_partial_access_preserves_other_field_and_token_version(api_client, accounts):
    headers = auth_headers(accounts, "admin")
    old_token = auth_headers(accounts, "operator")
    target = accounts["operator"]
    path = f"/api/admin/users/{target.id}/access"
    for changes, role, active, version in (
        ({}, "operator", True, 0),
        ({"role": "operator"}, "operator", True, 0),
        ({"is_active": False}, "operator", False, 1),
        ({"is_active": False}, "operator", False, 1),
        ({"role": "customer"}, "customer", False, 2),
        ({"is_active": True}, "customer", True, 3),
    ):
        response = await api_client.put(path, headers=headers, json=changes)
        assert response.status_code == 200, response.text
        assert response.json()["data"]["role"] == role
        assert response.json()["data"]["is_active"] is active
        async with aclosing(app.dependency_overrides[get_db]()) as sessions:
            current = await (await anext(sessions)).get(User, target.id)
            assert current.token_version == version
        if version == 0:
            assert (await api_client.get("/api/admin/auth/me", headers=old_token)).status_code == 200
    assert (await api_client.get("/api/admin/auth/me", headers=old_token)).status_code == 401


# 验证账号查询和路径参数：分页稳定、数量有上限，不存在的目标明确返回404。
async def test_user_pagination_and_missing_target(api_client, accounts):
    headers = auth_headers(accounts, "admin")
    users = (await api_client.get("/api/admin/users?offset=1&limit=1", headers=headers)).json()["data"]["items"]
    assert [user["id"] for user in users] == [accounts["operator"].id]
    for query in ("offset=-1", "limit=0", "limit=101"):
        assert (await api_client.get(f"/api/admin/users?{query}", headers=headers)).status_code == 422
    for user_id, status in ((0, 422), (2147483648, 422), (999999, 404)):
        response = await api_client.put(
            f"/api/admin/users/{user_id}/access", json={"role": "operator", "is_active": True}, headers=headers,
        )
        assert response.status_code == status


# 验证公开读取未受影响：不登录或携带损坏令牌，仍可读取原公开门店和项目接口。
async def test_public_routes_do_not_require_authentication(api_client, accounts):
    headers = auth_headers(accounts, "admin")
    await api_client.put("/api/admin/store", json=STORE, headers=headers)
    response = await api_client.post("/api/admin/services", json=SERVICE, headers=headers)
    service_id = response.json()["data"]["id"]
    for path in ("/health", "/ready", "/api/store", "/api/services", f"/api/services/{service_id}"):
        assert (await api_client.get(path)).status_code == 200
        assert (await api_client.get(path, headers={"Authorization": "Bearer broken"})).status_code == 200


# 模拟带代理头的请求：账号管理由后台角色授权，伪造代理来源也不能代替令牌。
@pytest.mark.parametrize("role,status", [(None, 401), ("operator", 403), ("admin", 200)])
async def test_user_management_through_proxy(accounts, role, status):
    proxy_headers = {"X-Forwarded-For": "192.0.2.1", "X-Forwarded-Host": "api.example.com"}
    if role:
        proxy_headers.update(auth_headers(accounts, role))
    transport = ASGITransport(app=app, client=("127.0.0.1", 50000))
    async with AsyncClient(transport=transport, base_url="https://api.example.com", headers=proxy_headers) as client:
        assert (await client.get("/api/admin/users")).status_code == status


# 验证接口文档标记：后台入口显示OAuth2授权，公开接口不错误要求JWT。
async def test_openapi_security_matches_route_boundaries(api_client):
    paths = (await api_client.get("/openapi.json")).json()["paths"]
    for path in ("/api/admin/store", "/api/admin/services", "/api/admin/services/{service_id}", "/api/admin/users", "/api/admin/users/{user_id}/access"):
        for operation in paths[path].values():
            assert operation["security"] == [{"OAuth2PasswordBearer": []}]
    for path in ("/api/store", "/api/services", "/api/services/{service_id}"):
        assert "security" not in paths[path]["get"]


# 验证管理员创建账号：凭据规范与登录一致，只存哈希，默认普通账号不能登录后台。
@pytest.mark.parametrize("role", ["customer", "operator", None])
async def test_admin_creates_account_with_hashed_password(api_client, accounts, role):
    data = {"username": "New_Operator", "password": TEST_PASSWORD}
    if role is not None:
        data["role"] = role
    response = await api_client.post("/api/admin/users", json=data, headers=auth_headers(accounts, "admin"))
    assert response.status_code == 201
    user = response.json()["data"]
    expected_role = role or "customer"
    assert user == {"id": user["id"], "username": "new_operator", "role": expected_role, "is_active": True, "must_change_password": True}
    assert user["id"] not in {account.id for account in accounts.values()}
    assert TEST_PASSWORD not in response.text and "password_hash" not in response.text
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        stored = await (await anext(sessions)).get(User, user["id"])
        assert stored.password_hash != TEST_PASSWORD and verify_password(TEST_PASSWORD, stored.password_hash)
    login = await api_client.post("/api/admin/auth/login", data={"username": "NEW_OPERATOR", "password": TEST_PASSWORD})
    assert login.status_code == (200 if expected_role == "operator" else 403)
    if expected_role == "operator":
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        assert (await api_client.get("/api/admin/auth/me", headers=headers)).json()["data"] == {**user, "display_name": None, "avatar": None}


# 验证创建入口不开放给其他角色：运营和普通用户不能给自己或别人新增账号。
@pytest.mark.parametrize("role", ["operator", "customer"])
async def test_non_admin_cannot_create_account(api_client, accounts, role):
    response = await api_client.post("/api/admin/users", json=CREATE_USER, headers=auth_headers(accounts, role))
    assert response.status_code == 403
    users = (await api_client.get("/api/admin/users", headers=auth_headers(accounts, "admin"))).json()["data"]["items"]
    assert len(users) == 3


# 验证重名冲突与回滚：用户名大小写统一后仍受唯一约束保护，不覆盖旧密码或角色。
@pytest.mark.parametrize("username", ["test_operator", "TEST_OPERATOR"])
async def test_duplicate_username_does_not_overwrite_account(api_client, accounts, username):
    headers = auth_headers(accounts, "admin")
    response = await api_client.post(
        "/api/admin/users", headers=headers,
        json={"username": username, "password": "Different isolated test password!", "role": "customer"},
    )
    assert response.status_code == 409
    assert "password_hash" not in response.text and "Different isolated test password!" not in response.text
    users = (await api_client.get("/api/admin/users", headers=headers)).json()["data"]["items"]
    assert len(users) == 3
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        stored = await (await anext(sessions)).get(User, accounts["operator"].id)
        assert stored.password_hash == TEST_HASH and stored.role == "operator" and stored.is_active


# 验证创建输入白名单和密码保护：非法凭据、额外字段或管理员角色都不落库、不回显密码。
@pytest.mark.parametrize("changes,missing", [
    ({"username": "ab"}, None), ({"username": "bad username"}, None),
    ({"username": "a" * 33}, None), ({"username": None}, None),
    ({"password": "too-short-only"}, None), ({"password": "x" * 129}, None),
    ({"password": None}, None), ({"password": 123456}, None),
    ({"role": "admin"}, None), ({"role": "other"}, None),
    ({"id": 1}, None), ({"is_active": False}, None), ({"password_hash": "not-allowed"}, None),
    ({}, "username"), ({}, "password"),
])
async def test_invalid_create_does_not_echo_password_or_write(api_client, accounts, changes, missing):
    data = {**CREATE_USER, **changes}
    if missing is not None:
        data.pop(missing)
    headers = auth_headers(accounts, "admin")
    response = await api_client.post("/api/admin/users", json=data, headers=headers)
    assert response.status_code == 422
    assert TEST_PASSWORD not in response.text
    if isinstance(data.get("password"), str):
        assert data["password"] not in response.text
    assert set(response.json()) == {"code", "message", "data"}
    if response.json()["data"] is not None:
        assert all("input" not in error and "ctx" not in error for error in response.json()["data"]["errors"])
    assert len((await api_client.get("/api/admin/users", headers=headers)).json()["data"]["items"]) == 3


# 验证整个JSON无效时仍保护密码：解析失败或顶层类型错误，不返回请求体内容。
@pytest.mark.parametrize("mode", ["broken_json", "list_body"])
async def test_invalid_create_body_does_not_leak_password(api_client, accounts, mode):
    headers = auth_headers(accounts, "admin")
    if mode == "broken_json":
        response = await api_client.post(
            "/api/admin/users", headers={**headers, "Content-Type": "application/json"},
            content='{"username":"new_operator","password":"' + TEST_PASSWORD + '"',
        )
    else:
        response = await api_client.post("/api/admin/users", json=[CREATE_USER], headers=headers)
    assert response.status_code == 422
    assert TEST_PASSWORD not in response.text
    assert all("input" not in error for error in response.json()["data"]["errors"])


# 验证普通接口同样使用安全字段错误：门店参数错误也不回显原输入。
async def test_other_validation_responses_keep_original_format(api_client, accounts):
    response = await api_client.put("/api/admin/store", json={}, headers=auth_headers(accounts, "admin"))
    assert response.status_code == 422
    assert response.json()["code"] == 100001
    assert all("input" not in error for error in response.json()["data"]["errors"])


# 验证新账号完整流程：创建、登录、运营维护、撤权和停用均只通过API完成。
async def test_created_operator_access_lifecycle(api_client, accounts):
    admin_headers = auth_headers(accounts, "admin")
    created = await api_client.post("/api/admin/users", json=CREATE_USER, headers=admin_headers)
    assert created.status_code == 201
    user_id = created.json()["data"]["id"]
    login = await api_client.post("/api/admin/auth/login", data={"username": "new_operator", "password": TEST_PASSWORD})
    assert login.status_code == 200
    operator_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    # 新账号先完成首次改密，再测试运营业务权限，不通过直接改数据库绕过规则。
    changed = await api_client.post("/api/admin/auth/change-password", headers=operator_headers, json={
        "old_password": TEST_PASSWORD, "new_password": "New isolated operator password!",
    })
    assert changed.status_code == 200
    login = await api_client.post("/api/admin/auth/login", data={"username": "new_operator", "password": "New isolated operator password!"})
    operator_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    service = await api_client.post("/api/admin/services", json=SERVICE, headers=operator_headers)
    assert service.status_code == 201
    assert (await api_client.put("/api/admin/store", json=STORE, headers=operator_headers)).status_code == 403
    assert (await api_client.post("/api/admin/users", json=CREATE_USER, headers=operator_headers)).status_code == 403
    access_path = f"/api/admin/users/{user_id}/access"
    assert (await api_client.put(access_path, json={"role": "customer", "is_active": True}, headers=admin_headers)).status_code == 200
    assert (await api_client.get("/api/admin/services", headers=operator_headers)).status_code == 401
    # 恢复权限后旧JWT仍然失效；重新登录再测试停用使新JWT失效。
    assert (await api_client.put(access_path, json={"role": "operator", "is_active": True}, headers=admin_headers)).status_code == 200
    assert (await api_client.get("/api/admin/services", headers=operator_headers)).status_code == 401
    login = await api_client.post("/api/admin/auth/login", data={"username": "new_operator", "password": "New isolated operator password!"})
    operator_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert (await api_client.get("/api/admin/services", headers=operator_headers)).status_code == 200
    assert (await api_client.put(access_path, json={"role": "operator", "is_active": False}, headers=admin_headers)).status_code == 200
    assert (await api_client.get("/api/admin/services", headers=operator_headers)).status_code == 401
    login = await api_client.post("/api/admin/auth/login", data={"username": "new_operator", "password": "New isolated operator password!"})
    assert login.status_code == 403

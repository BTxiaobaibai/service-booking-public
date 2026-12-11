"""认证测试：隔离账号数据，验证密码登录、JWT、当前角色和一次性初始化边界。"""

from contextlib import aclosing
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from httpx import ASGITransport, AsyncClient
import jwt
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from config import app_config
from crud import user as user_crud
from db import connection
from db.connection import get_db
import init_admin
import audit
import reset_admin_password as recovery
from main import app
from models.user import User
from security import AUDIENCE, create_access_token, hash_password, normalize_username, verify_password
from services import audit_log as audit_log_service


pytestmark = pytest.mark.anyio
# 仅供临时测试的虚构凭据，不作为初始化默认值或真实环境配置。
TEST_PASSWORD = "Only used by isolated auth tests!"
TEST_HASH = hash_password(TEST_PASSWORD)
TEST_KEY = "not-a-real-key-for-auth-tests-" * 3


# 注入虚构签名密钥：用于每个认证回归用例，避免读取或使用真实密钥。
@pytest.fixture(autouse=True)
def jwt_config(monkeypatch):
    """测试不读取真实密钥；每个用例结束恢复模块配置。"""
    monkeypatch.setattr(app_config, "JWT_SECRET_KEY", TEST_KEY)


# 提供测试会话工厂：用于认证用例直接读写当前隔离事务中的账号。
@pytest.fixture
def user_session(api_client):
    """复用现有隔离连接；显式关闭异步生成器，让临时会话按请求规则清理。"""
    # 每次调用创建可关闭的会话生成器，供账号测试在结束时释放会话。
    return lambda: aclosing(app.dependency_overrides[get_db]())


# 创建虚构账号：供登录和权限回归准备不同角色、状态及密码配置的数据。
async def add_user(user_session, **changes):
    """向当前测试事务写入虚构账号，不提供真实环境的账号管理入口。"""
    user = User(username="test_admin", password_hash=TEST_HASH, role="admin", is_active=True)
    for field, value in changes.items():
        setattr(user, field, value)
    async with user_session() as sessions:
        db = await anext(sessions)
        db.add(user)
        await db.commit()
        await db.refresh(user)
    return user


# 生成Bearer请求头：供认证回归模拟已登录请求，不输出完整JWT。
def bearer(user_id):
    """按同一签发逻辑生成测试请求头；测试日志不输出完整令牌。"""
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


# 回归账号搜索：验证单字段筛选、字面匹配、分页前计数和列表响应白名单。
async def test_admin_user_list_search_and_login_type(api_client, user_session):
    admin = await add_user(user_session)
    pc = await add_user(user_session, username="staff_demo", password_hash=None, display_name="小白预备", role="operator")
    wx = await add_user(
        user_session, username=None, password_hash=None, wechat_openid="unit-test-wx",
        display_name="小白%_", role="customer", is_active=False,
    )
    both = await add_user(
        user_session, username="mixed_demo", wechat_appid="unit-test-app",
        wechat_openid="unit-test-both", display_name="小白门店", role="operator",
    )
    auth = bearer(admin.id)
    path = "/api/admin/users"

    response = await api_client.get(path, headers=auth, params={"keyword": " 小白 ", "limit": 1, "offset": 1})
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    data = response.json()["data"]
    assert data == {
        "total": 3, "offset": 1, "limit": 1,
        "items": [{
            "id": wx.id, "username": None, "role": "customer", "is_active": False,
            "must_change_password": False, "display_name": "小白%_", "has_wechat_identity": True,
            "booking_phone_masked": None,
        }],
    }

    for params, expected in (
        ({"keyword": "%_"}, [wx.id]),
        ({"login_type": "wechat"}, [wx.id, both.id]),
        ({"login_type": "password"}, [admin.id, pc.id, both.id]),
        ({"user_id": both.id, "keyword": "小白", "login_type": "wechat"}, [both.id]),
        ({"user_id": wx.id, "login_type": "password"}, []),
    ):
        result = await api_client.get(path, headers=auth, params=params)
        assert result.status_code == 200
        matches = result.json()["data"]
        assert matches["total"] == len(expected)
        assert [item["id"] for item in matches["items"]] == expected
        assert all(item["has_wechat_identity"] == (item["id"] in {wx.id, both.id}) for item in matches["items"])

    assert (await api_client.get(path, headers=auth, params={"user_id": 0})).status_code == 422
    assert (await api_client.get(path, headers=auth, params={"login_type": "unknown"})).status_code == 422
    assert (await api_client.get(path, headers=bearer(both.id))).status_code == 403


# 回归后台日志查询：北京时间跨日、轮转文件、过滤和分页均只返回白名单摘要。
async def test_audit_log_query_only_exposes_admin_event_summaries(api_client, user_session, security_logs):
    admin = await add_user(user_session)
    operator = await add_user(user_session, username="audit_operator", role="operator")
    today = datetime.now(timezone(timedelta(hours=8))).date()
    yesterday = today - timedelta(days=1)
    older = today - timedelta(days=7)
    (security_logs / f"security.log.{yesterday}").write_text(
        f"{yesterday} 15:59:00,000Z action=login actor_id=None target_id=None result=bad_credentials\n"
        f"{yesterday} 16:01:00,000Z action=login actor_id=None target_id=None result=bad_credentials\n"
        f"{yesterday} 16:02:00,000Z action=login actor_id=1 target_id=1 result=bad_password\n"
        f"{yesterday} 16:03:00,000Z action=login actor_id=1 target_id=1 result=throttled\n"
        f"{yesterday} 16:04:00,000Z action=login actor_id=1 target_id=1 result=success secret=fixture\n"
        f"{older} 04:00:00,000Z action=login actor_id=1 target_id=1 result=success\n",
        encoding="utf-8",
    )
    (security_logs / "unrelated.log").write_text(
        f"{yesterday} 16:05:00,000Z action=login actor_id=1 target_id=1 result=success\n", encoding="utf-8",
    )
    audit.record("booking_violations_reset", admin.id, operator.id, "success")
    path = "/api/admin/audit-logs"
    assert (await api_client.get(path)).status_code == 401
    assert (await api_client.get(path, headers=bearer(operator.id))).status_code == 403
    auth = bearer(admin.id)
    response = await api_client.get(
        path, headers=auth,
        params={"date": str(today), "category": "login", "result": "denied", "limit": 1, "offset": 1},
    )
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json()["data"] == {
        "total": 2, "offset": 1, "limit": 1,
        "items": [{
            "occurred_at": f"{today}T00:01:00+08:00", "category": "login", "action": "login",
            "actor_user_id": None, "target_id": None, "result": "denied",
        }],
    }
    response = await api_client.get(path, headers=auth, params={"category": "booking", "result": "success"})
    assert response.json()["data"]["items"][0]["target_id"] == operator.id
    assert all(row["occurred_at"][:10] != str(older) for row in (await api_client.get(path, headers=auth)).json()["data"]["items"])
    assert (await api_client.get(path, headers=auth, params={"result": "bad_password"})).status_code == 422


# 验证成功会话开关、跨 UTC 日期筛选、分页统计及跳过无关归档。
async def test_audit_log_date_and_session_filters(api_client, user_session, security_logs, monkeypatch):
    admin = await add_user(user_session)
    today = datetime.now(audit_log_service.BEIJING).date()
    yesterday = today - timedelta(days=1)
    earlier = today - timedelta(days=2)
    (security_logs / f"security.log.{yesterday}").write_text(
        f"{yesterday} 15:59:59,000Z action=booking_completed actor_id=1 target_id=1 result=success\n"
        f"{yesterday} 16:00:00,000Z action=wechat_login actor_id=1 target_id=1 result=success\n"
        f"{yesterday} 16:00:00,000Z action=token_check actor_id=None target_id=None result=invalid\n",
        encoding="utf-8",
    )
    (security_logs / f"security.log.{earlier}").write_text(
        f"{earlier} 16:01:00,000Z action=create_user actor_id=1 target_id=1 result=success\n",
        encoding="utf-8",
    )
    for action in ("login", "logout", "wechat_logout", "update_access"):
        audit.record(action, admin.id, admin.id, "success")
    audit.record("login", admin.id, admin.id, "throttled")

    parsed_lines = []
    parse_log_line = audit_log_service.parse_log_line

    # 追踪读到的行，确认选日期后没有解析无关归档。
    def track_line(line):
        parsed_lines.append(line)
        return parse_log_line(line)

    monkeypatch.setattr(audit_log_service, "parse_log_line", track_line)
    path = "/api/admin/audit-logs"
    headers = bearer(admin.id)
    filters = {"date": str(today), "include_session_successes": "false", "limit": 2}
    first = (await api_client.get(path, headers=headers, params=filters)).json()["data"]
    second = (await api_client.get(path, headers=headers, params={**filters, "offset": 2})).json()["data"]
    assert first["total"] == second["total"] == 3
    assert len(first["items"]) == 2 and len(second["items"]) == 1
    assert {(row["action"], row["result"]) for row in first["items"] + second["items"]} == {
        ("token_check", "denied"), ("update_access", "success"), ("login", "throttled"),
    }
    assert second["items"][0]["occurred_at"] == f"{today}T00:00:00+08:00"
    assert all(not line.startswith(str(earlier)) for line in parsed_lines)

    explicit = await api_client.get(path, headers=headers, params={"date": str(today), "include_session_successes": "true"})
    default = await api_client.get(path, headers=headers, params={"date": str(today)})
    assert explicit.json() == default.json()
    assert default.json()["data"]["total"] == 7
    all_days = await api_client.get(path, headers=headers, params={"include_session_successes": "false"})
    assert all_days.json()["data"]["total"] == 5
    assert (await api_client.get(path, headers=headers, params={"include_session_successes": "invalid"})).status_code == 422


# 回归登录与本人查询：验证后台角色可以登录，且响应不泄漏密码或哈希。
@pytest.mark.parametrize("role", ["admin", "operator"])
async def test_login_and_me_only_return_public_account_fields(api_client, user_session, role):
    """管理员和运营可登录；用户名忽略大小写；响应没有密码或密码哈希。"""
    user = await add_user(user_session, role=role)
    response = await api_client.post("/api/admin/auth/login", data={"username": "TEST_ADMIN", "password": TEST_PASSWORD})
    assert response.status_code == 200
    result = response.json()
    assert result["token_type"] == "bearer" and result["expires_in"] == 1800
    claims = jwt.decode(result["access_token"], TEST_KEY, algorithms=["HS256"], audience=AUDIENCE)
    assert claims["sub"] == str(user.id)
    assert set(claims) == {"sub", "ver", "aud", "iat", "exp"}
    assert claims["ver"] == 0 and result["must_change_password"] is False
    me = await api_client.get("/api/admin/auth/me", headers={"Authorization": f"Bearer {result['access_token']}"})
    assert me.json()["data"] == {"id": user.id, "username": "test_admin", "role": role, "is_active": True, "must_change_password": False, "display_name": None, "avatar": None}
    assert TEST_PASSWORD not in response.text + me.text
    assert "password_hash" not in response.text + me.text


# 回归错误凭据：验证未知账号和错误密码得到相同的拒绝响应。
@pytest.mark.parametrize("username,password", [
    ("unknown_user", TEST_PASSWORD), ("test_admin", "Wrong password for auth test!"),
])
async def test_bad_credentials_have_same_generic_response(api_client, user_session, username, password):
    """首次错密与未知账号保持相同401；多次后的响应差异作为已知待优化项。"""
    await add_user(user_session)
    response = await api_client.post("/api/admin/auth/login", data={"username": username, "password": password})
    assert response.status_code == 401
    assert response.json() == {"code": 200005, "message": "账号或密码不正确，请重新输入。", "data": None}
    assert response.headers["www-authenticate"] == "Bearer"


# 回归后台登录资格：验证普通角色、停用账号及缺少有效密码的账号不能登录。
@pytest.mark.parametrize("changes,status", [
    ({"role": "customer"}, 403), ({"is_active": False}, 403),
    ({"password_hash": None}, 401), ({"password_hash": "not-a-password-hash"}, 401),
])
async def test_account_must_have_credentials_and_backend_access(api_client, user_session, changes, status):
    """普通用户、停用或未开通密码登录的账号不能取得后台令牌。"""
    await add_user(user_session, **changes)
    response = await api_client.post(
        "/api/admin/auth/login", data={"username": "test_admin", "password": TEST_PASSWORD, "role": "admin"},
    )
    assert response.status_code == status
    assert "access_token" not in response.json()


# 回归登录格式校验：验证非法用户名和密码长度被拒绝，且错误响应不回显密码。
@pytest.mark.parametrize("username,password", [
    ("bad username", TEST_PASSWORD), ("ab", TEST_PASSWORD),
    ("test_admin", "short-password"), ("test_admin", "x" * 129),
])
async def test_invalid_form_does_not_echo_password(api_client, username, password):
    """格式校验报错不把原始密码附在响应中。"""
    response = await api_client.post("/api/admin/auth/login", data={"username": username, "password": password})
    assert response.status_code == 422
    assert password not in response.text


# 回归旧JWT下的账号变化：撤销后台角色或停用后，下一次本人查询必须被拒绝。
@pytest.mark.parametrize("changes,status", [({"role": "customer"}, 403), ({"is_active": False}, 401)])
async def test_old_token_cannot_ignore_current_account_state(api_client, user_session, changes, status):
    """签发后修改临时库状态，旧令牌的下一次请求必须按最新状态处理。"""
    user = await add_user(user_session)
    headers = bearer(user.id)
    async with user_session() as sessions:
        db = await anext(sessions)
        current = await db.get(User, user.id)
        for field, value in changes.items():
            setattr(current, field, value)
        await db.commit()
    assert (await api_client.get("/api/admin/auth/me", headers=headers)).status_code == status


# 回归账号删除后的认证：验证残留JWT无法继续读取已删除账号的资料。
async def test_deleted_account_invalidates_identity(api_client, user_session):
    """账号删除或清理后，JWT不能继续读取残留身份；不新增删除账号的业务接口。"""
    user = await add_user(user_session)
    headers = bearer(user.id)
    async with user_session() as sessions:
        db = await anext(sessions)
        await db.delete(await db.get(User, user.id))
        await db.commit()
    assert (await api_client.get("/api/admin/auth/me", headers=headers)).status_code == 401


# 回归JWT完整校验：验证过期、错误签名或用途、缺失字段和非法用户ID均被拒绝。
@pytest.mark.parametrize("change", ["expired", "wrong_audience", "wrong_key", "wrong_algorithm", "no_exp", "bad_id", "numeric_id"])
async def test_invalid_jwt_is_rejected(api_client, user_session, change):
    """验签、有效期、后台用途和ID格式都必须有效，不能只解码JSON后信任内容。"""
    user = await add_user(user_session)
    now = datetime.now(timezone.utc)
    claims = {"sub": str(user.id), "ver": 0, "aud": AUDIENCE, "iat": now, "exp": now + timedelta(minutes=30)}
    key, algorithm = TEST_KEY, "HS256"
    if change == "expired":
        claims["exp"] = now - timedelta(seconds=1)
    elif change == "wrong_audience":
        claims["aud"] = "another-application"
    elif change == "wrong_key":
        key = "another-fake-test-key-" * 4
    elif change == "wrong_algorithm":
        algorithm = "HS512"
    elif change == "no_exp":
        claims.pop("exp")
    elif change == "bad_id":
        claims["sub"] = "-1"
    elif change == "numeric_id":
        claims["sub"] = user.id
    token = jwt.encode(claims, key, algorithm=algorithm)
    response = await api_client.get("/api/admin/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert token not in response.text


# 回归本人查询入口：验证缺少凭证、损坏凭证和不存在的账号都无法访问。
async def test_no_header_and_unknown_identity_are_unauthorized(api_client):
    """缺令牌、格式损坏或账号已不存在，都不能读取本人资料。"""
    assert (await api_client.get("/api/admin/auth/me")).status_code == 401
    assert (await api_client.get("/api/admin/auth/me", headers={"Authorization": "Bearer broken"})).status_code == 401
    assert (await api_client.get("/api/admin/auth/me", headers=bearer(12345))).status_code == 401


# 回归角色来源：验证JWT中额外携带的admin字段不能覆盖数据库中的普通角色。
async def test_token_role_is_not_used_as_authority(api_client, user_session):
    """即使令牌携带admin字样，数据库中的普通角色仍然不能进入后台。"""
    user = await add_user(user_session, role="customer")
    now = datetime.now(timezone.utc)
    token = jwt.encode({
        "sub": str(user.id), "ver": 0, "role": "admin", "aud": AUDIENCE,
        "iat": now, "exp": now + timedelta(minutes=30),
    }, TEST_KEY, algorithm="HS256")
    response = await api_client.get("/api/admin/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403


# 回归账号创建边界：确认没有公开注册入口，客户端不能自行注册管理员。
async def test_registration_is_not_exposed(api_client):
    """不提供公开注册入口，不能通过额外提交role字段自行创建管理员。"""
    response = await api_client.post("/api/auth/register", json={"username": "new_admin", "role": "admin"})
    assert response.status_code == 404


# 回归缺失JWT配置：验证登录和凭证校验关闭，但非认证健康接口仍然可用。
@pytest.mark.parametrize("key", ["", "too-short"])
async def test_missing_or_short_key_keeps_auth_closed(api_client, monkeypatch, key):
    """没有密钥时不签发，也不接受旧令牌；已有非认证健康接口仍可用。"""
    headers = bearer(1)
    monkeypatch.setattr(app_config, "JWT_SECRET_KEY", key)
    login = await api_client.post("/api/admin/auth/login", data={"username": "test_admin", "password": TEST_PASSWORD})
    assert login.status_code == 503
    assert (await api_client.get("/api/admin/auth/me", headers=headers)).status_code == 503
    assert (await api_client.get("/health")).status_code == 200


# 模拟Nginx转发：后台登录仍验证密码，后续本人查询仍要求有效JWT。
async def test_backend_auth_through_proxy(user_session):
    user = await add_user(user_session)
    proxy_headers = {"X-Forwarded-For": "192.0.2.1", "X-Forwarded-Host": "api.example.com"}
    transport = ASGITransport(app=app, client=("127.0.0.1", 50000))
    async with AsyncClient(transport=transport, base_url="https://api.example.com", headers=proxy_headers) as client:
        missing = await client.get("/api/admin/auth/me")
        assert (missing.status_code, missing.json()["code"]) == (401, 200001)
        login = await client.post("/api/admin/auth/login", data={"username": user.username, "password": TEST_PASSWORD})
        assert login.status_code == 200
        me = await client.get("/api/admin/auth/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
        assert me.status_code == 200 and me.json()["data"]["id"] == user.id


# 回归浏览器认证请求：验证合法前端来源的预检允许携带Authorization请求头。
async def test_authorization_header_is_allowed_by_cors(api_client):
    """浏览器前端携带Authorization时，预检须允许该请求头；CORS不代替鉴权。"""
    response = await api_client.options("/api/admin/auth/me", headers={
        "Origin": "http://127.0.0.1:5174", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization",
    })
    assert response.status_code == 200
    assert "authorization" in response.headers["access-control-allow-headers"].lower()


# 回归首次管理员写入：确认只保存哈希，重复初始化不会新增或覆盖账号。
async def test_first_admin_is_created_once_without_plaintext(user_session):
    """重复初始化不覆盖账号或密码，写入的是哈希；测试仅使用临时库。"""
    async with user_session() as sessions:
        db = await anext(sessions)
        user = await user_crud.create_initial_admin(db, "first_admin", TEST_HASH)
        assert user.id == 1 and user.role == "admin" and user.is_active
        assert user.password_hash != TEST_PASSWORD and verify_password(TEST_PASSWORD, user.password_hash)
        with pytest.raises(ValueError, match="不为空"):
            await user_crud.create_initial_admin(db, "another_admin", TEST_HASH)
        assert len(list(await db.scalars(select(User)))) == 1


# 回归初始化持久化：用临时SQLite验证保存后的密码哈希可读且不能再次初始化。
async def test_initializer_persists_hash_and_rejects_second_run(tmp_path, monkeypatch):
    """执行真正的初始化函数，仅用临时SQLite；新会话仍能读取哈希，不连用户MySQL。"""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'bootstrap.db'}")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as db_connection:
        await db_connection.run_sync(User.__table__.create)
    monkeypatch.setattr(connection, "engine", engine)
    monkeypatch.setattr(connection, "SessionLocal", sessions)
    try:
        await init_admin.initialize_admin("first_admin", TEST_PASSWORD)
        async with sessions() as db:
            user = await db.get(User, 1)
            assert user.username == "first_admin" and user.role == "admin"
            assert user.password_hash != TEST_PASSWORD
            assert verify_password(TEST_PASSWORD, user.password_hash)
        with pytest.raises(ValueError, match="不为空"):
            await init_admin.initialize_admin("another_admin", "A different long test password!")
    finally:
        await engine.dispose()


# 回归非空账号表保护：即使只有普通账号，也不能通过初始化脚本追加管理员。
async def test_nonempty_table_cannot_be_bootstrapped(user_session):
    """即使表中只有普通用户，也不允许初始化入口越过账号管理流程新增管理员。"""
    await add_user(user_session, username=None, password_hash=None, role="customer")
    async with user_session() as sessions:
        db = await anext(sessions)
        with pytest.raises(ValueError, match="不为空"):
            await user_crud.create_initial_admin(db, "new_admin", TEST_HASH)


# 回归初始化冲突：模拟并发写入失败，确认事务回滚且错误不泄漏数据库细节。
async def test_bootstrap_conflict_rolls_back_without_sql_details(user_session, monkeypatch):
    """模拟并发主键冲突：回滚并给出通用错误，不暴露SQL或密码哈希。"""
    async with user_session() as sessions:
        db = await anext(sessions)
        commit = AsyncMock(side_effect=IntegrityError("hidden SQL", {}, Exception("hidden data")))
        monkeypatch.setattr(db, "commit", commit)
        with pytest.raises(ValueError, match="冲突") as exc:
            await user_crud.create_initial_admin(db, "first_admin", TEST_HASH)
        assert "hidden" not in str(exc.value)
        assert await db.scalar(select(User.id).limit(1)) is None


# 回归账号表约束：确认直接写库也不能重复用户名或使用未定义角色。
async def test_username_uniqueness_and_role_are_database_constraints(user_session):
    """绕过接口直接写临时库，也不能重复用户名或插入未定义角色。"""
    async with user_session() as sessions:
        db = await anext(sessions)
        db.add(User(username="one_admin", password_hash=TEST_HASH, role="admin"))
        await db.commit()
        with pytest.raises(IntegrityError):
            db.add(User(username="one_admin", password_hash=TEST_HASH))
            await db.commit()
        await db.rollback()
    async with user_session() as sessions:
        db = await anext(sessions)
        with pytest.raises(IntegrityError):
            db.add(User(username="unknown_role", role="superuser"))
            await db.commit()
        await db.rollback()


# 回归初始化交互成功路径：验证用户名规范化、密码确认及输出不泄漏密码。
def test_cli_confirms_password_without_exposing_it(monkeypatch, capsys):
    """用假初始化函数验证交互流程，不读取真实数据库或创建真实管理员。"""
    called = []
    monkeypatch.setattr(init_admin, "DB_NAME", "test_service_booking")

    # 替代真实初始化写入：供交互回归记录传参，不执行数据库操作。
    async def fake_initialize(username, password):
        """仅记录本测试参数，不执行SQL。"""
        called.append((username, password))

    monkeypatch.setattr(init_admin.connection, "engine", SimpleNamespace())
    # 模拟用户名输入：用于验证初始化入口会将账号统一为小写。
    monkeypatch.setattr("builtins.input", lambda prompt: "FIRST_ADMIN")
    # 模拟两次一致的密码输入：用于交互成功路径，不请求人工输入。
    monkeypatch.setattr(init_admin, "getpass", lambda prompt: TEST_PASSWORD)
    monkeypatch.setattr(init_admin, "initialize_admin", fake_initialize)
    assert init_admin.main() == 0
    assert called == [("first_admin", TEST_PASSWORD)]
    output = capsys.readouterr().out
    assert "成功创建 1 个初始管理员" in output and "下一步" in output
    assert "目标数据库：test_service_booking" in output
    assert str(init_admin.audit.LOG_DIRECTORY / "security.log") in output
    assert TEST_PASSWORD not in output


# 密码确认失败：验证服务器初始化仍会在两次密码不一致时停止。
def test_cli_refuses_mismatched_password(monkeypatch, capsys):
    monkeypatch.setattr(init_admin.connection, "engine", SimpleNamespace())
    # 模拟用户名输入：用于初始化失败路径，避免测试等待终端交互。
    monkeypatch.setattr("builtins.input", lambda prompt: "first_admin")
    values = iter([TEST_PASSWORD, "Different test password!"])
    # 依次返回两次不同密码：用于验证二次确认失败时停止写入。
    monkeypatch.setattr(init_admin, "getpass", lambda prompt: next(values))
    initializer = AsyncMock()
    monkeypatch.setattr(init_admin, "initialize_admin", initializer)
    assert init_admin.main() == 1
    initializer.assert_not_called()
    output = capsys.readouterr().out
    assert "两次密码不一致" in output
    assert TEST_PASSWORD not in output


# 模拟非空账号表：脚本保留拒绝状态和已有账号，提示正确的维护入口。
def test_cli_nonempty_table_is_refused(monkeypatch, capsys):
    monkeypatch.setattr(init_admin.connection, "engine", SimpleNamespace())
    monkeypatch.setattr("builtins.input", lambda prompt: "first_admin")
    monkeypatch.setattr(init_admin, "getpass", lambda prompt: TEST_PASSWORD)
    operation = AsyncMock(side_effect=user_crud.InitialAdminRejected("账号表不为空。"))
    monkeypatch.setattr(init_admin, "initialize_admin", operation)
    assert init_admin.main() == 1
    output = capsys.readouterr().out
    assert "结果：拒绝初始化。账号表不为空。" in output
    assert "python reset_admin_password.py" in output
    assert TEST_PASSWORD not in output


# 用临时文件占用日志目录：两项账号命令都必须在询问密码及调用写入前停止。
@pytest.mark.parametrize("entry,operation_name", [
    (init_admin, "initialize_admin"), (recovery, "reset_admin"),
])
def test_admin_cli_stops_when_security_log_cannot_open(entry, operation_name, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(entry.connection, "engine", SimpleNamespace())
    log_directory = tmp_path / "blocked_log_directory"
    log_directory.touch()
    monkeypatch.setattr(entry.audit, "LOG_DIRECTORY", log_directory)
    # 进入用户名或密码输入阶段即为错误，不能执行真实初始化或恢复。
    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail("日志不可写时不应收集用户名"))
    monkeypatch.setattr(entry, "getpass", lambda prompt: pytest.fail("日志不可写时不应收集密码"))
    operation = AsyncMock()
    monkeypatch.setattr(entry, operation_name, operation)
    assert entry.main() == 1
    operation.assert_not_called()
    output = capsys.readouterr().out
    assert "无法写入安全日志" in output and "未开始" in output
    assert str(log_directory) in output and "Traceback" not in output


# 回归认证工具函数：验证用户名小写处理和密码哈希校验保留空格差异。
def test_username_and_password_hash_helpers():
    """哈希验证保留密码空格，不把原始密码当成数据库哈希值。"""
    assert normalize_username("Admin_01") == "admin_01"
    assert verify_password(TEST_PASSWORD, TEST_HASH)
    assert not verify_password(TEST_PASSWORD + " ", TEST_HASH)

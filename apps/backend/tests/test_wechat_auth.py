"""微信身份回归：模拟微信网络响应并使用隔离数据库，验证账号、防重、凭证、退出及脱敏。"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import httpx
import jwt
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

import security
from config import app_config
from crud import user as user_crud
from error_codes import BusinessError, ErrorCode
from integrations import wechat
from main import app
from models.user import User
from security import AUDIENCE, WECHAT_AUDIENCE, create_access_token
from test_auth import TEST_HASH, TEST_PASSWORD, add_user, user_session


pytestmark = pytest.mark.anyio
APP_ID = "wx_isolated_app"
OPEN_ID = "openid_Isolated_A"
UNION_ID = "unionid_Isolated_A"
FAKE_CODE = "isolated-code-never-send-to-wechat"
FAKE_SECRET = "isolated-app-secret-never-used-online"
JWT_KEY = "isolated-wechat-signing-key-" * 3


# 注入虚构配置：所有微信测试不读取真实.env，也不会使用真实小程序凭据。
@pytest.fixture(autouse=True)
def wechat_config(monkeypatch):
    monkeypatch.setattr(app_config, "WECHAT_APP_ID", APP_ID)
    monkeypatch.setattr(app_config, "WECHAT_APP_SECRET", FAKE_SECRET)
    monkeypatch.setattr(app_config, "JWT_SECRET_KEY", JWT_KEY)


# 模拟已通过微信核验的身份：仅在测试中替换外部服务，不提供运行期模拟登录入口。
@pytest.fixture
def identity(monkeypatch):
    mocked = AsyncMock(return_value=(APP_ID, OPEN_ID, UNION_ID))
    monkeypatch.setattr(wechat, "exchange_code", mocked)
    return mocked


# 安装内存HTTP服务：验证真实对接函数的请求参数和错误转换，不向互联网发送凭据。
def stub_wechat(monkeypatch, payload=None, status=200, raw=None, failure=False):
    requests = []
    original_client = httpx.AsyncClient

    # 接收微信兑换请求：返回用例提供的JSON、HTTP错误或网络超时。
    def handle(request):
        requests.append(request)
        if failure:
            raise httpx.ConnectTimeout("unsafe-url-" + str(request.url), request=request)
        if raw is not None:
            return httpx.Response(status, content=raw, request=request)
        return httpx.Response(status, json=payload, request=request)

    # 保留生产对接函数的超时设置，只把传输替换成内存MockTransport。
    def client(**kwargs):
        assert kwargs["timeout"] == 5.0
        return original_client(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(wechat.httpx, "AsyncClient", client)
    return requests


# 为微信本人和退出测试生成正确用途的凭据，避免使用后台默认用途。
def wechat_headers(user_id, version=0):
    token = create_access_token(user_id, version, audience=WECHAT_AUDIENCE)
    return {"Authorization": "Bearer " + token}


# 从隔离事务读取所有账号：用于检查失败未写入、重试未新建以及字段保留。
async def users_in_db(user_session):
    async with user_session() as sessions:
        db = await anext(sessions)
        return list(await db.scalars(select(User).order_by(User.id)))


# 验证完整对接链路：MockTransport模拟微信，新账号只保存身份，响应及日志不泄漏凭据。
async def test_first_login_me_and_private_data(api_client, user_session, monkeypatch, caplog, security_logs):
    requests = stub_wechat(monkeypatch, {"openid": OPEN_ID, "unionid": UNION_ID, "session_key": "private-session-key"})
    caplog.set_level("INFO")
    response = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"code", "message", "data"} and body["code"] == 0
    assert set(body["data"]) == {"access_token", "token_type", "expires_in"}
    assert body["data"]["token_type"] == "bearer" and body["data"]["expires_in"] == 1800
    token = body["data"]["access_token"]
    claims = jwt.decode(token, JWT_KEY, algorithms=["HS256"], audience=WECHAT_AUDIENCE)
    assert set(claims) == {"sub", "ver", "aud", "iat", "exp", "session_expires_at"} and claims["ver"] == 0
    records = await users_in_db(user_session)
    assert len(records) == 1
    user = records[0]
    assert str(user.id) == claims["sub"]
    assert (user.wechat_appid, user.wechat_openid, user.wechat_unionid) == (APP_ID, OPEN_ID, UNION_ID)
    assert user.username is None and user.password_hash is None
    assert user.role == "customer" and user.is_active and not user.must_change_password
    me = await api_client.get("/api/wechat/auth/me", headers={"Authorization": "Bearer " + token})
    assert me.json()["data"] == {"id": user.id, "role": "customer", "is_active": True, "booking_phone_masked": None, "display_name": None, "avatar": None, "booking_restricted_until": None}
    assert len(requests) == 1
    assert dict(requests[0].url.params) == {"appid": APP_ID, "secret": FAKE_SECRET, "js_code": FAKE_CODE, "grant_type": "authorization_code"}
    output = response.text + me.text + caplog.text + (security_logs / "security.log").read_text(encoding="utf-8")
    for private in (OPEN_ID, UNION_ID, FAKE_CODE, FAKE_SECRET, "private-session-key", "password_hash", "session_key"):
        assert private not in output


# 重复登录沿用原账号，不重置原角色、密码、安全计数或当前令牌版本。
@pytest.mark.parametrize("role", ["customer", "operator", "admin"])
async def test_existing_account_preserves_credentials_and_security(api_client, user_session, identity, role):
    locked_until = datetime(2030, 1, 1)
    user = await add_user(user_session, role=role, wechat_appid=APP_ID, wechat_openid=OPEN_ID,
        token_version=7, login_failed_count=5, login_window_started_at=locked_until, login_locked_until=locked_until)
    for number in range(2):
        result = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE + str(number)})
        assert result.status_code == 200
        claims = jwt.decode(result.json()["data"]["access_token"], JWT_KEY, algorithms=["HS256"], audience=WECHAT_AUDIENCE)
        assert claims["sub"] == str(user.id) and claims["ver"] == 7
    records = await users_in_db(user_session)
    assert len(records) == 1
    current = records[0]
    assert current.role == role and current.password_hash == TEST_HASH and current.username == "test_admin"
    assert current.login_failed_count == 5 and current.login_locked_until == locked_until
    assert current.token_version == 7 and current.wechat_unionid == UNION_ID


# UnionID先缺失后补齐：不换内部ID，后续未返回时不能清空已保存值。
async def test_optional_unionid_is_filled_and_preserved(api_client, user_session, identity):
    for unionid in (None, UNION_ID, None):
        identity.return_value = (APP_ID, OPEN_ID, unionid)
        assert (await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})).status_code == 200
    records = await users_in_db(user_session)
    assert len(records) == 1 and records[0].wechat_unionid == UNION_ID


# 拒绝原绑定变化或UnionID已被其他账号使用，失败回滚且不自动关联或合并账号。
@pytest.mark.parametrize("same_openid", [True, False])
async def test_unionid_conflict_does_not_overwrite_or_merge(api_client, user_session, identity, same_openid):
    user = await add_user(user_session, wechat_appid=APP_ID, wechat_openid=OPEN_ID, wechat_unionid=UNION_ID)
    identity.return_value = (APP_ID, OPEN_ID if same_openid else "other_openid", "changed_union" if same_openid else UNION_ID)
    response = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})
    assert response.status_code == 409 and response.json()["code"] == 900003
    records = await users_in_db(user_session)
    assert len(records) == 1 and records[0].id == user.id
    assert records[0].wechat_openid == OPEN_ID and records[0].wechat_unionid == UNION_ID


# 同一个openid字符串在不同AppID下，以及大小写不同的身份，不能互相登录到原账号。
async def test_identity_scope_and_case_are_distinct(api_client, user_session, identity):
    await add_user(user_session, wechat_appid="wx_other_app", wechat_openid=OPEN_ID)
    identity.return_value = (APP_ID, OPEN_ID, None)
    assert (await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})).status_code == 200
    identity.return_value = (APP_ID, OPEN_ID.lower(), None)
    assert (await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})).status_code == 200
    assert len(await users_in_db(user_session)) == 3


# 停用账号不能靠重新微信登录恢复；微信失败不返回令牌也不修改账号。
async def test_disabled_user_cannot_login(api_client, user_session, identity):
    await add_user(user_session, is_active=False, wechat_appid=APP_ID, wechat_openid=OPEN_ID)
    response = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})
    assert response.status_code == 401 and response.json()["code"] == 200004
    assert len(await users_in_db(user_session)) == 1


# 客户端只能提交code：缺少、超长、错误类型及自行传入权限或身份都在微信调用前拒绝。
@pytest.mark.parametrize("payload", [{}, {"code": ""}, {"code": 123}, {"code": "x" * 513},
    {"code": FAKE_CODE, "openid": OPEN_ID}, {"code": FAKE_CODE, "unionid": UNION_ID},
    {"code": FAKE_CODE, "role": "admin"}, {"code": FAKE_CODE, "user_id": 1}, {"code": FAKE_CODE, "appid": APP_ID}])
async def test_login_input_is_minimal_and_redacted(api_client, identity, payload):
    response = await api_client.post("/api/wechat/auth/login", json=payload)
    assert response.status_code == 422 and response.json()["code"] == 100001
    assert FAKE_CODE not in response.text and "input" not in response.json()["data"]["errors"][0]
    identity.assert_not_awaited()


# 缺签名配置时先拒绝，不能先创建微信账号再发现无法签发JWT。
async def test_missing_jwt_key_does_not_create_account(api_client, user_session, identity, monkeypatch):
    monkeypatch.setattr(app_config, "JWT_SECRET_KEY", "")
    response = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})
    assert response.status_code == 503 and response.json()["code"] == 900004
    identity.assert_not_awaited()
    assert not await users_in_db(user_session)


# 微信拒绝或不可用时终止登录，原始外部信息不进入响应，不产生账号。
@pytest.mark.parametrize("error,status", [(ErrorCode.WECHAT_CODE_INVALID, 401), (ErrorCode.WECHAT_NOT_CONFIGURED, 503), (ErrorCode.WECHAT_UNAVAILABLE, 503)])
async def test_wechat_failure_does_not_create_account(api_client, user_session, identity, error, status):
    identity.side_effect = BusinessError(error)
    response = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})
    assert response.status_code == status and response.json()["code"] == int(error)
    assert not await users_in_db(user_session)


# 微信与后台专属接口继续隔离用途；共享本人预约允许微信凭证，不开放管理业务。
async def test_audiences_and_existing_interfaces_stay_separate(api_client, user_session):
    user = await add_user(user_session, role="operator", wechat_appid=APP_ID, wechat_openid=OPEN_ID)
    wechat_auth = wechat_headers(user.id)
    backend_auth = {"Authorization": "Bearer " + create_access_token(user.id)}
    assert (await api_client.get("/api/wechat/auth/me", headers=wechat_auth)).status_code == 200
    assert (await api_client.get("/api/admin/auth/me", headers=backend_auth)).status_code == 200
    for path in ("/api/admin/auth/me", "/api/admin/store", "/api/admin/services"):
        response = await api_client.get(path, headers=wechat_auth)
        assert response.status_code == 401 and response.json()["code"] == 200002
    assert (await api_client.get("/api/bookings", headers=wechat_auth)).status_code == 200
    assert (await api_client.get("/api/wechat/auth/me", headers=backend_auth)).status_code == 401
    assert (await api_client.get("/api/services")).status_code == 200


# 统一角色不会自动生成用户名密码；微信运营账号无法通过后台密码登录猜测开通账号。
async def test_wechat_operator_does_not_gain_password_login(api_client, user_session):
    user = await add_user(user_session, username=None, password_hash=None, role="operator", wechat_appid=APP_ID, wechat_openid=OPEN_ID)
    assert (await api_client.get("/api/wechat/auth/me", headers=wechat_headers(user.id))).json()["data"]["role"] == "operator"
    response = await api_client.post("/api/admin/auth/login", data={"username": "wechat_operator", "password": TEST_PASSWORD})
    assert response.status_code == 401 and response.json()["code"] == 200005


# 本人查询拒绝缺少、错误签名、错误用途及已过期的凭证。
@pytest.mark.parametrize("kind", ["missing", "basic", "malformed", "wrong_key", "expired"])
async def test_bad_wechat_credentials(api_client, user_session, kind):
    user = await add_user(user_session, role="customer", wechat_appid=APP_ID, wechat_openid=OPEN_ID)
    headers = wechat_headers(user.id)
    if kind == "missing":
        headers = {}
    elif kind == "basic":
        headers = {"Authorization": "Basic invalid"}
    elif kind == "malformed":
        headers = {"Authorization": "Bearer invalid"}
    else:
        now = datetime.now(timezone.utc)
        token = jwt.encode({"sub": str(user.id), "ver": 0, "aud": WECHAT_AUDIENCE, "iat": now,
            "exp": now + timedelta(minutes=-1 if kind == "expired" else 30)},
            "wrong-signing-key-" * 3 if kind == "wrong_key" else JWT_KEY, algorithm="HS256")
        headers = {"Authorization": "Bearer " + token}
    response = await api_client.get("/api/wechat/auth/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


# 数据库状态在下次请求生效：停用、版本撤销或清除微信绑定均拒绝旧凭证。
@pytest.mark.parametrize("change,error", [({"is_active": False}, 200004), ({"token_version": 1}, 200003),
    ({"wechat_openid": None}, 200002), ({"wechat_appid": "wx_other_app"}, 200002)])
async def test_current_state_is_checked_each_request(api_client, user_session, change, error):
    user = await add_user(user_session, role="customer", wechat_appid=APP_ID, wechat_openid=OPEN_ID)
    headers = wechat_headers(user.id)
    async with user_session() as sessions:
        db = await anext(sessions)
        stored = await db.get(User, user.id)
        for name, value in change.items():
            setattr(stored, name, value)
        await db.commit()
    response = await api_client.get("/api/wechat/auth/me", headers=headers)
    assert response.status_code == 401 and response.json()["code"] == error


# 退出复用账号版本：所有旧用途JWT同时失效，重新微信登录沿用原ID和新版本。
async def test_logout_revokes_all_old_tokens_and_login_again(api_client, user_session, identity):
    user = await add_user(user_session, role="operator", wechat_appid=APP_ID, wechat_openid=OPEN_ID, login_failed_count=2)
    headers = wechat_headers(user.id)
    backend = {"Authorization": "Bearer " + create_access_token(user.id)}
    result = await api_client.post("/api/wechat/auth/logout", headers=headers)
    assert result.status_code == 200 and result.json()["data"] is None
    assert (await api_client.get("/api/wechat/auth/me", headers=headers)).json()["code"] == 200003
    assert (await api_client.get("/api/admin/auth/me", headers=backend)).json()["code"] == 200003
    assert (await api_client.post("/api/wechat/auth/logout", headers=headers)).status_code == 401
    fresh = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})
    token = fresh.json()["data"]["access_token"]
    claims = jwt.decode(token, JWT_KEY, algorithms=["HS256"], audience=WECHAT_AUDIENCE)
    assert claims["sub"] == str(user.id) and claims["ver"] == 1
    assert (await users_in_db(user_session))[0].login_failed_count == 2


# 固定签发和验签使用的时钟，方便跨越单枚令牌和连续登录的边界。
@pytest.fixture
def renewal_clock(monkeypatch):
    class TokenClock(datetime):
        current = datetime.now(timezone.utc).replace(microsecond=0)

        @classmethod
        def now(cls, tz=None):
            return cls.current.astimezone(tz) if tz is not None else cls.current.replace(tzinfo=None)

    monkeypatch.setattr(security, "datetime", TokenClock)
    monkeypatch.setattr(jwt.api_jwt, "datetime", TokenClock)
    monkeypatch.setattr(app_config, "ACCESS_TOKEN_EXPIRE_MINUTES", 30)
    monkeypatch.setattr(app_config, "WECHAT_SESSION_MAX_HOURS", 24)
    return TokenClock


# 覆盖真实接口的登录和续签，验证旧令牌仍可用到原期限并受账号级退出撤销。
async def test_wechat_renew_keeps_old_expiry_and_account_version(api_client, identity, renewal_clock):
    login = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})
    old_token = login.json()["data"]["access_token"]
    old_auth = {"Authorization": "Bearer " + old_token}
    old_claims = jwt.decode(old_token, JWT_KEY, algorithms=["HS256"], audience=WECHAT_AUDIENCE)
    assert old_claims["session_expires_at"] - old_claims["iat"] == 24 * 3600

    renewal_clock.current += timedelta(minutes=29, seconds=45)
    renewed = await api_client.post("/api/wechat/auth/renew", headers=old_auth)
    assert renewed.status_code == 200
    data = renewed.json()["data"]
    assert data["token_type"] == "bearer" and data["expires_in"] == 1800
    new_token = data["access_token"]
    assert new_token != old_token
    new_auth = {"Authorization": "Bearer " + new_token}
    new_claims = jwt.decode(new_token, JWT_KEY, algorithms=["HS256"], audience=WECHAT_AUDIENCE)
    assert [new_claims[key] for key in ("sub", "ver", "session_expires_at")] == [
        old_claims[key] for key in ("sub", "ver", "session_expires_at")
    ]
    assert (await api_client.get("/api/wechat/auth/me", headers=old_auth)).status_code == 200
    identity.assert_awaited_once()

    renewal_clock.current += timedelta(seconds=15)
    assert (await api_client.get("/api/wechat/auth/me", headers=old_auth)).json()["code"] == 200002
    assert (await api_client.post("/api/wechat/auth/renew", headers=old_auth)).json()["code"] == 200002
    assert (await api_client.post("/api/wechat/auth/logout", headers=new_auth)).status_code == 200
    assert (await api_client.post("/api/wechat/auth/renew", headers=new_auth)).json()["code"] == 200003


# 临近硬截止时续签只延长到会话上限，在最后一枚令牌上返回原令牌及真实剩余秒数。
async def test_wechat_renew_caps_each_new_token(api_client, user_session, renewal_clock):
    user = await add_user(user_session, role="customer", wechat_appid=APP_ID, wechat_openid=OPEN_ID)
    now = int(renewal_clock.current.timestamp())
    old_token = jwt.encode(
        {"sub": str(user.id), "ver": 0, "aud": WECHAT_AUDIENCE, "iat": now - 1790,
         "exp": now + 10, "session_expires_at": now + 20},
        JWT_KEY, algorithm="HS256",
    )
    old_auth = {"Authorization": "Bearer " + old_token}
    renewed = await api_client.post("/api/wechat/auth/renew", headers=old_auth)
    assert renewed.status_code == 200
    data = renewed.json()["data"]
    assert data["expires_in"] == 20
    new_auth = {"Authorization": "Bearer " + data["access_token"]}
    same = await api_client.post("/api/wechat/auth/renew", headers=new_auth)
    assert same.json()["data"] == data
    renewal_clock.current += timedelta(seconds=20)
    assert (await api_client.post("/api/wechat/auth/renew", headers=new_auth)).json()["code"] == 200002


# 无会话截止字段的既有令牌继续服务本人查询，续签只接受新微信令牌。
async def test_wechat_renew_rejects_wrong_audience_missing_claim_and_disabled_user(
    api_client, user_session, renewal_clock,
):
    user = await add_user(user_session, role="customer", wechat_appid=APP_ID, wechat_openid=OPEN_ID)
    now = int(renewal_clock.current.timestamp())
    legacy_token = jwt.encode(
        {"sub": str(user.id), "ver": 0, "aud": WECHAT_AUDIENCE, "iat": now, "exp": now + 60},
        JWT_KEY, algorithm="HS256",
    )
    legacy_auth = {"Authorization": "Bearer " + legacy_token}
    backend_auth = {"Authorization": "Bearer " + create_access_token(user.id)}
    assert (await api_client.post("/api/wechat/auth/renew")).json()["code"] == 200001
    assert (await api_client.post("/api/wechat/auth/renew", headers=backend_auth)).json()["code"] == 200002
    assert (await api_client.get("/api/wechat/auth/me", headers=legacy_auth)).status_code == 200
    assert (await api_client.post("/api/wechat/auth/renew", headers=legacy_auth)).json()["code"] == 200002

    async with user_session() as sessions:
        db = await anext(sessions)
        (await db.get(User, user.id)).is_active = False
        await db.commit()
    assert (await api_client.post("/api/wechat/auth/renew", headers=wechat_headers(user.id))).json()["code"] == 200004


# 旧会话过期后自动登录仍需新的微信码，成功只签发原账号的新会话。
async def test_wechat_auto_login_reuses_original_account(api_client, identity, user_session, renewal_clock):
    url = "/api/wechat/auth/login"
    first = await api_client.post(url, json={"code": FAKE_CODE})
    auth = {"Authorization": "Bearer " + first.json()["data"]["access_token"]}
    renewal_clock.current += timedelta(days=7)
    assert (await api_client.get("/api/wechat/auth/me", headers=auth)).json()["code"] == 200002
    assert (await api_client.post("/api/wechat/auth/renew", headers=auth)).json()["code"] == 200002

    restored = await api_client.post(url, json={"code": "new-isolated-code"}, headers=auth)
    assert restored.status_code == 200
    identity.assert_awaited_with("new-isolated-code")
    records = await users_in_db(user_session)
    assert len(records) == 1
    claims = jwt.decode(
        restored.json()["data"]["access_token"], JWT_KEY, algorithms=["HS256"], audience=WECHAT_AUDIENCE,
    )
    assert claims["sub"] == str(records[0].id)
    assert claims["session_expires_at"] == int(renewal_clock.current.timestamp()) + 24 * 3600


# 换微信、撤销旧版本、注销和后台凭据都不能通过自动登录建号或恢复。
@pytest.mark.parametrize("case, error", [("different_wechat", 200002), ("revoked", 200003),
                                          ("closed", 200004), ("admin_token", 200002)])
async def test_wechat_auto_login_rejects_invalid_continuity(
    api_client, user_session, identity, renewal_clock, case, error,
):
    user = await add_user(user_session, role="customer", wechat_appid=APP_ID, wechat_openid=OPEN_ID)
    auth = wechat_headers(user.id)
    if case == "different_wechat":
        identity.return_value = (APP_ID, "different-isolated-openid", None)
    elif case == "admin_token":
        auth = {"Authorization": "Bearer " + create_access_token(user.id)}
    elif case == "revoked":
        logout = await api_client.post("/api/wechat/auth/logout", headers=auth)
        assert logout.status_code == 200
    else:
        async with user_session() as sessions:
            db = await anext(sessions)
            await db.delete(await db.get(User, user.id))
            await db.commit()

    renewal_clock.current += timedelta(days=2)
    response = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE}, headers=auth)
    assert response.status_code == 401 and response.json()["code"] == error
    assert len(await users_in_db(user_session)) == (0 if case == "closed" else 1)
    if case == "admin_token":
        identity.assert_not_awaited()


# 账号身份清理演练：三列清空并撤销凭证后，旧微信令牌失效；不冒充已实现完整注销。
async def test_identity_cleanup_invalidates_old_credentials(api_client, user_session):
    user = await add_user(user_session, wechat_appid=APP_ID, wechat_openid=OPEN_ID, wechat_unionid=UNION_ID)
    headers = wechat_headers(user.id)
    async with user_session() as sessions:
        db = await anext(sessions)
        stored = await db.get(User, user.id)
        stored.wechat_appid = stored.wechat_openid = stored.wechat_unionid = None
        stored.token_version += 1
        await db.commit()
    assert (await api_client.get("/api/wechat/auth/me", headers=headers)).json()["code"] == 200003
    stored = (await users_in_db(user_session))[0]
    assert stored.wechat_appid is None and stored.wechat_openid is None and stored.wechat_unionid is None
    assert stored.password_hash == TEST_HASH


# 模拟首次查询尚未看见另一请求已提交的账号：真实唯一冲突后回滚重查，不重复调用微信。
async def test_duplicate_insert_rolls_back_and_rereads(api_client, user_session, identity, monkeypatch):
    user = await add_user(user_session, wechat_appid=APP_ID, wechat_openid=OPEN_ID)
    original = user_crud.get_user_by_wechat
    calls = 0

    # 第一次模拟旧查询结果，第二次走真实数据库读取，触发完整并发兜底分支。
    async def stale_once(db, appid, openid):
        nonlocal calls
        calls += 1
        if calls == 1:
            return None
        return await original(db, appid, openid)

    monkeypatch.setattr(user_crud, "get_user_by_wechat", stale_once)
    response = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})
    assert response.status_code == 200 and calls == 2
    identity.assert_awaited_once()
    records = await users_in_db(user_session)
    assert len(records) == 1 and records[0].id == user.id


# 数据库提交失败必须回滚，不能返回成功令牌或留下半个新账号。
async def test_commit_failure_rolls_back_new_account(api_client, user_session, identity, monkeypatch):
    # 在提交位置模拟数据库错误；读取验证不需要提交，不受此替换影响。
    async def fail_commit(db):
        raise SQLAlchemyError("simulated private database error")

    monkeypatch.setattr(AsyncSession, "commit", fail_commit)
    response = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})
    assert response.status_code == 503 and response.json()["code"] == 900002
    assert not await users_in_db(user_session)


# 验证局域网和Nginx代理转发都能进入微信会话，仍由微信身份决定访问权限。
@pytest.mark.parametrize("peer,url,proxy_headers", [
    pytest.param("192.168.48.20", "http://192.168.48.10:8000", {}, id="lan"),
    pytest.param("127.0.0.1", "https://api.example.com", {"X-Forwarded-For": "198.51.100.20"}, id="proxy"),
])
async def test_wechat_session_and_profile_through_network(api_client, identity, peer, url, proxy_headers):
    transport = httpx.ASGITransport(app=app, client=(peer, 50000))
    async with httpx.AsyncClient(transport=transport, base_url=url, headers=proxy_headers) as phone:
        login = await phone.post("/api/wechat/auth/login", json={"code": FAKE_CODE})
        assert login.status_code == 200
        identity.assert_awaited_once_with(FAKE_CODE)
        headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}

        for method, path in (
            ("GET", "/api/wechat/auth/me"),
            ("POST", "/api/wechat/auth/logout"),
            ("GET", "/api/wechat/auth/account-closure"),
            ("POST", "/api/wechat/auth/account-closure"),
        ):
            missing_token = await phone.request(method, path)
            assert (missing_token.status_code, missing_token.json()["code"]) == (401, 200001)

        me = await phone.get("/api/wechat/auth/me", headers=headers)
        assert me.status_code == 200 and me.json()["data"]["role"] == "customer"
        origin_headers = {**headers, "Origin": "http://localhost:5173"}
        assert (await phone.get("/api/wechat/auth/me", headers=origin_headers)).status_code == 200
        assert (await api_client.get("/api/wechat/auth/me", headers=headers)).status_code == 200
        for method, path in (
            ("PUT", "/api/wechat/profile"),
            ("PUT", "/api/wechat/profile/booking-phone"),
            ("POST", "/api/wechat/profile/avatar"),
        ):
            missing_token = await phone.request(method, path)
            assert (missing_token.status_code, missing_token.json()["code"]) == (401, 200001)

        saved_name = await phone.put("/api/wechat/profile", headers=headers, json={"display_name": "资料联调"})
        assert saved_name.status_code == 200 and saved_name.json()["data"]["display_name"] == "资料联调"
        saved_phone = await phone.put(
            "/api/wechat/profile/booking-phone", headers=headers, json={"booking_phone": "13800002208"},
        )
        assert saved_phone.status_code == 200 and saved_phone.json()["data"] == {"booking_phone_masked": "138****2208"}
        admin = await phone.get("/api/admin/auth/me", headers=headers)
        assert (admin.status_code, admin.json()["code"]) == (401, 200002)

        logout = await phone.post("/api/wechat/auth/logout", headers=headers)
        assert logout.status_code == 200 and logout.json()["data"] is None
        revoked = await phone.get("/api/wechat/auth/me", headers=headers)
        assert (revoked.status_code, revoked.json()["code"]) == (401, 200003)


# OpenAPI保留后台OAuth框，新增独立微信Bearer框；三项成功协议均有统一外层。
async def test_wechat_openapi_and_old_urls(api_client):
    schema = (await api_client.get("/openapi.json")).json()
    schemes = schema["components"]["securitySchemes"]
    assert schemes["OAuth2PasswordBearer"]["flows"]["password"]["tokenUrl"] == "/api/admin/auth/login"
    assert schemes["WeChatBearer"]["scheme"] == "bearer"
    assert schema["paths"]["/api/wechat/auth/login"]["post"]["security"] == [{}, {"WeChatBearer": []}]
    for suffix, method in (("me", "get"), ("logout", "post"), ("renew", "post")):
        operation = schema["paths"]["/api/wechat/auth/" + suffix][method]
        assert operation["security"] == [{"WeChatBearer": []}]
        assert operation["description"].startswith("使用场景：")
        if suffix == "renew":
            assert "requestBody" not in operation
    assert schema["paths"]["/api/admin/auth/me"]["get"]["security"] == [{"OAuth2PasswordBearer": []}]
    for old in ("/api/auth/wechat-login", "/api/me"):
        assert (await api_client.get(old)).status_code == 404


# 微信错误按已审核三项映射；没有重试、原始平台报错和session_key回显。
@pytest.mark.parametrize("payload,status,code", [
    ({"errcode": 40029}, 401, 200019), ({"errcode": 40163}, 401, 200019),
    ({"errcode": 40013}, 503, 900007), ({"errcode": 40125}, 503, 900007),
    ({"errcode": 40164}, 503, 900007), ({"errcode": -1}, 503, 900008),
    ({"errcode": 45011}, 503, 900008), ({"errcode": "40029"}, 503, 900008),
    ({}, 503, 900008), ([], 503, 900008), ({"openid": 123}, 503, 900008),
    ({"openid": "bad id"}, 503, 900008), ({"openid": OPEN_ID, "unionid": ""}, 503, 900008),
])
async def test_upstream_errors_are_mapped(api_client, user_session, monkeypatch, payload, status, code):
    requests = stub_wechat(monkeypatch, payload)
    response = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})
    assert response.status_code == status and response.json()["code"] == code
    assert len(requests) == 1 and FAKE_CODE not in response.text and FAKE_SECRET not in response.text
    assert not await users_in_db(user_session)


# 网络超时、HTTP错误及非法JSON统一视为微信依赖不可用，不创建账号也不重试。
@pytest.mark.parametrize("kind", ["timeout", "http", "json"])
async def test_upstream_transport_failures(api_client, user_session, monkeypatch, caplog, kind):
    requests = stub_wechat(monkeypatch, {}, status=500 if kind == "http" else 200,
        raw=b"invalid-json" if kind == "json" else None, failure=kind == "timeout")
    response = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})
    assert response.status_code == 503 and response.json()["code"] == 900008
    assert len(requests) == 1 and not await users_in_db(user_session)
    assert FAKE_SECRET not in response.text + caplog.text and FAKE_CODE not in response.text + caplog.text


# 缺少微信部署凭据只关闭微信登录，不阻断公开接口和原后台认证框。
@pytest.mark.parametrize("field", ["WECHAT_APP_ID", "WECHAT_APP_SECRET"])
async def test_missing_wechat_configuration(api_client, user_session, monkeypatch, field):
    monkeypatch.setattr(app_config, field, "")
    response = await api_client.post("/api/wechat/auth/login", json={"code": FAKE_CODE})
    assert response.status_code == 503 and response.json()["code"] == 900007
    assert not await users_in_db(user_session)
    assert (await api_client.get("/api/services")).status_code == 200


# 只识别AppID+OpenID唯一冲突，不能把UnionID或其他数据库错误当作可重试首次登录。
@pytest.mark.parametrize("message,expected", [
    ("UNIQUE constraint failed: users.wechat_appid, users.wechat_openid", True),
    ("UNIQUE constraint failed: users.wechat_unionid", False),
    ("UNIQUE constraint failed: users.username", False),
])
def test_duplicate_constraint_is_specific(message, expected):
    exc = IntegrityError("private sql", {}, Exception(message))
    assert user_crud.is_wechat_identity_duplicate(exc) is expected

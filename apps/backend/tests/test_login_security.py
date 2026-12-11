"""第3.3安全回归：验证首次改密、退出、重置、冷却、日志和离线恢复，隔离真实数据库。"""

from contextlib import aclosing
import asyncio
from datetime import datetime, timedelta, timezone
import os
import socket
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import HTTPException
from httpx import AsyncClient
import jwt
import pytest
from sqlalchemy.dialects import mysql
from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
import uvicorn

import audit
from config import app_config
from crud import user as crud
from db.connection import get_db
from main import app
from models.user import User
import reset_admin_password as recovery
from security import AUDIENCE, create_access_token, hash_password, verify_password
from services import auth as service


pytestmark = pytest.mark.anyio
PASSWORD = "Only for isolated security tests!"
NEW_PASSWORD = "New password only for isolated tests!"
TEMP_PASSWORD = "Temporary password only for tests!"
HASH = hash_password(PASSWORD)
KEY = "isolated-security-tests-key-" * 3


# 创建已完成改密的虚构账号：供安全回归使用，代表升级前已有账号的兼容状态。
@pytest.fixture
async def users(api_client, monkeypatch):
    monkeypatch.setattr(app_config, "JWT_SECRET_KEY", KEY)
    result = {}
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        for role in ("admin", "operator", "customer"):
            user = User(username=f"security_{role}", password_hash=HASH, role=role, is_active=True)
            db.add(user)
            result[role] = user
        await db.commit()
        for user in result.values():
            await db.refresh(user)
    return result


# 固定冷却测试时间：只控制业务时间，不更改系统时钟或JWT过期时间。
@pytest.fixture
def clock(monkeypatch):
    value = [datetime(2030, 1, 1, 8, 0, 0)]
    # 提供可推进的测试时间，避免等待真实十分钟。
    monkeypatch.setattr(service, "utc_now", lambda: value[0])
    return value


# 签发隔离请求头：用于验证令牌版本，不输出JWT内容。
def headers(user, version=None):
    return {"Authorization": f"Bearer {create_access_token(user.id, user.token_version if version is None else version)}"}


# 查询隔离账号快照：供状态断言使用，每次新会话读取，避免ORM旧对象掩盖变化。
async def read_user(user_id):
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        return await (await anext(sessions)).get(User, user_id)


# 修改测试账号状态：仅为构造冷却和首次改密边界，不操作真实MySQL。
async def update_user(user_id, **changes):
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        user = await db.get(User, user_id)
        for key, value in changes.items():
            setattr(user, key, value)
        await db.commit()


# 执行虚构账号登录：供安全回归取得应用实际签发的JWT。
async def login(client, username="security_operator", password=PASSWORD):
    return await client.post("/api/admin/auth/login", data={"username": username, "password": password})


# 验证新入口必须认证：不携带JWT无法改密、退出或重置密码。
@pytest.mark.parametrize("path,data", [
    ("/api/admin/auth/change-password", {"old_password": PASSWORD, "new_password": NEW_PASSWORD}),
    ("/api/admin/auth/logout", None),
    ("/api/admin/users/2/reset-password", {"admin_password": PASSWORD, "temporary_password": NEW_PASSWORD}),
])
async def test_new_routes_require_authentication(api_client, path, data):
    assert (await api_client.post(path, json=data)).status_code == 401


# 验证首次改密白名单：可以查询本人和改密，但所有后台业务和客户端伪造标记都不能绕过。
async def test_forced_change_gate_and_success(api_client, users):
    user = users["operator"]
    await update_user(user.id, must_change_password=True)
    response = await login(api_client)
    assert response.status_code == 200 and response.json()["must_change_password"] is True
    auth = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert (await api_client.get("/api/admin/auth/me", headers=auth)).json()["data"]["must_change_password"] is True
    for path in ("/api/admin/services", "/api/admin/store", "/api/admin/users"):
        assert (await api_client.get(path, headers=auth)).status_code == 403
    assert (await api_client.put(f"/api/admin/users/{user.id}/access", headers=auth, json={
        "role": "operator", "is_active": True, "must_change_password": False,
    })).status_code == 403
    changed = await api_client.post("/api/admin/auth/change-password", headers=auth, json={
        "old_password": PASSWORD, "new_password": NEW_PASSWORD,
    })
    assert changed.status_code == 200 and NEW_PASSWORD not in changed.text
    current = await read_user(user.id)
    assert not current.must_change_password and current.token_version == 1
    assert verify_password(NEW_PASSWORD, current.password_hash)
    assert not verify_password(PASSWORD, current.password_hash)
    assert (await api_client.get("/api/admin/auth/me", headers=auth)).status_code == 401
    fresh = await login(api_client, password=NEW_PASSWORD)
    assert fresh.status_code == 200 and fresh.json()["must_change_password"] is False
    fresh_auth = {"Authorization": f"Bearer {fresh.json()['access_token']}"}
    assert (await api_client.get("/api/admin/services", headers=fresh_auth)).status_code == 200
    assert (await api_client.get("/api/admin/users", headers=fresh_auth)).status_code == 403


# 验证临时密码账号也能退出：退出只作废JWT，不清除强制改密状态。
async def test_forced_change_account_can_logout(api_client, users):
    user = users["operator"]
    await update_user(user.id, must_change_password=True)
    auth = headers(user)
    assert (await api_client.post("/api/admin/auth/logout", headers=auth)).status_code == 200
    current = await read_user(user.id)
    assert current.must_change_password and current.token_version == 1
    assert (await api_client.get("/api/admin/auth/me", headers=auth)).status_code == 401


# 验证账号级退出：同账号两份JWT一起失效，其他账号不受影响且密码不改变。
async def test_logout_invalidates_all_devices_only_for_this_user(api_client, users):
    user = users["operator"]
    first, second = headers(user), headers(user)
    # 给第二个测试设备签发不同内容的有效JWT，避免两次同秒签发恰好得到相同字符串。
    claims = jwt.decode(second["Authorization"].removeprefix("Bearer "), KEY, algorithms=["HS256"], audience=AUDIENCE)
    claims["jti"] = "isolated-second-device"
    second = {"Authorization": f"Bearer {jwt.encode(claims, KEY, algorithm='HS256')}"}
    assert first != second
    assert (await api_client.post("/api/admin/auth/logout", headers=first)).status_code == 200
    for auth in (first, second):
        assert (await api_client.get("/api/admin/auth/me", headers=auth)).status_code == 401
    assert (await api_client.get("/api/admin/auth/me", headers=headers(users["admin"]))).status_code == 200
    assert (await read_user(user.id)).password_hash == HASH
    assert (await login(api_client)).status_code == 200


# 验证错误旧密码与无效新密码不修改账号：认证错误计数持久化，其余安全状态保持。
@pytest.mark.parametrize("old,new,status", [
    ("Wrong password for isolated tests!", NEW_PASSWORD, 401),
    (PASSWORD, PASSWORD, 422), (PASSWORD, "short", 422),
])
async def test_bad_password_change_does_not_modify_password(api_client, users, old, new, status):
    user = users["operator"]
    response = await api_client.post("/api/admin/auth/change-password", headers=headers(user), json={"old_password": old, "new_password": new})
    assert response.status_code == status
    assert old not in response.text and new not in response.text
    current = await read_user(user.id)
    assert current.password_hash == HASH and current.token_version == 0
    assert current.login_failed_count == (1 if status == 401 else 0)


# 验证管理员重置：旧JWT和旧密码失效，目标需改密，角色及禁用状态均保留。
@pytest.mark.parametrize("role,active", [("operator", True), ("operator", False), ("customer", True)])
async def test_admin_reset_preserves_target_access(api_client, users, clock, role, active):
    target = users[role]
    await update_user(target.id, is_active=active, login_failed_count=5, login_window_started_at=clock[0], login_locked_until=clock[0] + timedelta(minutes=10))
    old_auth = headers(target)
    response = await api_client.post(f"/api/admin/users/{target.id}/reset-password", headers=headers(users["admin"]), json={
        "admin_password": PASSWORD, "temporary_password": TEMP_PASSWORD,
    })
    assert response.status_code == 200
    current = await read_user(target.id)
    assert current.role == role and current.is_active == active
    assert current.must_change_password and current.token_version == 1
    assert current.login_failed_count == 0 and current.login_locked_until is None
    assert current.login_window_started_at is None and verify_password(TEMP_PASSWORD, current.password_hash)
    assert (await api_client.get("/api/admin/auth/me", headers=old_auth)).status_code == 401
    new_login = await login(api_client, username=target.username, password=TEMP_PASSWORD)
    assert new_login.status_code == (200 if active and role == "operator" else 403)


# 验证重置权限和管理员本人保护：不能借重置接口创建管理员、修改管理员或绕过旧密码。
@pytest.mark.parametrize("actor,target,password,status", [
    ("operator", "customer", PASSWORD, 403), ("customer", "operator", PASSWORD, 403),
    ("admin", "admin", PASSWORD, 409), ("admin", "operator", "Wrong administrator password!", 401),
])
async def test_reset_rejects_wrong_actor_target_or_password(api_client, users, actor, target, password, status):
    response = await api_client.post(f"/api/admin/users/{users[target].id}/reset-password", headers=headers(users[actor]), json={
        "admin_password": password, "temporary_password": NEW_PASSWORD,
    })
    assert response.status_code == status
    assert (await read_user(users[target].id)).password_hash == HASH


# 验证已有账号冷却：第五次返回429，冷却中正确密码不能绕过，重试不续期。
async def test_five_failures_lock_without_extending_then_expire(api_client, users, clock):
    for number in range(1, 6):
        response = await login(api_client, password="Wrong password for rate limit!")
        assert response.status_code == (401 if number < 5 else 429)
    user = users["operator"]
    locked = await read_user(user.id)
    assert locked.login_failed_count == 5 and locked.login_locked_until == clock[0] + timedelta(minutes=10)
    assert response.headers["retry-after"] == "600"
    clock[0] += timedelta(minutes=9, seconds=59)
    response = await login(api_client)
    assert response.status_code == 429 and response.headers["retry-after"] == "1"
    current = await read_user(user.id)
    assert current.login_locked_until == locked.login_locked_until and current.login_failed_count == 5
    # 冷却只阻止密码验证，不强制已登录用户退出，也不限制其他账号。
    assert (await api_client.get("/api/admin/auth/me", headers=headers(user))).status_code == 200
    assert (await login(api_client, username=users["admin"].username)).status_code == 200
    clock[0] += timedelta(seconds=1)
    assert (await login(api_client)).status_code == 200
    current = await read_user(user.id)
    assert current.login_failed_count == 0 and current.login_locked_until is None


# 验证未知账号反复失败不建假账号或修改已有账号：对外统一401，内部数据保持原样。
async def test_unknown_login_does_not_create_accounts_or_change_failure_counts(api_client, users):
    for attempt in range(7):
        response = await login(api_client, username="missing_security_user")
        assert response.status_code == 401 and "retry-after" not in response.headers
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        accounts, total = await crud.list_users(await anext(sessions), 0, 20)
        assert len(accounts) == 3
        for account in accounts:
            assert account.login_failed_count == 0 and account.login_locked_until is None


# 验证登录不会吞掉其他故障：服务故障仍保留原状态。
async def test_login_preserves_non_authentication_errors(api_client, users, monkeypatch):
    failure = HTTPException(503, "隔离测试服务暂不可用。")
    monkeypatch.setattr(service, "check_password", AsyncMock(side_effect=failure))
    response = await login(api_client)
    assert response.status_code == 503
    assert response.json()["code"] == 100099 and response.json()["data"] is None
    assert failure.detail not in response.text


# 验证统计窗口和成功清零：过期窗口从本次重新计数，未到阈值时成功登录清空状态。
async def test_failure_window_and_success_reset(api_client, users, clock):
    for attempt in range(4):
        assert (await login(api_client, password="Wrong password before window end!")).status_code == 401
    clock[0] += timedelta(minutes=10)
    assert (await login(api_client, password="Wrong password after window end!")).status_code == 401
    assert (await read_user(users["operator"].id)).login_failed_count == 1
    assert (await login(api_client)).status_code == 200
    user = await read_user(users["operator"].id)
    assert user.login_failed_count == 0 and user.login_window_started_at is None


# 验证敏感操作共用冷却：已登录JWT不能用改密或管理员重置接口无限猜旧密码。
@pytest.mark.parametrize("kind", ["change", "reset"])
async def test_sensitive_password_checks_share_login_limit(api_client, users, clock, kind):
    actor = users["operator" if kind == "change" else "admin"]
    auth = headers(actor)
    for number in range(5):
        if kind == "change":
            response = await api_client.post("/api/admin/auth/change-password", headers=auth, json={
                "old_password": "Wrong old password for tests!", "new_password": NEW_PASSWORD,
            })
        else:
            response = await api_client.post(f"/api/admin/users/{users['operator'].id}/reset-password", headers=auth, json={
                "admin_password": "Wrong old password for tests!", "temporary_password": NEW_PASSWORD,
            })
        assert response.status_code == (401 if number < 4 else 429)
    assert response.headers["retry-after"] == "600"
    blocked_login = await login(api_client, username=actor.username)
    assert blocked_login.status_code == 429 and blocked_login.headers["retry-after"] == "600"
    assert (await read_user(users["operator"].id)).password_hash == HASH


# 验证密码输入错误响应脱敏：缺字段、非法JSON、超长和多传参数均不得回显任何密码。
@pytest.mark.parametrize("path,data", [
    ("/api/admin/auth/change-password", {"old_password": PASSWORD}),
    ("/api/admin/auth/change-password", {"old_password": PASSWORD, "new_password": "x" * 129}),
    ("/api/admin/auth/change-password", {"old_password": PASSWORD, "new_password": NEW_PASSWORD, "user_id": 2}),
    ("/api/admin/users/2/reset-password", {"temporary_password": NEW_PASSWORD}),
    ("/api/admin/users/2/reset-password", {"admin_password": PASSWORD, "temporary_password": "x" * 129}),
    ("/api/admin/users/2/reset-password", {"admin_password": PASSWORD, "new_password": NEW_PASSWORD}),
    ("/api/admin/users/2/reset-password", {"admin_password": PASSWORD, "temporary_password": NEW_PASSWORD, "role": "admin"}),
])
async def test_sensitive_validation_does_not_echo_inputs(api_client, users, path, data):
    response = await api_client.post(path, headers=headers(users["admin"]), json=data)
    assert response.status_code == 422
    assert PASSWORD not in response.text and NEW_PASSWORD not in response.text and "x" * 129 not in response.text
    assert all("input" not in error and "ctx" not in error for error in response.json()["data"]["errors"])


# 验证JWT版本严格校验：旧版、布尔值、负值、字符串及超限版本一律拒绝。
@pytest.mark.parametrize("version", [None, True, -1, "0", 2147483648])
async def test_invalid_or_missing_version_is_rejected(api_client, users, version):
    now = datetime.now(timezone.utc)
    claims = {"sub": str(users["admin"].id), "aud": AUDIENCE, "iat": now, "exp": now + timedelta(minutes=30)}
    if version is not None:
        claims["ver"] = version
    token = jwt.encode(claims, KEY, algorithm="HS256")
    assert (await api_client.get("/api/admin/auth/me", headers={"Authorization": f"Bearer {token}"})).status_code == 401


# 验证版本溢出不回绕：达到INT上限时不退出成功、不重置密码或产生版本0。
async def test_version_overflow_is_safe(api_client, users):
    user = users["operator"]
    await update_user(user.id, token_version=2147483647)
    response = await api_client.post("/api/admin/auth/logout", headers=headers(user, 2147483647))
    assert response.status_code == 503
    assert (await read_user(user.id)).token_version == 2147483647


# 验证事务失败回滚：密码、改密标记、版本和失败状态不能只写入一半。
async def test_change_commit_failure_rolls_back_all_state(api_client, users, monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.exc import OperationalError

    # 模拟提交故障，仍使用真实临时事务检查回滚；不打印异常SQL参数。
    monkeypatch.setattr(AsyncSession, "commit", AsyncMock(side_effect=OperationalError("hidden", {}, Exception("hidden"))))
    response = await api_client.post("/api/admin/auth/change-password", headers=headers(users["operator"]), json={
        "old_password": PASSWORD, "new_password": NEW_PASSWORD,
    })
    assert response.status_code == 503 and "hidden" not in response.text
    user = await read_user(users["operator"].id)
    assert user.password_hash == HASH and user.token_version == 0 and not user.must_change_password


# 验证行锁刷新旧缓存：等待操作期间版本已被撤销，不能用会话缓存的旧状态继续改密。
async def test_locked_refresh_rejects_stale_identity(api_client, users):
    user_id = users["operator"].id
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        cached = await db.get(User, user_id)
        assert cached.token_version == 0
        # 模拟身份已读取后发生撤销；故意不更新ORM缓存，验证FOR UPDATE查询会刷新它。
        await db.execute(update(User).where(User.id == user_id).values(token_version=1).execution_options(synchronize_session=False))
        await db.commit()
        assert cached.token_version == 0
        with pytest.raises(HTTPException) as exc:
            await service.change_password(db, user_id, 0, PASSWORD, NEW_PASSWORD)
        assert exc.value.status_code == 401
        await db.rollback()
    assert (await read_user(user_id)).password_hash == HASH


# 验证安全日志内容和访问边界：记录动作，不包含密码、哈希、完整JWT或HTTP可读入口。
async def test_audit_logs_do_not_store_credentials(api_client, users, security_logs):
    auth = headers(users["operator"])
    await login(api_client, password="Wrong password for logging test!")
    await api_client.post("/api/admin/auth/logout", headers=auth)
    content = (security_logs / "security.log").read_text(encoding="utf-8")
    assert "action=login" in content and "result=bad_password" in content and "action=logout" in content
    for secret in (PASSWORD, NEW_PASSWORD, HASH, auth["Authorization"].removeprefix("Bearer "), "Wrong password for logging test!"):
        assert secret not in content
    assert (await api_client.get("/logs/security.log")).status_code == 404
    handler = audit.logger.handlers[0]
    assert handler.backupCount == 7 and handler.utc and not audit.logger.propagate
    if os.name == "posix":
        assert (security_logs / "security.log").stat().st_mode & 0o777 == 0o600
        assert security_logs.stat().st_mode & 0o777 == 0o700


# 验证归档按七天清理且不误删其他文件：只操作当前用例自己的临时日志目录。
def test_audit_retention_does_not_delete_other_files(security_logs):
    today = datetime.now(timezone.utc).date()
    old = security_logs / f"security.log.{today - timedelta(days=8)}"
    recent = security_logs / f"security.log.{today - timedelta(days=1)}"
    unrelated = security_logs / "notes.txt"
    malformed = security_logs / "security.log.not-a-date"
    for path in (old, recent, unrelated, malformed):
        path.write_text("isolated retention fixture", encoding="utf-8")
    audit.configure_logging()
    assert not old.exists() and recent.exists() and unrelated.exists() and malformed.exists()


# 验证进程关闭后仍持久化失败状态：重新创建数据库引擎和会话，不能绕过冷却。
async def test_rate_limit_survives_new_engine(tmp_path, monkeypatch, clock):
    monkeypatch.setattr(app_config, "JWT_SECRET_KEY", KEY)
    url = f"sqlite+aiosqlite:///{tmp_path / 'persistent.db'}"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(User.__table__.create)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        db.add(User(username="persistent_user", password_hash=HASH, role="operator"))
        await db.commit()
    for attempt in range(5):
        async with sessions() as db:
            try:
                await service.login(db, "persistent_user", "Wrong persistent test password!")
            except HTTPException as exc:
                assert exc.status_code == (401 if attempt < 4 else 429)
                await db.rollback()
    await engine.dispose()
    engine = create_async_engine(url)
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as db:
            with pytest.raises(HTTPException) as exc:
                await service.login(db, "persistent_user", PASSWORD)
            assert exc.value.status_code == 429 and exc.value.headers["Retry-After"] == "600"
            await db.rollback()
    finally:
        await engine.dispose()


# 验证离线恢复仅修改已有管理员：作废JWT并清冷却，不创建账号或修改权限状态。
async def test_offline_recovery_preserves_role_and_active(api_client, users, clock):
    user = users["admin"]
    await update_user(user.id, is_active=False, must_change_password=True, login_failed_count=5, login_locked_until=clock[0] + timedelta(minutes=10))
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        await service.recover_admin(await anext(sessions), user.username, NEW_PASSWORD)
    current = await read_user(user.id)
    assert current.role == "admin" and not current.is_active and not current.must_change_password
    assert current.token_version == 1 and current.login_locked_until is None
    assert verify_password(NEW_PASSWORD, current.password_hash)
    for username in ("missing_admin", users["operator"].username):
        async with aclosing(app.dependency_overrides[get_db]()) as sessions:
            with pytest.raises(ValueError, match="已有|存在"):
                await service.recover_admin(await anext(sessions), username, NEW_PASSWORD)


# 验证恢复命令交互：确认密码、规范用户名，不把密码输出或作为命令参数。
def test_recovery_cli_uses_interactive_input(monkeypatch, capsys):
    monkeypatch.setattr(recovery.connection, "engine", SimpleNamespace())
    # 模拟用户名输入，避免测试等待实际用户。
    monkeypatch.setattr("builtins.input", lambda prompt: "SECURITY_ADMIN")
    # 模拟两次一致的秘密输入，不向真实终端读取密码。
    monkeypatch.setattr(recovery, "getpass", lambda prompt: NEW_PASSWORD)
    operation = AsyncMock()
    monkeypatch.setattr(recovery, "reset_admin", operation)
    assert recovery.main() == 0
    operation.assert_awaited_once_with("security_admin", NEW_PASSWORD)
    output = capsys.readouterr().out
    assert "旧登录已失效" in output and "用新密码重新登录" in output
    assert str(audit.LOG_DIRECTORY / "security.log") in output
    assert NEW_PASSWORD not in output


# 验证恢复命令失败时不写入：缺数据库或两次密码不一致，必须在恢复动作前终止。
@pytest.mark.parametrize("missing_database", [True, False])
def test_recovery_cli_refuses_missing_config_or_mismatch(monkeypatch, missing_database, capsys):
    monkeypatch.setattr(recovery.connection, "engine", None if missing_database else SimpleNamespace())
    # 提供规范的虚构用户名，不向真实终端读取。
    monkeypatch.setattr("builtins.input", lambda prompt: "security_admin")
    passwords = iter([NEW_PASSWORD, TEMP_PASSWORD])
    # 返回不一致的确认密码，验证交互不会偷偷提交。
    monkeypatch.setattr(recovery, "getpass", lambda prompt: next(passwords))
    operation = AsyncMock()
    monkeypatch.setattr(recovery, "reset_admin", operation)
    assert recovery.main() == 1
    operation.assert_not_called()
    assert NEW_PASSWORD not in capsys.readouterr().out


# 模拟恢复调用遇到数据库故障或目标不符合条件：输出须区分原因且不暴露执行明细。
@pytest.mark.parametrize("failure,feedback", [
    (service.AdminRecoveryRejected("目标账号不存在或不是管理员。"), "拒绝恢复"),
    (OperationalError("PRIVATE_SQL_MARKER", {"password": NEW_PASSWORD}, RuntimeError("PRIVATE_ERROR_MARKER")),
     "无法确认新密码是否已保存"),
])
def test_recovery_cli_reports_safe_failure(failure, feedback, monkeypatch, capsys):
    monkeypatch.setattr(recovery.connection, "engine", SimpleNamespace())
    monkeypatch.setattr("builtins.input", lambda prompt: "security_admin")
    monkeypatch.setattr(recovery, "getpass", lambda prompt: NEW_PASSWORD)
    monkeypatch.setattr(recovery, "reset_admin", AsyncMock(side_effect=failure))
    assert recovery.main() == 1
    output = capsys.readouterr().out
    assert feedback in output and "下一步" in output
    assert "PRIVATE_" not in output and NEW_PASSWORD not in output


# 使用独立回环端口做真实HTTP冒烟：只用隔离SQLite，登录、后台读取、退出和旧JWT拒绝。
async def test_loopback_http_login_and_logout(api_client, users):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="on"))
    task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        for attempt in range(500):
            if server.started or task.done():
                break
            await asyncio.sleep(0.01)
        assert server.started
        async with AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
            assert (await client.get("/ready")).status_code == 200
            result = await login(client)
            assert result.status_code == 200
            auth = {"Authorization": f"Bearer {result.json()['access_token']}"}
            assert (await client.get("/api/admin/services", headers=auth)).status_code == 200
            assert (await client.post("/api/admin/auth/logout", headers=auth)).status_code == 200
            assert (await client.get("/api/admin/auth/me", headers=auth)).status_code == 401
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, timeout=10)
        listener.close()


# 验证MySQL锁语句与固定顺序：离线检查FOR UPDATE，不把SQLite当作MySQL并发验收。
async def test_account_locks_use_mysql_for_update_and_id_order():
    calls = []
    # 记录锁定语句而不连接数据库，检查多账号锁的顺序与缓存刷新选项。
    async def capture(statement):
        compiled = statement.compile(dialect=mysql.dialect())
        assert str(compiled).endswith("FOR UPDATE")
        assert statement.get_execution_options()["populate_existing"] is True
        calls.append(list(compiled.params.values())[0])
        return None
    db = SimpleNamespace(scalar=capture)
    assert await crud.lock_users(db, [5, 2, 5]) == {}
    assert calls == [2, 5]


# 检查迁移后的登录校验仍脱敏：表单缺字段时不返回原始输入。
@pytest.mark.parametrize("data", [
    {"username": "test_operator"},
    {"password": PASSWORD},
])
async def test_login_validation_does_not_echo_inputs(api_client, data):
    response = await api_client.post("/api/admin/auth/login", data=data)
    assert response.status_code == 422
    assert PASSWORD not in response.text
    assert all("input" not in error and "ctx" not in error for error in response.json()["data"]["errors"])

"""门店配置回归：验证持久化、旧请求兼容、初始化补缺及数据库约束，不访问业务库。"""

from contextlib import aclosing
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError

from db.connection import get_db
from init_store import initialize_store, main as store_cli
from main import app
from models.store import StoreProfile
from schemas.store import StoreSave
from services import booking
from test_permissions import accounts, auth_headers, STORE


pytestmark = pytest.mark.anyio
SETTINGS = {"booking_capacity": 3, "booking_days_ahead": 0, "booking_slot_minutes": 30, "booking_buffer_minutes": 0}
CONTACT = {"wechat_contact": "store_demo", "latitude": 28.3456789, "longitude": 112.3456789}
POLICY_SETTINGS = {"late_cancel_threshold_minutes": 90, "booking_violation_window_days": 14,
                   "booking_violation_count_threshold": 3, "booking_restriction_days": 5, "max_reschedules": 0}


# 保存新规则后只修改名称，确认旧请求不覆盖规则且合法0被保留。
async def test_settings_persist_and_omitted_fields_preserve_values(api_client, accounts):
    response = await api_client.put("/api/admin/store", json={**STORE, **SETTINGS, **POLICY_SETTINGS}, headers=auth_headers(accounts, "admin"))
    assert response.status_code == 200
    await api_client.put("/api/admin/store", json={**STORE, "name": "只改门店名称"}, headers=auth_headers(accounts, "admin"))
    data = (await api_client.get("/api/admin/store", headers=auth_headers(accounts, "operator"))).json()["data"]
    assert {field: data[field] for field in SETTINGS} == SETTINGS
    assert data["name"] == "只改门店名称"
    assert {field: data[field] for field in POLICY_SETTINGS} == POLICY_SETTINGS
    public = (await api_client.get("/api/store")).json()["data"]
    assert not (public.keys() & POLICY_SETTINGS.keys())


# 新字段沿用原管理员权限，运营可读取但不能修改。
async def test_operator_cannot_change_settings(api_client, accounts):
    await api_client.put("/api/admin/store", json=STORE, headers=auth_headers(accounts, "admin"))
    denied = await api_client.put("/api/admin/store", json={**STORE, **SETTINGS, **CONTACT}, headers=auth_headers(accounts, "operator"))
    assert denied.status_code == 403 and denied.json()["code"] == 200007
    data = (await api_client.get("/api/store")).json()["data"]
    assert data["booking_capacity"] == 2
    assert (data["wechat_contact"], data["latitude"], data["longitude"]) == ("", None, None)


# 门店联系资料回归：首次可省略，已有值可成对保存、原样保留或显式清空。
async def test_store_contact_save_omit_and_clear(api_client, accounts):
    admin = auth_headers(accounts, "admin")
    created = await api_client.put("/api/admin/store", json=STORE, headers=admin)
    assert created.status_code == 200
    defaults = {"wechat_contact": "", "latitude": None, "longitude": None}
    assert {name: created.json()["data"][name] for name in CONTACT} == defaults

    saved = await api_client.put("/api/admin/store", json={**STORE, **CONTACT, "wechat_contact": " store_demo "}, headers=admin)
    assert saved.status_code == 200
    assert {name: saved.json()["data"][name] for name in CONTACT} == CONTACT
    assert (await api_client.put("/api/admin/store", json={**STORE, "name": "只修改门店名称"}, headers=admin)).status_code == 200
    for path in ("/api/store", "/api/admin/store"):
        result = await api_client.get(path, headers=admin)
        assert result.status_code == 200
        assert {name: result.json()["data"][name] for name in CONTACT} == CONTACT

    cleared = await api_client.put("/api/admin/store", json={**STORE, **defaults}, headers=admin)
    assert cleared.status_code == 200
    result = await api_client.get("/api/store")
    assert {name: result.json()["data"][name] for name in CONTACT} == defaults


# 非法联系资料回归：配对、数据类型、范围和只读字段有误时，原门店值保持原样。
@pytest.mark.parametrize("changes", [
    {"latitude": 0}, {"longitude": None}, {"latitude": None, "longitude": 0},
    {"latitude": 91, "longitude": 0}, {"latitude": 0, "longitude": -181},
    {"latitude": True, "longitude": 0}, {"latitude": "28.5", "longitude": 0},
    {"wechat_contact": None}, {"wechat_contact": "x" * 101}, {"online_booking_state": "open"},
])
async def test_invalid_store_contact_does_not_change_store(api_client, accounts, changes):
    admin = auth_headers(accounts, "admin")
    assert (await api_client.put("/api/admin/store", json={**STORE, **CONTACT}, headers=admin)).status_code == 200
    response = await api_client.put("/api/admin/store", json={**STORE, "name": "应拒绝", **changes}, headers=admin)
    assert response.status_code == 422 and response.json()["code"] == 100001
    if changes == {"latitude": 0}:
        assert response.json()["data"]["errors"][0]["message"] == "请同时填写或清空门店纬度和经度。"
    current = (await api_client.get("/api/store")).json()["data"]
    assert {name: current[name] for name in CONTACT} == CONTACT
    assert current["name"] == STORE["name"]


# 门店展示和工作台共用时钟：未来暂停、暂停的起止边界和正常关门一致。
async def test_store_booking_state_matches_workbench(api_client, accounts, monkeypatch):
    now = datetime(2030, 1, 2, 12, tzinfo=booking.BOOKING_ZONE)
    monkeypatch.setattr(booking, "now_in_store", lambda: now)
    admin = auth_headers(accounts, "admin")
    operator = auth_headers(accounts, "operator")
    saved = await api_client.put("/api/admin/store", json=STORE, headers=admin)
    assert saved.status_code == 200 and saved.json()["data"]["online_booking_state"] == "open"
    closure = await api_client.post("/api/admin/closures", headers=operator, json={
        "closure_mode": "custom", "request_id": str(uuid4()),
        "start_at": now.replace(minute=30).isoformat(), "end_at": now.replace(hour=13).isoformat(),
    })
    assert closure.status_code == 201
    for hour, minute, expected in (
        (12, 29, "open"), (12, 30, "paused"), (13, 0, "open"), (21, 30, "outside_business_hours"),
    ):
        now = now.replace(hour=hour, minute=minute)
        public = (await api_client.get("/api/store")).json()["data"]
        manager = (await api_client.get("/api/admin/store", headers=operator)).json()["data"]
        workbench = (await api_client.get("/api/admin/workbench", headers=operator)).json()["data"]
        assert public["online_booking_state"] == manager["online_booking_state"] == workbench["online_booking_state"] == expected
        assert "booking_closures" not in public


# 非法规则先被Schema拦截；同时检查原配置未被部分保存及字段中文错误码。
@pytest.mark.parametrize("field,value", [
    ("booking_capacity", 0), ("booking_capacity", 101), ("booking_capacity", True),
    ("booking_days_ahead", -1), ("booking_days_ahead", 31), ("booking_days_ahead", None),
    ("booking_slot_minutes", 20), ("booking_slot_minutes", 75), ("booking_slot_minutes", "30"),
    ("booking_buffer_minutes", -15), ("booking_buffer_minutes", 31), ("booking_buffer_minutes", 135),
    ("late_cancel_threshold_minutes", -1), ("booking_violation_window_days", 0),
    ("booking_violation_count_threshold", False), ("booking_restriction_days", None), ("max_reschedules", 2),
])
async def test_invalid_settings_do_not_change_store(api_client, accounts, field, value):
    saved = (await api_client.put("/api/admin/store", json={**STORE, **SETTINGS}, headers=auth_headers(accounts, "admin"))).json()["data"]
    response = await api_client.put("/api/admin/store", json={**STORE, **SETTINGS, field: value}, headers=auth_headers(accounts, "admin"))
    body = response.json()
    assert response.status_code == 422 and body["code"] == 100001
    assert any(error["loc"] == ["body", field] for error in body["data"]["errors"])
    assert (await api_client.get("/api/admin/store", headers=auth_headers(accounts, "admin"))).json()["data"] == saved


# 普通读取仍不写默认门店；显式初始化仅首次插入，之后不覆盖管理员设置或ENV变化。
async def test_initialization_only_fills_missing_store(api_client, accounts, monkeypatch):
    assert (await api_client.get("/api/store")).status_code == 404
    monkeypatch.setenv("STORE_NAME", "初始化测试门店")
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        assert await initialize_store(db) is True
    await api_client.put("/api/admin/store", json={**STORE, **SETTINGS}, headers=auth_headers(accounts, "admin"))
    monkeypatch.setenv("STORE_NAME", "不应覆盖原名称")
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        assert await initialize_store(db) is False
    data = (await api_client.get("/api/store")).json()["data"]
    assert data["name"] == STORE["name"]
    assert {field: data[field] for field in SETTINGS} == SETTINGS


# 创建与跳过都是正常退出，终端须能区分是否写入以及去哪里看诊断。
@pytest.mark.parametrize("created,feedback", [(True, "成功创建 1 家"), (False, "跳过。门店已存在")])
def test_store_cli_distinguishes_creation_and_skip(created, feedback, monkeypatch, capsys):
    monkeypatch.setattr("init_store.connection.engine", object())
    monkeypatch.setattr("init_store.run_initialization", AsyncMock(return_value=created))
    assert store_cli() == 0
    output = capsys.readouterr().out
    assert feedback in output and "下一步" in output and "不生成独立日志文件" in output


# 使用现有Schema产生营业时间跨字段错误，验证终端指向实际的两个环境设置项。
def test_store_cli_reports_environment_fields_on_invalid_hours(monkeypatch, capsys):
    monkeypatch.setattr("init_store.connection.engine", object())

    async def invalid_settings():
        StoreSave(name="测试门店", open_time="21:30", close_time="07:30")

    monkeypatch.setattr("init_store.run_initialization", invalid_settings)
    assert store_cli() == 1
    output = capsys.readouterr().out
    assert "门店初始配置有误" in output and "STORE_OPEN_TIME / STORE_CLOSE_TIME" in output
    assert "下一步" in output and "Value error," not in output


# 即使绕过API直接写库，数据库CHECK也拒绝无效规则，不留下部分修改。
@pytest.mark.parametrize("field,value,constraint", [
    ("booking_capacity", 0, "ck_store_booking_capacity"),
    ("booking_days_ahead", -1, "ck_store_booking_days"),
    ("booking_slot_minutes", 20, "ck_store_booking_slot"),
    ("booking_buffer_minutes", 1, "ck_store_booking_buffer"),
    ("latitude", 28.0, "ck_store_coordinates"),
])
async def test_database_constraints_protect_settings(api_client, accounts, field, value, constraint):
    await api_client.put("/api/admin/store", json=STORE, headers=auth_headers(accounts, "admin"))
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        # SQLite和MySQL驱动报告的异常类别不同，实际触发的CHECK名称必须一致。
        with pytest.raises((IntegrityError, OperationalError)) as error:
            async with db.begin_nested():
                store = await db.get(StoreProfile, 1)
                setattr(store, field, value)
                await db.flush()
        assert constraint in str(error.value.orig)


# 独立进程重新导入配置，证明ENV只作为首次初值，且所有读写只发生在临时SQLite文件。
async def test_initialization_uses_environment_seeds(tmp_path):
    env = os.environ.copy()
    env.update(PYTHON_DOTENV_DISABLED="1", PYTHONDONTWRITEBYTECODE="1", APP_ENV="test", CORS_ORIGINS="",
               DB_NAME="", DB_USER="", DB_PASSWORD="", BOOKING_CAPACITY="4", BOOKING_DAYS_AHEAD="0",
               BOOKING_SLOT_MINUTES="30", BOOKING_BUFFER_MINUTES="0", STORE_NAME="测试初始化", STORE_OPEN_TIME="08:00", STORE_CLOSE_TIME="20:00")
    script = """
import asyncio, sys
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from db.base import Base
from init_store import initialize_store
from models.store import StoreProfile

# 子进程仅创建临时SQLite表，用于验证首次初始化初值。
async def check():
    engine = create_async_engine('sqlite+aiosqlite:///' + sys.argv[1])
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with AsyncSession(engine, expire_on_commit=False) as db:
            assert await initialize_store(db)
            row = await db.get(StoreProfile, 1)
            assert (row.booking_capacity, row.booking_days_ahead, row.booking_slot_minutes, row.booking_buffer_minutes) == (4, 0, 30, 0)
            assert row.name == '测试初始化' and row.open_time.hour == 8
            row.booking_capacity = 7
            await db.commit()
            assert not await initialize_store(db)
            assert (await db.get(StoreProfile, 1)).booking_capacity == 7
    finally:
        await engine.dispose()
asyncio.run(check())
"""
    result = subprocess.run([sys.executable, "-B", "-c", script, (tmp_path / "init.db").as_posix()],
                            cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=20)
    assert result.returncode == 0, result.stderr


# 首次缺少基础字段时，不得生成半成品门店。
@pytest.mark.parametrize("missing", ["name", "open_time", "close_time"])
async def test_first_store_requires_complete_basics(api_client, accounts, missing):
    payload = {name: value for name, value in STORE.items() if name != missing}
    response = await api_client.put("/api/admin/store", json=payload, headers=auth_headers(accounts, "admin"))
    assert response.status_code == 422 and response.json()["code"] == 100001
    assert any(item["loc"] == ["body", missing] for item in response.json()["data"]["errors"])
    assert (await api_client.get("/api/store")).status_code == 404


# 每次只改一个字段或成对坐标，其余配置均保持原值。
async def test_store_accepts_single_field_and_coordinates_only(api_client, accounts, monkeypatch):
    # 固定在新旧营业时间的交集，避免请求时刻影响计算出的接单状态。
    monkeypatch.setattr(booking, "now_in_store", lambda: datetime(2030, 1, 1, 12, tzinfo=booking.BOOKING_ZONE))
    admin = auth_headers(accounts, "admin")
    original = {**STORE, **SETTINGS, **POLICY_SETTINGS, "introduction": "保留介绍", "phone": "门店电话"}
    assert (await api_client.put("/api/admin/store", json=original, headers=admin)).status_code == 200
    for change in ({"name": "逐项修改"}, {"open_time": "08:00"}, {"close_time": "20:00"},
                   {"latitude": 0, "longitude": 0}, {"booking_capacity": 4}, {"phone": ""}):
        before = (await api_client.get("/api/admin/store", headers=admin)).json()["data"]
        result = await api_client.put("/api/admin/store", json=change, headers=admin)
        assert result.status_code == 200, result.text
        after = result.json()["data"]
        assert all(after[name] == value for name, value in before.items() if name not in change)
        for name, value in change.items():
            assert after[name] == (value + ":00" if name in {"open_time", "close_time"} else value)
    cleared = await api_client.put("/api/admin/store", json={"latitude": None, "longitude": None}, headers=admin)
    assert cleared.status_code == 200
    assert cleared.json()["data"]["latitude"] is None and cleared.json()["data"]["longitude"] is None


# 单项时间与原值合并校验，失败时整笔不保存，沿用原中文错误码。
async def test_partial_hours_validate_merged_values_atomically(api_client, accounts):
    from error_codes import ErrorCode
    admin = auth_headers(accounts, "admin")
    saved = (await api_client.put("/api/admin/store", json=STORE, headers=admin)).json()["data"]
    response = await api_client.put("/api/admin/store", json={"close_time": "07:00", "phone": "不应保存"}, headers=admin)
    assert response.status_code == 422
    errors = response.json()["data"]["errors"]
    assert errors[0]["code"] == ErrorCode.OPENING_ORDER_INVALID
    assert errors[0]["loc"] == ["body"]
    assert (await api_client.get("/api/admin/store", headers=admin)).json()["data"] == saved


# 可省略不表示可传null，基础字段仍按原类型和非空要求校验。
@pytest.mark.parametrize("change", [{"name": None}, {"name": " "}, {"open_time": None}, {"close_time": None}])
async def test_partial_store_rejects_explicit_empty_required_values(api_client, accounts, change):
    admin = auth_headers(accounts, "admin")
    before = (await api_client.put("/api/admin/store", json=STORE, headers=admin)).json()["data"]
    response = await api_client.put("/api/admin/store", json=change, headers=admin)
    assert response.status_code == 422
    assert (await api_client.get("/api/admin/store", headers=admin)).json()["data"] == before


# 空表单不更新：直接检查发出的SQL，避免只比较回显相同就误判。
async def test_empty_store_form_performs_no_update(api_client, accounts):
    from sqlalchemy import event
    from sqlalchemy.engine import Engine
    admin = auth_headers(accounts, "admin")
    before = (await api_client.put("/api/admin/store", json=STORE, headers=admin)).json()["data"]
    updates = []
    def record_update(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("UPDATE "):
            updates.append(statement)
    event.listen(Engine, "before_cursor_execute", record_update)
    try:
        response = await api_client.put("/api/admin/store", json={}, headers=admin)
    finally:
        event.remove(Engine, "before_cursor_execute", record_update)
    assert response.status_code == 200 and response.json()["data"] == before
    assert updates == []

"""预约回归：用隔离SQLite验证时间边界、快照、防重和本人数据隔离，不替代MySQL并发。"""

from contextlib import aclosing
from datetime import datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from config import app_config
from crud import appointment as crud
from db.connection import get_db
from error_codes import BusinessError, ErrorCode
from main import app
from models.appointment import Appointment, AppointmentEvent
from models.booking_control import BookingRestriction, RetainedBookingRestriction
from models.service import ServiceItem
from models.store import StoreProfile
from models.user import User
from schemas.media import DisplayImage
from security import AUDIENCE, WECHAT_AUDIENCE, create_access_token
from services import booking, media


pytestmark = pytest.mark.anyio
DAY = "2026-10-29"
NOW = datetime(2026, 10, 28, 6, 0, tzinfo=booking.BOOKING_ZONE)


# 固定业务时钟和规则：所有日期用虚构测试数据，不依赖运行当天或本机.env。
@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW)
    monkeypatch.setattr(app_config, "JWT_SECRET_KEY", "isolated-appointment-test-key-" * 3)
    monkeypatch.setattr(app_config, "WECHAT_APP_ID", "wx_isolated_booking")


# 准备三种角色和不同时长项目：仅写当前测试事务，不创建真实门店或账号。
@pytest.fixture
async def setup_booking(api_client, service_categories):
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        # 原容量/时间用例不额外限制提前量；默认120及配置边界由本文件后续用例单独验证。
        db.add(StoreProfile(id=1, name="预约测试门店", introduction="", address="", phone="", open_time=time(7, 30), close_time=time(21, 30), booking_min_advance_minutes=0))
        users = {}
        for role in ("admin", "operator", "customer"):
            users[role] = User(
                username=f"booking_{role}", role=role, is_active=True,
                wechat_appid=app_config.WECHAT_APP_ID, wechat_openid=f"booking_{role}",
                booking_phone="13800000000",
            )
            db.add(users[role])
        services = {}
        for duration in (30, 45, 60):
            services[duration] = ServiceItem(name=f"测试舒缓{duration}", business_type="wellness", category_id=service_categories[("wellness", "单项")], description="", price_cent=9900, duration_minutes=duration, published=True)
            db.add(services[duration])
        await db.commit()
    return users, services


# 生成测试JWT：接口仍通过真实的账号状态、角色及令牌版本检查。
def headers(setup_booking, role="admin", *, audience=WECHAT_AUDIENCE):
    user = setup_booking[0][role]
    return {"Authorization": f"Bearer {create_access_token(user.id, user.token_version, audience=audience)}"}


# 生成一次新的预约提交：需要重试时调用方保留同一份字典及request_id。
def payload(setup_booking, start="10:00", duration=45, **changes):
    data = {"service_id": setup_booking[1][duration].id, "date": DAY, "start_time": start, "request_id": str(uuid4())}
    data.update(changes)
    return data


# 读取指定测试项目的时间卡片：供查询和写入之间的容量对照使用。
async def slots(client, setup_booking, duration=45, day=DAY):
    return await client.get(f"/api/services/{setup_booking[1][duration].id}/time-slots", params={"date": day})


# 空库没有门店时拒绝预约查询；公开读取始终不要求JWT。
async def test_missing_store_is_reported(api_client):
    response = await api_client.get("/api/services/1/time-slots", params={"date": DAY})
    assert response.status_code == 404


# 验证营业起止、15分钟粒度及缓冲：45分钟项目最后可选20:30，不跨午间。
async def test_slots_cover_full_business_day(api_client, setup_booking):
    response = await slots(api_client, setup_booking)
    assert response.status_code == 200
    body = response.json()["data"]
    assert body["timezone"] == "Asia/Shanghai" and body["duration_minutes"] == 45
    assert len(body["slots"]) == 53
    assert body["slots"][0] == {"start_time": "07:30", "end_time": "08:15", "available": True, "remaining_capacity": 2, "unavailable_reason": None}
    assert body["slots"][-1]["start_time"] == "20:30"
    assert any(slot["start_time"] == "11:15" for slot in body["slots"])
    assert all(slot["unavailable_reason"] is None for slot in body["slots"])


# 当天只展示未开始时段，开始恰等于当前时刻也不再可选。
async def test_today_excludes_started_slots(api_client, setup_booking, monkeypatch):
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW.replace(hour=11, minute=15))
    response = await slots(api_client, setup_booking, day="2026-10-28")
    assert response.json()["data"]["slots"][0]["start_time"] == "11:30"


# 查询和创建共用日期范围：过去、第4天以及错误日期格式均拒绝。
@pytest.mark.parametrize("day", ["2026-10-27", "2026-11-01", "not-a-date"])
async def test_invalid_dates(api_client, setup_booking, day):
    assert (await slots(api_client, setup_booking, day=day)).status_code == 422
    assert (await api_client.post("/api/bookings", json=payload(setup_booking, date=day), headers=headers(setup_booking))).status_code == 422


# 不存在、下架和生活服务不能预约，查询与提交规则相同。
@pytest.mark.parametrize("state,expected", [("missing", 404), ("hidden", 404), ("life", 422)])
async def test_nonbookable_services(api_client, setup_booking, state, expected):
    service = setup_booking[1][45]
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        current = await db.get(ServiceItem, service.id)
        if state == "hidden":
            current.published = False
        elif state == "life":
            current.business_type, current.duration_minutes = "life_service", None
            current.category_id = 3
        await db.commit()
    service_id = 2147483647 if state == "missing" else service.id
    assert (await api_client.get(f"/api/services/{service_id}/time-slots", params={"date": DAY})).status_code == expected
    response = await api_client.post("/api/bookings", json=payload(setup_booking, service_id=service_id), headers=headers(setup_booking))
    assert response.status_code == expected


# 创建后保留原快照及带偏移时间，同时检查电话脱敏和备注默认值。
async def test_create_snapshot_and_utc(api_client, setup_booking):
    data = payload(setup_booking)
    response = await api_client.post("/api/bookings", json=data, headers=headers(setup_booking))
    assert response.status_code == 201
    body = response.json()["data"]
    assert len(body) == 13 and body["status"] == "confirmed"
    assert body["booking_phone_snapshot_masked"] == "138****0000" and body["note"] is None
    assert body["user_id"] == setup_booking[0]["admin"].id
    assert body["service_name_snapshot"] == "测试舒缓45" and body["price_cent_snapshot"] == 9900
    assert body["start_at"] == "2026-10-29T10:00:00+08:00"
    assert body["end_at"] == "2026-10-29T10:45:00+08:00"
    assert body["occupied_until"] == "2026-10-29T11:00:00+08:00"
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        saved = await db.get(Appointment, body["id"])
        assert saved.start_at == datetime(2026, 10, 29, 2, 0)


# 项目改价、下架和日期经过后，旧快照及相同请求重试仍返回原记录。
async def test_replay_keeps_original_snapshot(api_client, setup_booking, monkeypatch):
    data = payload(setup_booking)
    first = await api_client.post("/api/bookings", json=data, headers=headers(setup_booking))
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        service = await db.get(ServiceItem, data["service_id"])
        service.name, service.price_cent, service.duration_minutes, service.published = "新名称", 12900, 60, False
        await db.commit()
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW + timedelta(days=5))
    again = await api_client.post("/api/bookings", json=data, headers=headers(setup_booking))
    assert again.status_code == 201 and again.json() == first.json()
    mine = await api_client.get("/api/bookings", headers=headers(setup_booking))
    assert mine.json()["data"]["items"] == [{**first.json()["data"], "service_cover": None}]


# 同一请求编号不能被拿去预约其他时间或项目，原记录不受失败提交影响。
@pytest.mark.parametrize("change", [{"start_time": "11:00"}, {"service_id": 2147483647}])
async def test_request_id_conflict(api_client, setup_booking, change):
    data = payload(setup_booking)
    assert (await api_client.post("/api/bookings", json=data, headers=headers(setup_booking))).status_code == 201
    assert (await api_client.post("/api/bookings", json={**data, **change}, headers=headers(setup_booking))).status_code == 409
    assert len((await api_client.get("/api/bookings", headers=headers(setup_booking))).json()["data"]["items"]) == 1


# 两个账号可使用相同编号各预约一次；容量满后查询仍返回置灰项，新请求409而重试返回原单。
async def test_capacity_and_request_scope(api_client, setup_booking):
    data = payload(setup_booking)
    for role in ("admin", "operator"):
        assert (await api_client.post("/api/bookings", json=data, headers=headers(setup_booking, role))).status_code == 201
    assert (await api_client.post("/api/bookings", json=payload(setup_booking), headers=headers(setup_booking))).status_code == 409
    response = await slots(api_client, setup_booking)
    card = next(slot for slot in response.json()["data"]["slots"] if slot["start_time"] == "10:00")
    assert card["available"] is False and card["remaining_capacity"] == 0
    assert (await api_client.post("/api/bookings", json=data, headers=headers(setup_booking))).status_code == 201


# 两笔先后衔接的预约都可能与候选相交，但没有同时占用两名额，不能误判已满。
async def test_asymmetric_periods_and_buffer(api_client, setup_booking):
    for start in ("08:45", "09:30"):
        assert (await api_client.post("/api/bookings", json=payload(setup_booking, start, 30), headers=headers(setup_booking))).status_code == 201
    response = await api_client.post("/api/bookings", json=payload(setup_booking, "09:00", 45), headers=headers(setup_booking))
    assert response.status_code == 201
    # 09:15处于第一笔的缓冲内，叠加09:00的新预约后已经占满。
    assert (await api_client.post("/api/bookings", json=payload(setup_booking, "09:15", 30), headers=headers(setup_booking))).status_code == 409
    # 10:15恰好是前面最后一笔缓冲的结束时刻，可以接上。
    assert (await api_client.post("/api/bookings", json=payload(setup_booking, "10:15", 30), headers=headers(setup_booking))).status_code == 201


# 创建边界与输入格式：缓冲侵占下班、未对齐、带秒或时区、无效UUID和伪造字段均拒绝。
@pytest.mark.parametrize("changes", [
    {"start_time": "20:45"}, {"start_time": "07:15"}, {"start_time": "09:01"},
    {"start_time": "09:00:01"}, {"start_time": "09:00:00+08:00"},
    {"request_id": "not-a-uuid"}, {"user_id": 99}, {"price_cent_snapshot": 1},
])
async def test_invalid_create_does_not_write(api_client, setup_booking, changes):
    response = await api_client.post("/api/bookings", json=payload(setup_booking, **changes), headers=headers(setup_booking))
    assert response.status_code == 422
    assert (await api_client.get("/api/bookings", headers=headers(setup_booking))).json()["data"]["items"] == []


# 恰好21:30结束缓冲可提交；开始已到当前时刻则拒绝。
async def test_exact_close_and_past_start(api_client, setup_booking, monkeypatch):
    assert (await api_client.post("/api/bookings", json=payload(setup_booking, "20:30"), headers=headers(setup_booking))).status_code == 201
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW.replace(hour=10))
    assert (await api_client.post("/api/bookings", json=payload(setup_booking, date="2026-10-28"), headers=headers(setup_booking))).status_code == 422


# 本人分页不会泄露其他账号的数据，管理员也不能通过本人接口读取运营账号预约。
async def test_mine_is_isolated_and_paginated(api_client, setup_booking):
    for role, start in (("admin", "10:00"), ("operator", "11:00"), ("admin", "12:00")):
        assert (await api_client.post("/api/bookings", json=payload(setup_booking, start), headers=headers(setup_booking, role))).status_code == 201
    response = await api_client.get("/api/bookings?offset=1&limit=1", headers=headers(setup_booking))
    assert len(response.json()["data"]["items"]) == 1 and response.json()["data"]["items"][0]["start_at"].endswith("T10:00:00+08:00")
    assert len((await api_client.get("/api/bookings", headers=headers(setup_booking, "operator"))).json()["data"]["items"]) == 1
    assert (await api_client.get("/api/bookings?limit=101", headers=headers(setup_booking))).status_code == 422


# 首页模式按未结束时间和状态过滤，再按服务开始时间与编号选最近记录。
async def test_upcoming_mine_uses_end_time_and_start_order(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    ids = {}
    for label, role, start, duration in (
        ("ended", "customer", "09:00", 45),
        ("started", "customer", "09:30", 45),
        ("tie_first", "customer", "10:30", 30),
        ("tie_second", "customer", "10:30", 30),
        ("other_user", "operator", "11:15", 30),
        ("cancelled", "customer", "11:30", 30),
        ("latest_created", "customer", "13:00", 30),
    ):
        response = await api_client.post(
            "/api/bookings", json=payload(setup_booking, start, duration), headers=headers(setup_booking, role),
        )
        assert response.status_code == 201, response.json()
        ids[label] = response.json()["data"]["id"]
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        (await db.get(Appointment, ids["cancelled"])).status = "cancelled"
        await db.commit()
    monkeypatch.setattr(booking, "now_in_store", lambda: datetime.fromisoformat(DAY + "T09:45:00+08:00"))
    url = "/api/bookings?status=confirmed"
    recent = await api_client.get(url + "&view=upcoming&limit=1", headers=owner)
    assert recent.status_code == 200 and recent.headers["Cache-Control"] == "no-store"
    page = recent.json()["data"]
    assert page["total"] == 4
    assert [item["id"] for item in page["items"]] == [ids["started"]]
    same_time = await api_client.get(url + "&view=upcoming&offset=1&limit=2", headers=owner)
    assert [item["id"] for item in same_time.json()["data"]["items"]] == [ids["tie_first"], ids["tie_second"]]

    regular = await api_client.get(url + "&limit=1", headers=owner)
    assert regular.json()["data"]["total"] == 5
    assert [item["id"] for item in regular.json()["data"]["items"]] == [ids["latest_created"]]
    monkeypatch.setattr(booking, "now_in_store", lambda: datetime.fromisoformat(DAY + "T13:30:00+08:00"))
    assert (await api_client.get(url + "&view=upcoming", headers=owner)).json()["data"]["items"] == []
    assert (await api_client.get(url + "&view=", headers=owner)).status_code == 422


# 本人历史先按状态筛选再分页，项目封面只查当前页并在签名失败时降级。
async def test_mine_filters_before_paging_and_batches_current_covers(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    ids = {}
    for hour, status, duration in (
        (9, "completed", 45), (10, "cancelled", 45), (11, "confirmed", 30),
        (12, "no_show", 45), (13, "in_service", 30),
    ):
        body = payload(setup_booking, f"{hour:02}:00", duration)
        response = await api_client.post("/api/bookings", json=body, headers=owner)
        assert response.status_code == 201
        ids[status] = response.json()["data"]["id"]
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        for status, appointment_id in ids.items():
            (await db.get(Appointment, appointment_id)).status = status
        # 项目下架后，本人旧预约仍能读取该项目当前允许展示的封面。
        covered_service = setup_booking[1][45].id
        (await db.get(ServiceItem, covered_service)).published = False
        await db.commit()
    cover = DisplayImage(url="https://media.example.test/booking-cover", expires_at=NOW)
    lookup = AsyncMock(return_value={covered_service: [SimpleNamespace(display_image=cover)]})
    monkeypatch.setattr(media, "usage_views", lookup)

    all_records = await api_client.get("/api/bookings", headers=owner)
    assert [item["status"] for item in all_records.json()["data"]["items"]] == [
        "in_service", "confirmed", "no_show", "cancelled", "completed",
    ]
    lookup.reset_mock()
    filters = "status=completed&status=cancelled&status=no_show&limit=2"
    result = await api_client.get("/api/bookings?" + filters, headers=owner)
    page = result.json()["data"]
    assert result.headers["Cache-Control"] == "no-store" and page["total"] == 3
    assert [item["id"] for item in page["items"]] == [ids["no_show"], ids["cancelled"]]
    assert [item["service_cover"]["url"] for item in page["items"]] == [cover.url, cover.url]
    assert set(page["items"][0]["service_cover"]) == {"url", "expires_at"}
    lookup.assert_awaited_once()
    assert lookup.call_args.args[1:] == ("service_id", [covered_service])
    assert lookup.call_args.kwargs == {"public_only": True, "usage_locations": {"cover"}}

    lookup.side_effect = BusinessError(ErrorCode.OSS_UNAVAILABLE)
    result = await api_client.get("/api/bookings?" + filters + "&offset=2", headers=owner)
    assert result.status_code == 200
    item = result.json()["data"]["items"][0]
    assert item["id"] == ids["completed"] and item["service_cover"] is None
    assert (await api_client.get("/api/bookings?status=", headers=owner)).status_code == 422


# 本人预约只使用微信JWT；公开选时供未登录顾客读取。
async def test_booking_permissions(api_client, setup_booking):
    assert (await api_client.post("/api/bookings", json=payload(setup_booking))).status_code == 401
    assert (await api_client.get("/api/bookings")).status_code == 401
    staff_token = headers(setup_booking, audience=AUDIENCE)
    assert (await api_client.post("/api/bookings", json=payload(setup_booking), headers=staff_token)).status_code == 401
    assert (await api_client.get("/api/bookings", headers=staff_token)).status_code == 401
    assert (await slots(api_client, setup_booking)).status_code == 200


# 模拟真机局域网：验证预约流程按微信身份和归属授权。
async def test_booking_flow_on_lan(setup_booking):
    transport = httpx.ASGITransport(app=app, client=("192.168.48.20", 50000))
    data = payload(setup_booking)
    owner = headers(setup_booking, "customer")
    async with httpx.AsyncClient(transport=transport, base_url="http://192.168.48.10:8000") as phone:
        assert (await phone.post("/api/bookings", json=data)).status_code == 401
        response = await phone.post("/api/bookings", json=data, headers=owner)
        assert response.status_code == 201
        url = f"/api/bookings/{response.json()['data']['id']}"
        detail = await phone.get(url, headers=owner)
        assert detail.status_code == 200
        assert len(detail.json()["data"]["check_in_code"]) == 6
        assert (await phone.get(url, headers=headers(setup_booking, "operator"))).status_code == 404
        result = await phone.get("/api/bookings", headers=owner)
        assert result.status_code == 200 and result.json()["data"]["total"] == 1
        assert (await phone.get(url + "/cancel-preview", headers=owner)).status_code == 200
        assert (await phone.get(url + "/time-slots", headers=owner, params={"date": DAY})).status_code == 200


# 写入后模拟数据库失败：事务应撤销预约，下一次合法请求仍可正常提交。
async def test_failed_write_rolls_back(api_client, setup_booking, monkeypatch):
    original = crud.insert_appointment
    # 先刷新到数据库再抛错，确认业务层回滚确实撤销已执行的INSERT。
    async def broken_insert(db, appointment):
        await original(db, appointment)
        raise OperationalError("test statement", {}, RuntimeError("isolated test"))
    monkeypatch.setattr(crud, "insert_appointment", broken_insert)
    assert (await api_client.post("/api/bookings", json=payload(setup_booking), headers=headers(setup_booking))).status_code == 503
    assert (await api_client.get("/api/bookings", headers=headers(setup_booking))).json()["data"]["items"] == []
    monkeypatch.setattr(crud, "insert_appointment", original)
    assert (await api_client.post("/api/bookings", json=payload(setup_booking), headers=headers(setup_booking))).status_code == 201


# 等待锁后必须重新核验账号：模拟拿锁期间JWT版本变化，拒绝继续写入。
async def test_identity_rechecked_after_lock(api_client, setup_booking, monkeypatch):
    changed = SimpleNamespace(id=setup_booking[0]["admin"].id, is_active=True, role="admin", token_version=99)
    monkeypatch.setattr(booking.user_crud, "lock_users", AsyncMock(return_value={changed.id: changed}))
    assert (await api_client.post("/api/bookings", json=payload(setup_booking), headers=headers(setup_booking))).status_code == 401


# 预约不新增个人资料日志：请求编号、项目快照和账号名不能进入安全日志副本。
async def test_booking_does_not_log_request_content(api_client, setup_booking, security_logs):
    data = payload(setup_booking)
    assert (await api_client.post("/api/bookings", json=data, headers=headers(setup_booking))).status_code == 201
    log = (security_logs / "security.log").read_text(encoding="utf-8")
    for value in (data["request_id"], "booking_admin", "测试舒缓45", "service_name_snapshot"):
        assert value not in log


# 调整开始步长和缓冲后，新候选按配置生成，旧预约的占用结束时间仍保持原快照。
async def test_booking_rule_changes_preserve_old_period(api_client, setup_booking, monkeypatch):
    data = payload(setup_booking)
    first = await api_client.post("/api/bookings", json=data, headers=headers(setup_booking))
    setting = {"name": "预约测试门店", "open_time": "07:30", "close_time": "21:30", "booking_slot_minutes": 30, "booking_buffer_minutes": 30}
    assert (await api_client.put("/api/admin/store", json=setting, headers=headers(setup_booking, audience=AUDIENCE))).status_code == 200
    cards = (await slots(api_client, setup_booking)).json()["data"]["slots"]
    assert cards[0]["start_time"] == "07:30" and cards[-1]["start_time"] == "20:00"
    assert not any(card["start_time"] == "10:15" for card in cards)
    assert (await api_client.post("/api/bookings", json=payload(setup_booking, "10:15"), headers=headers(setup_booking))).status_code == 422
    assert (await api_client.post("/api/bookings", json=data, headers=headers(setup_booking))).json() == first.json()


# 配置的0、1小时、2小时、24小时统一换算分钟，查询和直接提交必须执行同一条规则。
@pytest.mark.parametrize("minutes,day,first,before", [
    (0, "2026-10-28", "13:15", "13:00"),
    (60, "2026-10-28", "14:15", "14:00"),
    (120, "2026-10-28", "15:15", "15:00"),
    (1440, "2026-10-29", "13:15", "13:00"),
])
async def test_minimum_advance_query_and_create(api_client, setup_booking, monkeypatch, minutes, day, first, before):
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW.replace(hour=13, minute=10))
    setting = {"name": "提前量测试", "open_time": "07:30", "close_time": "21:30", "booking_min_advance_minutes": minutes}
    assert (await api_client.put("/api/admin/store", json=setting, headers=headers(setup_booking, audience=AUDIENCE))).status_code == 200
    response = await slots(api_client, setup_booking, day=day)
    assert response.json()["data"]["slots"][0]["start_time"] == first
    denied = await api_client.post("/api/bookings", json=payload(setup_booking, before, date=day), headers=headers(setup_booking))
    assert denied.status_code == 422
    allowed = await api_client.post("/api/bookings", json=payload(setup_booking, first, date=day), headers=headers(setup_booking))
    assert allowed.status_code == 201
    assert len((await api_client.get("/api/bookings", headers=headers(setup_booking))).json()["data"]["items"]) == 1


# 恰好达到阈值可约；查询后时间推移则提交重新判断，不沿用旧页面资格。
async def test_advance_exact_boundary_and_stale_selection(api_client, setup_booking, monkeypatch):
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW.replace(hour=13))
    setting = {"name": "边界测试", "open_time": "07:30", "close_time": "21:30", "booking_min_advance_minutes": 60}
    await api_client.put("/api/admin/store", json=setting, headers=headers(setup_booking, audience=AUDIENCE))
    assert (await slots(api_client, setup_booking, day="2026-10-28")).json()["data"]["slots"][0]["start_time"] == "14:00"
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW.replace(hour=13, minute=1))
    assert (await api_client.post("/api/bookings", json=payload(setup_booking, "14:00", date="2026-10-28"), headers=headers(setup_booking))).status_code == 422
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW.replace(hour=13))
    assert (await api_client.post("/api/bookings", json=payload(setup_booking, "14:00", date="2026-10-28"), headers=headers(setup_booking))).status_code == 201


# 新配置只影响新请求；已成功请求即使不再满足提前量，也原样返回且不增加replayed字段。
async def test_advance_change_preserves_retry_and_old_snapshot(api_client, setup_booking):
    data = payload(setup_booking)
    first = await api_client.post("/api/bookings", json=data, headers=headers(setup_booking))
    setting = {"name": "规则变更测试", "open_time": "07:30", "close_time": "21:30", "booking_min_advance_minutes": 2880}
    await api_client.put("/api/admin/store", json=setting, headers=headers(setup_booking, audience=AUDIENCE))
    assert (await slots(api_client, setup_booking)).json()["data"]["slots"] == []
    replay = await api_client.post("/api/bookings", json=data, headers=headers(setup_booking))
    assert replay.status_code == 201 and replay.json() == first.json()
    assert "replayed" not in replay.json()["data"]
    assert (await api_client.post("/api/bookings", json=payload(setup_booking), headers=headers(setup_booking))).status_code == 422


# 本人分页总数也按账号隔离；相同请求重试不增加总数，空页仍返回真实总数。
async def test_mine_page_total_is_scoped_and_replay_safe(api_client, setup_booking):
    first = payload(setup_booking, "10:00")
    auth = headers(setup_booking)
    assert (await api_client.post("/api/bookings", json=first, headers=auth)).status_code == 201
    assert (await api_client.post("/api/bookings", json=first, headers=auth)).status_code == 201
    assert (await api_client.post("/api/bookings", json=payload(setup_booking, "12:00"), headers=auth)).status_code == 201
    assert (await api_client.post("/api/bookings", json=payload(setup_booking, "14:00"), headers=headers(setup_booking, "operator"))).status_code == 201
    for role, expected_total in (("admin", 2), ("operator", 1)):
        page = (await api_client.get("/api/bookings", params={"offset": 100, "limit": 1}, headers=headers(setup_booking, role))).json()["data"]
        assert page == {"items": [], "total": expected_total, "offset": 100, "limit": 1}


# 调低容量不删除旧预约，区间余量最低0；调高后下一请求即能使用新容量。
async def test_capacity_changes_keep_bookings_and_apply_immediately(api_client, setup_booking):
    first_data = payload(setup_booking)
    first = await api_client.post("/api/bookings", json=first_data, headers=headers(setup_booking))
    assert first.status_code == 201
    assert (await api_client.post("/api/bookings", json=payload(setup_booking), headers=headers(setup_booking))).status_code == 201
    setting = {"name": "容量测试", "open_time": "07:30", "close_time": "21:30", "booking_capacity": 1}
    assert (await api_client.put("/api/admin/store", json=setting, headers=headers(setup_booking, audience=AUDIENCE))).status_code == 200
    cards = (await slots(api_client, setup_booking)).json()["data"]["slots"]
    assert next(card for card in cards if card["start_time"] == "10:00")["remaining_capacity"] == 0
    denied = await api_client.post("/api/bookings", json=payload(setup_booking), headers=headers(setup_booking))
    assert denied.status_code == 409 and denied.json()["code"] == 500001
    assert (await api_client.post("/api/bookings", json=first_data, headers=headers(setup_booking))).json() == first.json()
    assert (await api_client.get("/api/bookings", headers=headers(setup_booking))).json()["data"]["total"] == 2
    await api_client.put("/api/admin/store", json={**setting, "booking_capacity": 3}, headers=headers(setup_booking, audience=AUDIENCE))
    assert (await api_client.post("/api/bookings", json=payload(setup_booking), headers=headers(setup_booking))).status_code == 201


# 0天代表仅当天；查询与提交都读当前数据库规则，不沿用ENV中的3天。
async def test_days_ahead_changes_apply_to_query_and_create(api_client, setup_booking):
    setting = {"name": "开放天数测试", "open_time": "07:30", "close_time": "21:30", "booking_days_ahead": 0}
    await api_client.put("/api/admin/store", json=setting, headers=headers(setup_booking, audience=AUDIENCE))
    assert (await slots(api_client, setup_booking, day=NOW.date().isoformat())).status_code == 200
    query = await slots(api_client, setup_booking)
    created = await api_client.post("/api/bookings", json=payload(setup_booking), headers=headers(setup_booking))
    assert query.status_code == created.status_code == 422
    assert query.json()["code"] == created.json()["code"] == 500006
    await api_client.put("/api/admin/store", json={**setting, "booking_days_ahead": 1}, headers=headers(setup_booking, audience=AUDIENCE))
    assert (await slots(api_client, setup_booking)).status_code == 200
    assert (await api_client.post("/api/bookings", json=payload(setup_booking), headers=headers(setup_booking))).status_code == 201


# 缓冲设0后允许服务恰在关门结束，新单占用不再多出15分钟。
async def test_zero_buffer_is_used_by_query_and_new_booking(api_client, setup_booking):
    setting = {"name": "零缓冲测试", "open_time": "07:30", "close_time": "21:30", "booking_buffer_minutes": 0}
    await api_client.put("/api/admin/store", json=setting, headers=headers(setup_booking, audience=AUDIENCE))
    cards = (await slots(api_client, setup_booking)).json()["data"]["slots"]
    assert cards[-1]["start_time"] == "20:45"
    response = await api_client.post("/api/bookings", json=payload(setup_booking, "20:45"), headers=headers(setup_booking))
    assert response.status_code == 201
    data = response.json()["data"]
    assert data["end_at"] == data["occupied_until"]



# 验证门店取消闭环：已确认占容量，取消后释放，补记和原请求重试不会重复写。
async def test_store_cancellation_customer_and_capacity(api_client, setup_booking, monkeypatch, security_logs):
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        store = await db.get(StoreProfile, 1)
        store.booking_capacity = 1
        await db.commit()
    owner = headers(setup_booking, "customer")
    staff = headers(setup_booking, "operator", audience=AUDIENCE)
    payload_at_ten = payload(setup_booking)
    created = await api_client.post("/api/bookings", json=payload_at_ten, headers=owner)
    assert created.status_code == 201
    result = created.json()["data"]
    assert result["status"] == "confirmed"
    booking_id = result["id"]
    path = f"/api/admin/bookings/{booking_id}"

    admin_list = await api_client.get("/api/admin/bookings", headers=staff, params={"date": DAY})
    initial = admin_list.json()["data"]["items"][0]
    assert initial["customer_notification_status"] is None and "booking_phone_snapshot" not in initial
    detail = await api_client.get(path, headers=headers(setup_booking, "operator"))
    assert detail.json()["data"]["booking_phone_snapshot"] == "13800000000"
    assert (await api_client.get(path, headers=owner)).status_code == 403
    assert (await api_client.get(f"/api/bookings/{booking_id}", headers=headers(setup_booking))).status_code == 404
    full = await api_client.post("/api/bookings", json=payload(setup_booking), headers=owner)
    assert full.json()["code"] == 500001

    form = {"cancellation_reason": "门店临时无法接待", "customer_notification_status": "pending"}
    cancelled = await api_client.post(path + "/cancel", headers=staff, json=form)
    assert cancelled.status_code == 200
    assert cancelled.json()["data"]["status"] == "cancelled"
    assert cancelled.json()["data"]["customer_notification_status"] == "pending"
    owner_detail = (await api_client.get(f"/api/bookings/{booking_id}", headers=owner)).json()["data"]
    assert owner_detail["cancellation_reason"] == form["cancellation_reason"]
    assert owner_detail["cancelled_by_store"] is True
    assert "customer_notification_status" not in owner_detail and "booking_phone_snapshot" not in owner_detail
    slots_after = (await slots(api_client, setup_booking)).json()["data"]["slots"]
    assert next(item for item in slots_after if item["start_time"] == "10:00")["remaining_capacity"] == 1
    replay = await api_client.post("/api/bookings", json=payload_at_ten, headers=owner)
    assert replay.status_code == 201 and replay.json()["data"]["id"] == booking_id
    assert replay.json()["data"]["status"] == "cancelled"

    filters = {"status": "cancelled", "customer_notification_status": "pending"}
    assert (await api_client.get("/api/admin/bookings", headers=staff, params=filters)).json()["data"]["total"] == 1
    # 顾客到了原预约时间后才回消息，仍然可以补记已经告知。
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW + timedelta(days=2))
    notification = {"customer_notification_status": "notified"}
    recorded = await api_client.post(path + "/cancel", headers=staff, json=notification)
    recorded_data = recorded.json()["data"]
    assert recorded_data["customer_notification_status"] == "notified"
    assert [item["event_type"] for item in recorded_data["status_history"]] == [
        "submitted", "store_cancelled", "customer_notified",
    ]
    assert (await api_client.post(path + "/cancel", headers=staff, json=notification)).json()["data"] == recorded_data
    assert (await api_client.post(path + "/cancel", headers=staff, json=form)).json()["data"] == recorded_data
    assert (await api_client.get("/api/admin/bookings", headers=staff, params=filters)).json()["data"]["total"] == 0
    assert (await api_client.get("/api/admin/bookings", headers=staff, params={
        "customer_notification_status": "notified",
    })).json()["data"]["total"] == 1
    log = (security_logs / "security.log").read_text(encoding="utf-8")
    assert log.count("action=booking_store_cancelled") == 1
    assert log.count("action=booking_customer_notified") == 1
    assert form["cancellation_reason"] not in log and "13800000000" not in log


# 本人提醒独立于列表分页，按取消时间排序并隔离账号，恰满七天退出提醒。
async def test_customer_cancelled_filter_and_store_notices(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    other = headers(setup_booking, "admin")
    staff = headers(setup_booking, "operator", audience=AUDIENCE)
    first, _ = await reserve_v08(api_client, setup_booking, "10:00")
    second, _ = await reserve_v08(api_client, setup_booking, "11:30")
    self_cancelled, _ = await reserve_v08(api_client, setup_booking, "13:00")
    foreign = await api_client.post("/api/bookings", headers=other, json=payload(setup_booking, "15:00"))
    assert foreign.status_code == 201
    foreign_id = foreign.json()["data"]["id"]
    form = {"cancellation_reason": "门店测试调整", "customer_notification_status": "notified"}
    response = await api_client.post(f"/api/bookings/{self_cancelled}/cancel", headers=owner, json={
        "cancellation_reason": "plan_changed",
    })
    assert response.status_code == 200 and response.json()["data"]["cancelled_by_store"] is False
    for booking_id in (foreign_id, second):
        response = await api_client.post(f"/api/admin/bookings/{booking_id}/cancel", headers=staff, json=form)
        assert response.status_code == 200
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW + timedelta(minutes=1))
    response = await api_client.post(f"/api/admin/bookings/{first}/cancel", headers=staff, json={
        **form, "customer_notification_status": "pending",
    })
    assert response.status_code == 200

    path = "/api/bookings"
    ordinary = await api_client.get(path, headers=owner, params={"status": "cancelled"})
    body = ordinary.json()["data"]
    assert set(body) == {"total", "limit", "offset", "items"}
    assert [item["id"] for item in body["items"]] == [self_cancelled, second, first]
    assert body["items"][0]["service_cover"] is None and body["items"][0]["note"] is None

    filters = {"status": "cancelled", "sort": "cancelled_at_desc", "limit": 1}
    sorted_page = await api_client.get(path, headers=owner, params=filters)
    assert sorted_page.json()["data"]["total"] == 3
    assert [item["id"] for item in sorted_page.json()["data"]["items"]] == [first]
    next_page = await api_client.get(path, headers=owner, params={**filters, "offset": 1})
    assert [item["id"] for item in next_page.json()["data"]["items"]] == [self_cancelled]

    notice_params = {"status": "confirmed", "include_store_cancellations": "true", "limit": 1}
    active_page = await api_client.get(path, headers=owner, params=notice_params)
    assert active_page.headers["cache-control"] == "no-store"
    body = active_page.json()["data"]
    assert body["total"] == 0 and body["items"] == []
    assert [item["booking_id"] for item in body["recent_store_cancellations"]] == [first, second]
    assert body["recent_store_cancellations"][0] == {
        "booking_id": first, "service_name_snapshot": setup_booking[1][45].name,
        "start_at": f"{DAY}T10:00:00+08:00", "cancelled_at": NOW.replace(minute=1).isoformat(),
    }
    other_page = await api_client.get(path, headers=other, params=notice_params)
    assert [item["booking_id"] for item in other_page.json()["data"]["recent_store_cancellations"]] == [foreign_id]

    monkeypatch.setattr(booking, "now_in_store", lambda: NOW + timedelta(days=7))
    expired_by_one = await api_client.get(path, headers=owner, params=notice_params)
    assert [item["booking_id"] for item in expired_by_one.json()["data"]["recent_store_cancellations"]] == [first]
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW + timedelta(days=7, minutes=1))
    aged = await api_client.get(path, headers=owner, params={**filters, "include_store_cancellations": "true"})
    assert aged.json()["data"]["recent_store_cancellations"] == []
    assert [item["id"] for item in aged.json()["data"]["items"]] == [first]


# 验证取消表单、开始时刻和状态分支：已通知可随取消一次保存。
async def test_store_cancellation_validation_and_deadline(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    staff = headers(setup_booking, audience=AUDIENCE)
    first = await api_client.post("/api/bookings", json=payload(setup_booking), headers=owner)
    second = await api_client.post("/api/bookings", json=payload(setup_booking, "09:00"), headers=owner)
    first_path = f"/api/admin/bookings/{first.json()['data']['id']}/cancel"
    second_path = f"/api/admin/bookings/{second.json()['data']['id']}/cancel"
    allowed = {"cancellation_reason": " 顾客已知悉门店临时安排 ", "customer_notification_status": "notified"}
    for invalid in (
        {"customer_notification_status": "pending"},
        {**allowed, "cancellation_reason": None},
        {**allowed, "cancellation_reason": "  "},
        {**allowed, "cancellation_reason": "长" * 501},
        {**allowed, "customer_notification_status": "sent"},
        {**allowed, "phone_contact_result": "not_reached"},
    ):
        assert (await api_client.post(first_path, headers=staff, json=invalid)).status_code == 422
    premature = await api_client.post(first_path, headers=staff, json={"customer_notification_status": "notified"})
    assert premature.status_code == 409 and premature.json()["code"] == 500012
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW + timedelta(days=1, hours=3))
    too_late = await api_client.post(second_path, headers=staff, json=allowed)
    assert too_late.status_code == 409 and too_late.json()["code"] == 500013
    cancelled = await api_client.post(first_path, headers=staff, json=allowed)
    assert cancelled.status_code == 200
    detail = cancelled.json()["data"]
    assert detail["cancellation_reason"] == allowed["cancellation_reason"].strip()
    assert detail["customer_notification_status"] == "notified"
    assert [event["event_type"] for event in detail["status_history"]] == [
        "submitted", "store_cancelled", "customer_notified",
    ]
    conflict = await api_client.post(first_path, headers=staff, json={**allowed, "cancellation_reason": "另一原因"})
    assert conflict.status_code == 409 and conflict.json()["code"] == 500012


# 使取消写入后提交失败：真实回滚应恢复已确认状态，并去掉已有的两条事件。
async def test_store_cancellation_rolls_back_status_and_events(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    staff = headers(setup_booking, audience=AUDIENCE)
    result = await api_client.post("/api/bookings", json=payload(setup_booking), headers=owner)
    path = f"/api/admin/bookings/{result.json()['data']['id']}"

    # 先执行数据库写入，再模拟提交故障，覆盖真正的回滚。
    async def failing_commit(session):
        await session.flush()
        raise OperationalError("isolated statement", {}, RuntimeError("isolated test"))

    with monkeypatch.context() as isolated:
        isolated.setattr(AsyncSession, "commit", failing_commit)
        response = await api_client.post(path + "/cancel", headers=staff, json={
            "cancellation_reason": "需要回滚", "customer_notification_status": "notified",
        })
    assert response.status_code == 503
    detail = (await api_client.get(path, headers=staff)).json()["data"]
    assert detail["status"] == "confirmed" and detail["cancellation_reason"] is None
    assert [event["event_type"] for event in detail["status_history"]] == ["submitted"]

# 签到码只向本人展示，同一顾客先去重，原请求重试保留原码。
async def test_check_in_code_is_private_and_unique_per_customer(api_client, setup_booking, monkeypatch):
    random_values = iter((2731, 2731, 495608, 2731))
    monkeypatch.setattr(booking, "secrets", SimpleNamespace(randbelow=lambda limit: next(random_values)))
    owner = headers(setup_booking, "customer")
    other = headers(setup_booking, "admin")
    staff = headers(setup_booking, "operator", audience=AUDIENCE)
    original_request = payload(setup_booking)
    first = await api_client.post("/api/bookings", json=original_request, headers=owner)
    replay = await api_client.post("/api/bookings", json=original_request, headers=owner)
    second = await api_client.post("/api/bookings", json=payload(setup_booking, "12:00"), headers=owner)
    separate_customer = await api_client.post("/api/bookings", json=payload(setup_booking, "13:00"), headers=other)
    assert first.status_code == replay.status_code == second.status_code == separate_customer.status_code == 201
    assert replay.json() == first.json() and "check_in_code" not in first.json()["data"]

    first_id, second_id, other_id = (res.json()["data"]["id"] for res in (first, second, separate_customer))
    one = await api_client.get(f"/api/bookings/{first_id}", headers=owner)
    two = await api_client.get(f"/api/bookings/{second_id}", headers=owner)
    three = await api_client.get(f"/api/bookings/{other_id}", headers=other)
    assert one.json()["data"]["check_in_code"] == "002731"
    assert two.json()["data"]["check_in_code"] == "495608"
    assert three.json()["data"]["check_in_code"] == "002731"
    assert one.headers["cache-control"] == "no-store"
    assert (await api_client.get(f"/api/bookings/{first_id}", headers=other)).status_code == 404
    listing = await api_client.get("/api/bookings", headers=owner)
    assert all("check_in_code" not in item for item in listing.json()["data"]["items"])
    admin_view = await api_client.get(f"/api/admin/bookings/{first_id}", headers=staff)
    assert "check_in_code" not in admin_view.json()["data"]


# 快捷查码只返回脱敏候选，多笔相同码按预约编号分别确认且校验核对时间。
async def test_staff_check_in_lookup_and_stale_expected_start(api_client, setup_booking, monkeypatch):
    monkeypatch.setattr(booking, "secrets", SimpleNamespace(randbelow=lambda _: 2731))
    owner = headers(setup_booking, "customer")
    lookup_path = "/api/admin/bookings/check-in-candidates"
    staff = headers(setup_booking, "operator")
    code = {"check_in_code": "002731"}
    first = await api_client.post("/api/bookings", headers=owner, json=payload(setup_booking))
    second = await api_client.post("/api/bookings", headers=headers(setup_booking), json=payload(setup_booking))
    assert first.status_code == second.status_code == 201
    first_id, second_id = first.json()["data"]["id"], second.json()["data"]["id"]
    assert (await api_client.post(lookup_path, headers=owner, json=code)).status_code == 403
    assert (await api_client.post(lookup_path, headers=staff, json={"check_in_code": 2731})).status_code == 422

    response = await api_client.post(lookup_path, headers=staff, json=code)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    candidates = response.json()["data"]
    assert [row["id"] for row in candidates] == [first_id, second_id]
    assert set(candidates[0]) == {
        "id", "service_name_snapshot", "start_at", "end_at", "booking_phone_snapshot_last_four",
    }
    assert candidates[0]["booking_phone_snapshot_last_four"] == "0000"
    assert candidates[0]["start_at"].endswith("+08:00")

    target = f"/api/admin/bookings/{second_id}/check-in"
    invalid_time = await api_client.post(target, headers=staff, json={**code, "expected_start_at": DAY + "T10:00:00"})
    assert invalid_time.status_code == 422
    conflict = await api_client.post(
        target, headers=staff, json={**code, "expected_start_at": DAY + "T10:30:00+08:00"},
    )
    assert conflict.status_code == 409 and conflict.json()["code"] == 500012
    assert conflict.json()["message"] == "预约时间已变更，请重新查找。"
    assert (await api_client.post(lookup_path, headers=staff, json=code)).json()["data"] == candidates

    signed_payload = {**code, "expected_start_at": candidates[1]["start_at"]}
    midnight = datetime(2026, 10, 29, tzinfo=booking.BOOKING_ZONE)
    monkeypatch.setattr(booking, "now_in_store", lambda: midnight - timedelta(seconds=1))
    early = await api_client.post(target, headers=staff, json=signed_payload)
    assert early.status_code == 409
    assert early.json() == {"code": 500031, "message": "请在预约当天签到。", "data": None}
    wrong = await api_client.post(target, headers=staff, json={**signed_payload, "check_in_code": "000001"})
    assert wrong.status_code == 409 and wrong.json()["code"] == 500031
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        saved = await db.get(Appointment, second_id)
        assert saved.status == "confirmed" and saved.check_in_failed_count == 0
    assert (await api_client.post(lookup_path, headers=staff, json=code)).json()["data"] == candidates
    monkeypatch.setattr(booking, "now_in_store", lambda: midnight)
    signed = await api_client.post(target, headers=staff, json=signed_payload)
    assert signed.status_code == 200 and signed.json()["data"]["status"] == "in_service"
    assert (await api_client.post(target, headers=staff, json=signed_payload)).json() == signed.json()
    assert [row["id"] for row in (await api_client.post(lookup_path, headers=staff, json=code)).json()["data"]] == [first_id]
    monkeypatch.setattr(booking, "now_in_store", lambda: datetime.fromisoformat(candidates[0]["end_at"]))
    assert (await api_client.post(lookup_path, headers=staff, json=code)).json()["data"] == []


# 快捷查码命中和未命中同样计数，两个端的同账号共享额度且受限时仍能逐笔签到。
async def test_staff_check_in_lookup_window(api_client, setup_booking, monkeypatch):
    monkeypatch.setattr(booking, "secrets", SimpleNamespace(randbelow=lambda _: 2731))
    owner = headers(setup_booking, "customer")
    created = await api_client.post("/api/bookings", headers=owner, json=payload(setup_booking, date=NOW.date().isoformat()))
    assert created.status_code == 201
    booking_id = created.json()["data"]["id"]
    lookup_path = "/api/admin/bookings/check-in-candidates"
    staff = headers(setup_booking, "operator")
    backend_staff = headers(setup_booking, "operator", audience=AUDIENCE)
    hit = {"check_in_code": "002731"}
    miss = {"check_in_code": "000001"}
    assert (await api_client.post(lookup_path, headers=staff, json={"check_in_code": "123"})).status_code == 422
    for index in range(20):
        payload_to_send = hit if index % 2 == 0 else miss
        result = await api_client.post(lookup_path, headers=staff, json=payload_to_send)
        assert result.status_code == 200 and len(result.json()["data"]) == (1 if index % 2 == 0 else 0)
    limited = await api_client.post(lookup_path, headers=backend_staff, json=hit)
    assert limited.status_code == 429 and limited.json()["code"] == 500018
    assert limited.headers["retry-after"] == "60"
    assert (await api_client.post(lookup_path, headers=headers(setup_booking), json=hit)).status_code == 200
    target = f"/api/admin/bookings/{booking_id}/check-in"
    assert (await api_client.post(target, headers=staff, json=hit)).status_code == 200

    monkeypatch.setattr(booking, "now_in_store", lambda: NOW + timedelta(seconds=59))
    last_retry = await api_client.post(lookup_path, headers=staff, json=miss)
    assert last_retry.status_code == 429 and last_retry.headers["retry-after"] == "1"
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW + timedelta(seconds=60))
    assert (await api_client.post(lookup_path, headers=staff, json=miss)).status_code == 200


# 提前签到保留容量，到了开始时间后可完成，完成后立即释放剩余区间并隐藏码。
@pytest.mark.parametrize("completion_form", ["omit", "null", "empty", "note"])
async def test_early_check_in_and_normal_completion(api_client, setup_booking, monkeypatch, completion_form):
    owner = headers(setup_booking, "customer")
    staff = headers(setup_booking, "operator", audience=AUDIENCE)
    original = payload(setup_booking)
    created = await api_client.post("/api/bookings", json=original, headers=owner)
    booking_id = created.json()["data"]["id"]
    mine = f"/api/bookings/{booking_id}"
    admin = f"/api/admin/bookings/{booking_id}"
    submitted = (await api_client.get(mine, headers=owner)).json()["data"]
    code = {"check_in_code": submitted["check_in_code"]}
    assert (await api_client.post(admin + "/check-in", headers=owner, json=code)).status_code == 403
    booking_clock(monkeypatch, 9, 30)
    signed = await api_client.post(admin + "/check-in", headers=staff, json=code)
    assert signed.status_code == 200 and signed.json()["data"]["status"] == "in_service"
    assert signed.json()["data"]["start_at"] == submitted["start_at"]
    assert (await api_client.post(admin + "/check-in", headers=staff, json=code)).json() == signed.json()
    assert (await api_client.get(mine, headers=owner)).json()["data"]["check_in_code"] is None
    assert (await api_client.post(admin + "/complete", headers=staff)).json()["code"] == 500014
    replay = await api_client.post("/api/bookings", headers=owner, json=original)
    assert replay.json()["message"] == "预约服务中。"

    monkeypatch.setattr(booking, "now_in_store", lambda: NOW + timedelta(days=1, hours=4))
    current_slots = (await slots(api_client, setup_booking)).json()["data"]["slots"]
    # 开始时刻已过，比较10:15仍与原区间重叠的候选。
    assert next(slot for slot in current_slots if slot["start_time"] == "10:15")["remaining_capacity"] == 1
    if completion_form == "null":
        finish = await api_client.post(admin + "/complete", headers={**staff, "Content-Type": "application/json"}, content="null")
    else:
        forms = {"omit": {}, "empty": {"json": {}}, "note": {"json": {"completion_note": "已签到仍允许带备注"}}}
        finish = await api_client.post(admin + "/complete", headers=staff, **forms[completion_form])
    assert finish.status_code == 200
    detail = finish.json()["data"]
    assert detail["status"] == "completed" and detail["completion_note"] is None
    assert [item["event_type"] for item in detail["status_history"]] == ["submitted", "checked_in", "completed"]
    assert (await api_client.post(admin + "/complete", headers=staff)).json() == finish.json()
    assert (await api_client.post(admin + "/check-in", headers=staff, json=code)).json()["code"] == 500012
    after_slots = (await slots(api_client, setup_booking)).json()["data"]["slots"]
    assert next(slot for slot in after_slots if slot["start_time"] == "10:15")["remaining_capacity"] == 2
    replay = await api_client.post("/api/bookings", headers=owner, json=original)
    assert replay.json()["message"] == "服务已完成。"


# 漏签到补记：所有空值受同一必填规则，运营可按原预约时间补记并保留私有原因。
async def test_missed_check_in_completion_note_and_boundary(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    staff = headers(setup_booking, "operator", audience=AUDIENCE)
    created = await api_client.post("/api/bookings", json=payload(setup_booking), headers=owner)
    booking_id = created.json()["data"]["id"]
    mine = f"/api/bookings/{booking_id}"
    action = f"/api/admin/bookings/{booking_id}/complete"
    sample = {"completion_note": "  顾客已完成服务，漏签到  "}
    assert (await api_client.post(action, headers=staff, json=sample)).json()["code"] == 500014
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW + timedelta(days=1, hours=4, minutes=45))
    for options in (
        {}, {"content": "null", "headers": {**staff, "Content-Type": "application/json"}},
        {"json": {}}, {"json": {"completion_note": None}}, {"json": {"completion_note": " \t "}},
    ):
        request = {"headers": staff, **options}
        failure = await api_client.post(action, **request)
        assert failure.status_code == 422 and failure.json()["code"] == 500016
    assert (await api_client.post(action, headers=staff, json={"completion_note": "长" * 501})).json()["code"] == 100001
    expired = (await api_client.get(mine, headers=owner)).json()["data"]
    assert expired["status"] == "confirmed" and expired["check_in_code"] is None
    closed = await api_client.post(action.replace("complete", "check-in"), headers=staff, json={"check_in_code": "123456"})
    assert closed.status_code == 409 and closed.json()["code"] == 500015
    finished = await api_client.post(action, headers=staff, json=sample)
    assert finished.status_code == 200
    detail = finished.json()["data"]
    assert detail["completion_note"] == sample["completion_note"].strip()
    assert [event["event_type"] for event in detail["status_history"]] == ["submitted", "completed"]
    own_detail = (await api_client.get(mine, headers=owner)).json()["data"]
    assert own_detail["status"] == "completed" and "completion_note" not in own_detail


# 错误码冷却计数只写当前预约，格式不合法不计次，恰好一分钟后允许正确码。
async def test_check_in_wrong_code_cooldown_and_invalid_inputs(api_client, setup_booking, monkeypatch, security_logs):
    owner = headers(setup_booking, "customer")
    staff = headers(setup_booking, "operator", audience=AUDIENCE)
    created = await api_client.post("/api/bookings", json=payload(setup_booking, date=NOW.date().isoformat()), headers=owner)
    booking_id = created.json()["data"]["id"]
    issued = (await api_client.get(f"/api/bookings/{booking_id}", headers=owner)).json()["data"]["check_in_code"]
    wrong = "444444" if issued != "444444" else "777777"
    action = f"/api/admin/bookings/{booking_id}/check-in"
    for invalid in (None, {}, {"check_in_code": 123456}, {"check_in_code": "１２３４５６"}):
        failure = await api_client.post(action, headers=staff, json=invalid)
        assert failure.status_code == 422 and failure.json()["code"] == 100001
    for _ in range(4):
        failure = await api_client.post(action, headers=staff, json={"check_in_code": wrong})
        assert failure.status_code == 422 and failure.json()["code"] == 500017
        assert issued not in failure.text and wrong not in failure.text
    locked = await api_client.post(action, headers=staff, json={"check_in_code": wrong})
    assert locked.status_code == 429 and locked.json()["code"] == 500018
    assert locked.headers["retry-after"] == "60"
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW + timedelta(seconds=59))
    denied = await api_client.post(action, headers=staff, json={"check_in_code": issued})
    assert denied.status_code == 429 and denied.headers["retry-after"] == "1"
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW + timedelta(seconds=60))
    assert (await api_client.post(action, headers=staff, json={"check_in_code": issued})).status_code == 200
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        saved = await (await anext(sessions)).get(Appointment, booking_id)
        assert saved.check_in_failed_count == 0 and saved.check_in_locked_until is None
    log = (security_logs / "security.log").read_text(encoding="utf-8")
    assert log.count("action=booking_checked_in") == 1 and issued not in log and wrong not in log


# 把业务时钟移到固定预约日的指定时刻，避免测试依赖实际日期。
def booking_clock(monkeypatch, hour, minute=0, *, day=29):
    now = datetime(2026, 10, day, hour, minute, tzinfo=booking.BOOKING_ZONE)
    monkeypatch.setattr(booking, "now_in_store", lambda: now)


# 用顾客身份创建用于v0.8场景的独立预约。
async def reserve_v08(api_client, setup_booking, start):
    form = payload(setup_booking, start)
    response = await api_client.post("/api/bookings", headers=headers(setup_booking, "customer"), json=form)
    assert response.status_code == 201, response.text
    return response.json()["data"]["id"], form


# 顾客填写补充说明时须选其他，失败响应定位说明字段并保留中文操作提示。
async def test_customer_cancellation_note_requires_other_reason(api_client, setup_booking):
    owner = headers(setup_booking, "customer")
    booked, _ = await reserve_v08(api_client, setup_booking, "15:00")
    path = f"/api/bookings/{booked}/cancel"
    form = {"cancellation_reason": "plan_changed", "cancellation_note": "isolated-private-note"}
    response = await api_client.post(path, headers=owner, json=form)
    assert response.status_code == 422
    assert response.json()["code"] == 100001
    assert response.json()["data"]["errors"] == [{
        "code": 100107,
        "loc": ["body", "cancellation_note"],
        "message": "填写补充说明时，取消原因请选择「其他」。",
    }]
    assert form["cancellation_note"] not in response.text

    accepted = await api_client.post(path, headers=owner, json={**form, "cancellation_reason": "other"})
    assert accepted.status_code == 200
    assert accepted.json()["data"]["cancellation_reason"] == "其他：isolated-private-note"


# 取消预览跨过临期界线要重确认；首次正常取消及到点拒绝使用相同口径。
async def test_customer_cancel_crosses_threshold_and_replays(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    other = headers(setup_booking, "operator")
    booked, _ = await reserve_v08(api_client, setup_booking, "15:00")
    path = f"/api/bookings/{booked}/cancel"
    booking_clock(monkeypatch, 13)
    preview = await api_client.get(path + "-preview", headers=owner)
    assert preview.json()["data"] == {
        "is_late_cancel": False, "late_cancel_threshold_minutes": 120,
        "booking_violation_count_in_window": 0, "booking_violation_window_days": 30,
        "restriction_days_if_cancelled": None,
    }
    assert (await api_client.get(path + "-preview", headers=other)).status_code == 404
    booking_clock(monkeypatch, 13, 1)
    form = {"cancellation_reason": "other", "cancellation_note": "  行程变化  "}
    assert (await api_client.post(path, headers=owner, json=form)).json()["code"] == 500019
    result = await api_client.post(path, headers=owner, json={**form, "accept_late_cancel": True})
    assert result.status_code == 200
    assert result.json()["data"]["is_late_cancel"] is True
    assert result.json()["data"]["cancellation_reason"] == "其他：行程变化"
    assert result.json()["data"]["check_in_code"] is None
    booking_clock(monkeypatch, 15)
    assert (await api_client.post(path, headers=owner, json=form)).json() == result.json()
    assert (await api_client.post(path, headers=owner, json={"cancellation_reason": "plan_changed"})).json()["code"] == 500012
    admin = headers(setup_booking, "admin", audience=AUDIENCE)
    detail = (await api_client.get(f"/api/admin/bookings/{booked}", headers=admin)).json()["data"]
    assert [event["event_type"] for event in detail["status_history"]] == ["submitted", "customer_cancelled"]


# 顾客档案按当前账号和取消结果分页，条目编号直接交给通用预约详情接口。
async def test_customer_archive_filters_and_opens_existing_booking_detail(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    admin = headers(setup_booking, "admin", audience=AUDIENCE)
    operator = headers(setup_booking, "operator", audience=AUDIENCE)
    user_id = setup_booking[0]["customer"].id
    path = f"/api/admin/users/{user_id}/booking-history"
    normal, late, confirmed = [(await reserve_v08(api_client, setup_booking, hour))[0]
                              for hour in ("10:00", "14:00", "19:00")]
    form = {"cancellation_reason": "plan_changed"}
    booking_clock(monkeypatch, 8)
    assert (await api_client.post(f"/api/bookings/{normal}/cancel", headers=owner, json=form)).status_code == 200
    booking_clock(monkeypatch, 13)
    response = await api_client.post(
        f"/api/bookings/{late}/cancel", headers=owner, json={**form, "accept_late_cancel": True},
    )
    assert response.status_code == 200
    assert (await api_client.get(path, headers=operator)).status_code == 403
    assert (await api_client.get(path, headers=headers(setup_booking))).status_code == 401
    customer = (await api_client.get(
        "/api/admin/users", headers=admin, params={"user_id": user_id, "login_type": "wechat"},
    )).json()["data"]["items"][0]
    assert customer["booking_phone_masked"] == "138****0000" and "booking_phone" not in customer
    response = await api_client.get(path, headers=admin, params={"limit": 2})
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    result = response.json()["data"]
    assert result["total"] == 3
    assert [(row["id"], row["cancellation_kind"]) for row in result["items"]] == [(confirmed, None), (late, "late")]
    assert "booking_phone_snapshot" not in result["items"][0]
    for kind, expected in (("normal_cancel", normal), ("late_cancel", late)):
        response = await api_client.get(path, headers=admin, params={"result": kind})
        items = response.json()["data"]["items"]
        assert len(items) == 1 and items[0]["id"] == expected
        detail = await api_client.get(f"/api/admin/bookings/{items[0]['id']}", headers=admin)
        assert detail.json()["data"]["id"] == expected
    assert (await api_client.get(path, headers=admin, params={"result": "cancelled"})).status_code == 422
    assert (await api_client.get(path.replace(f"/{user_id}/", "/2147483647/"), headers=admin)).status_code == 404


# 改约使用原始快照，在容量只够自己的重叠时段排除旧占用；两套编号各按原请求匹配。
async def test_reschedule_keeps_snapshot_and_both_request_ids(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    admin = headers(setup_booking, "admin", audience=AUDIENCE)
    booked, original = await reserve_v08(api_client, setup_booking, "10:00")
    path = f"/api/bookings/{booked}"
    before = (await api_client.get(path, headers=owner)).json()["data"]
    settings = {"name": "调整参数", "open_time": "07:30", "close_time": "21:30",
                "booking_capacity": 1, "booking_buffer_minutes": 30}
    assert (await api_client.put("/api/admin/store", headers=admin, json=settings)).status_code == 200
    slots_result = (await api_client.get(path + "/time-slots", headers=owner, params={"date": DAY})).json()["data"]
    assert next(card for card in slots_result["slots"] if card["start_time"] == "10:15")["available"]
    form = {"date": DAY, "start_time": "10:15", "request_id": str(uuid4())}
    response = await api_client.post(path + "/reschedule", headers=owner, json=form)
    assert response.status_code == 200, response.text
    after = response.json()["data"]
    assert after["id"] == booked and after["status"] == "confirmed"
    assert after["previous_start_at"] == before["start_at"]
    assert after["end_at"].endswith("11:00:00+08:00") and after["occupied_until"].endswith("11:15:00+08:00")
    assert after["check_in_code"] == before["check_in_code"] and after["price_cent_snapshot"] == before["price_cent_snapshot"]
    assert (await api_client.post("/api/bookings", headers=owner, json=original)).json()["data"]["start_at"] == after["start_at"]
    changed_creation = {**original, "start_time": "10:15"}
    assert (await api_client.post("/api/bookings", headers=owner, json=changed_creation)).json()["code"] == 500009
    assert (await api_client.post(path + "/reschedule", headers=owner, json={**form, "start_time": "11:00"})).json()["code"] == 500030
    assert (await api_client.post(path + "/reschedule", headers=owner, json={**form, "request_id": str(uuid4())})).json()["code"] == 500022
    assert (await api_client.post(path + "/reschedule", headers=owner, json=form)).json() == response.json()
    history = (await api_client.get(f"/api/admin/bookings/{booked}", headers=admin)).json()["data"]["status_history"]
    assert [event["event_type"] for event in history] == ["submitted", "rescheduled"]
    assert history[1]["previous_start_at"] == before["start_at"] and history[1]["new_start_at"] == after["start_at"]


# 混合计次覆盖快照、过期前不延长、人工解除后重触发和重置不删除历史。
async def test_mixed_violations_release_then_reset(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    admin = headers(setup_booking, "admin", audience=AUDIENCE)
    operator = headers(setup_booking, "operator", audience=AUDIENCE)
    user_id = setup_booking[0]["customer"].id
    miss, late, extra, after_release = [(await reserve_v08(api_client, setup_booking, hour))[0]
                                       for hour in ("10:00", "14:00", "17:00", "19:00")]
    restriction_path = f"/api/admin/users/{user_id}/restrictions"
    cancellation = {"cancellation_reason": "plan_changed", "accept_late_cancel": True}
    booking_clock(monkeypatch, 10, 44)
    no_show = f"/api/admin/bookings/{miss}/no-show"
    assert (await api_client.post(no_show, headers=operator)).json()["code"] == 500023
    booking_clock(monkeypatch, 10, 45)
    assert (await api_client.post(no_show, headers=operator)).status_code == 200
    assert (await api_client.post(no_show, headers=operator)).status_code == 200
    booking_clock(monkeypatch, 12, 1)
    preview = (await api_client.get(f"/api/bookings/{late}/cancel-preview", headers=owner)).json()["data"]
    assert preview["booking_violation_count_in_window"] == 1 and preview["restriction_days_if_cancelled"] == 7
    assert (await api_client.post(f"/api/bookings/{late}/cancel", headers=owner, json=cancellation)).json()["code"] == 500020
    result = await api_client.post(f"/api/bookings/{late}/cancel", headers=owner, json={**cancellation, "accepted_restriction_days": 7})
    assert result.status_code == 200 and result.json()["data"]["triggered_booking_restriction"]
    blocked = await api_client.post("/api/bookings", headers=owner, json=payload(setup_booking, "16:00"))
    assert blocked.status_code == 403
    assert blocked.json() == {
        "code": 500024, "message": "预约限制将于以下时间结束\n2026年11月05日 12:01:00", "data": None,
    }
    first = (await api_client.get(restriction_path, headers=admin)).json()["data"]["items"][0]
    history_path = restriction_path.replace("/restrictions", "/restriction-history")
    response = await api_client.get(history_path, headers=admin, params={"limit": 1})
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json()["data"] == {"total": 1, "offset": 0, "limit": 1, "items": [first]}
    assert (await api_client.get(history_path, headers=operator)).status_code == 403
    assert (await api_client.get("/api/wechat/auth/me", headers=owner)).json()["data"]["booking_restricted_until"] == first["expires_at"]
    booking_clock(monkeypatch, 16, 5)
    assert (await api_client.post(f"/api/bookings/{extra}/cancel", headers=owner, json=cancellation)).status_code == 200
    state = (await api_client.get(restriction_path, headers=admin)).json()["data"]
    assert state["booking_violation_count_in_window"] == 3 and state["items"] == [first]

    release = f"/api/admin/restrictions/{first['id']}/release"
    assert (await api_client.post(release, headers=owner, json={"reason": "核实"})).status_code == 403
    assert (await api_client.get(restriction_path, headers=operator)).status_code == 403
    assert (await api_client.post(release, headers=operator, json={"reason": "  "})).status_code == 422
    released = await api_client.post(release, headers=operator, json={"reason": "核实"})
    assert released.status_code == 200
    assert released.json()["data"]["released_by_user_id"] == setup_booking[0]["operator"].id
    repeated = await api_client.post(release, headers=admin, json={"reason": "重复操作"})
    assert repeated.json() == released.json()
    assert (await api_client.get(restriction_path, headers=admin)).json()["data"] == {"booking_violation_count_in_window": 3, "items": []}
    booking_clock(monkeypatch, 17, 10)
    assert (await api_client.post(f"/api/bookings/{after_release}/cancel", headers=owner,
                                  json={**cancellation, "accepted_restriction_days": 7})).status_code == 200
    second = (await api_client.get(restriction_path, headers=admin)).json()["data"]["items"][0]
    assert first["id"] != second["id"]
    reset = f"/api/admin/users/{user_id}/booking-violations/reset"
    assert (await api_client.post(reset, headers=operator, json={"reason": "重新计次"})).json()["code"] == 200007
    assert (await api_client.post(reset, headers=admin, json={"reason": "重新计次"})).json()["data"]["released_restriction_id"] == second["id"]
    assert (await api_client.get(restriction_path, headers=admin)).json()["data"] == {"booking_violation_count_in_window": 0, "items": []}
    assert (await api_client.get(f"/api/bookings/{after_release}", headers=owner)).json()["data"]["triggered_booking_restriction"]


# 更正被计入窗口的上一笔爽约，关联的限制也解除，顾客看不到内部原因。
@pytest.mark.parametrize("target", ["completed", "cancelled"])
async def test_no_show_correction_of_earlier_violation(api_client, setup_booking, monkeypatch, target):
    owner = headers(setup_booking, "customer")
    admin = headers(setup_booking, "admin", audience=AUDIENCE)
    user_id = setup_booking[0]["customer"].id
    first, _ = await reserve_v08(api_client, setup_booking, "10:00")
    second, _ = await reserve_v08(api_client, setup_booking, "14:00")
    booking_clock(monkeypatch, 10, 45)
    assert (await api_client.post(f"/api/admin/bookings/{first}/no-show", headers=admin)).status_code == 200
    marked = (await api_client.get(f"/api/bookings/{first}", headers=owner)).json()["data"]
    assert marked["no_show_marked_at"] == f"{DAY}T10:45:00+08:00"
    booking_clock(monkeypatch, 12, 1)
    response = await api_client.post(f"/api/bookings/{second}/cancel", headers=owner, json={
        "cancellation_reason": "plan_changed", "accept_late_cancel": True, "accepted_restriction_days": 7,
    })
    assert response.status_code == 200 and response.json()["data"]["triggered_booking_restriction"]
    booking_clock(monkeypatch, 12, 2)
    correction = f"/api/admin/bookings/{first}/no-show-correction"
    body = {"corrected_status": target, "reason": "测试内部依据"}
    operator = headers(setup_booking, "operator")
    assert (await api_client.post(correction, headers=owner, json=body)).status_code == 403
    assert (await api_client.post(correction, headers=operator, json={**body, "reason": " "})).status_code == 422
    corrected = await api_client.post(correction, headers=operator, json=body)
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["data"]["status_history"][-1]["correction_reason"] == body["reason"]
    assert (await api_client.post(correction, headers=admin, json=body)).json() == corrected.json()
    conflict = await api_client.post(correction, headers=operator, json={**body, "reason": "另一份原因"})
    assert conflict.status_code == 409 and conflict.json()["code"] == 500012
    refreshed = await api_client.get(f"/api/bookings/{first}", headers=owner)
    assert refreshed.json()["data"]["status"] == target and body["reason"] not in refreshed.text
    assert refreshed.json()["data"]["no_show_marked_at"] is None
    assert refreshed.json()["data"]["is_late_cancel"] is None
    if target == "cancelled":
        assert refreshed.json()["data"]["cancellation_reason"] == "经门店核实，预约已取消。"
        page = await api_client.get("/api/bookings", headers=owner, params={
            "status": "cancelled", "sort": "cancelled_at_desc", "include_store_cancellations": "true",
        })
        assert [item["id"] for item in page.json()["data"]["items"]] == [first, second]
        assert page.json()["data"]["recent_store_cancellations"] == []
        assert refreshed.json()["data"]["cancelled_by_store"] is False
    assert (await api_client.get(f"/api/admin/users/{user_id}/restrictions", headers=admin)).json()["data"] == {
        "booking_violation_count_in_window": 1, "items": [],
    }

# 按同一时间点取工作台的一页有效限制，到期、尚未开始、已解除和注销保留项均排除。
async def test_active_restrictions_page(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    operator = headers(setup_booking, "operator")
    admin = headers(setup_booking, "admin", audience=AUDIENCE)
    current = setup_booking[0]["customer"]
    booking_ids = [(await reserve_v08(api_client, setup_booking, hour))[0]
                   for hour in ("10:00", "11:00", "12:00", "13:00", "14:00")]
    booking_clock(monkeypatch, 10, 45)
    now = booking.to_utc(booking.now_in_store())
    day = timedelta(days=1)
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        other = User(username="active_restriction_test", display_name="小周_测试", role="customer", is_active=True)
        db.add(other)
        await db.flush()
        restrictions = []
        cases = (
            (current.id, now, now + day, None),
            (other.id, now - day, now + day, None),
            (current.id, now - day, now, None),
            (current.id, now + day, now + 2 * day, None),
            (current.id, now - day, now + day, now - day),
        )
        for booking_id, (user_id, starts_at, expires_at, released_at) in zip(booking_ids, cases, strict=True):
            event = AppointmentEvent(appointment_id=booking_id, occurred_at=starts_at, event_type="no_show_marked")
            db.add(event)
            await db.flush()
            row = BookingRestriction(
                user_id=user_id, source_event_id=event.id, source_type="no_show", starts_at=starts_at,
                expires_at=expires_at, booking_violation_count_threshold_snapshot=2,
                violation_window_start_at=starts_at - 30 * day, released_at=released_at,
            )
            db.add(row)
            restrictions.append(row)
        db.add(RetainedBookingRestriction(wechat_identity_hmac=b"x" * 32, expires_at=now + day))
        await db.commit()
    path = "/api/admin/restrictions"
    assert (await api_client.get(path)).status_code == 401
    assert (await api_client.get(path, headers=owner)).status_code == 403
    assert (await api_client.get(path, headers=operator, params={"limit": 101})).status_code == 422
    first = await api_client.get(path, headers=operator, params={"limit": 1})
    assert first.status_code == 200 and first.headers["cache-control"] == "no-store"
    assert first.json()["data"] == {"total": 2, "offset": 0, "limit": 1, "items": [{
        "id": restrictions[0].id, "user_id": current.id, "display_name": None,
        "booking_phone_masked": "138****0000", "source_type": "no_show",
        "expires_at": "2026-10-30T10:45:00+08:00",
    }]}
    second = (await api_client.get(path, headers=admin, params={"offset": 1, "limit": 1})).json()["data"]
    assert second["total"] == 2 and second["items"][0]["id"] == restrictions[1].id
    assert second["items"][0]["booking_phone_masked"] is None
    for keyword in (" 小周 ", str(other.id), "_"):
        result = await api_client.get(path, headers=operator, params={"keyword": keyword, "limit": 1})
        assert result.json()["data"] == {"total": 1, "offset": 0, "limit": 1, "items": second["items"]}
    for keyword in ("%", "9" * 50):
        result = await api_client.get(path, headers=operator, params={"keyword": keyword})
        assert result.json()["data"] == {"total": 0, "offset": 0, "limit": 20, "items": []}
    blank = await api_client.get(path, headers=operator, params={"keyword": "   ", "limit": 1})
    assert blank.json() == first.json()
    assert (await api_client.get(path, headers=operator, params={"keyword": "字" * 51})).status_code == 422
    exhausted = (await api_client.get(path, headers=operator, params={"offset": 2})).json()["data"]
    assert exhausted == {"total": 2, "offset": 2, "limit": 20, "items": []}
    for row in restrictions[2:4]:
        released = await api_client.post(f"{path}/{row.id}/release", headers=operator, json={"reason": "核实"})
        assert released.status_code == 200 and released.json()["data"]["released_at"] is None


# 暂停模式只接收对应字段，缺项、档位错误和多填字段使用具体校验码。
@pytest.mark.parametrize("mode, fields, code, location, message", [
    ("duration", {}, 100101, ["body"], "请填写暂停时长（15、30或60分钟）。"),
    ("duration", {"duration_minutes": 20}, 100107, ["body", "duration_minutes"], "暂停时长请选择15、30或60分钟。"),
    ("duration", {"duration_minutes": 15, "start_at": None}, 100117, ["body", "start_at"], "请求中包含不允许提交的字段。"),
    ("custom", {}, 100101, ["body"], "请填写暂停开始时间（带时区）和暂停结束时间（带时区）。"),
    ("custom", {"start_at": f"{DAY}T10:00:00+08:00"}, 100101, ["body"], "请填写暂停结束时间（带时区）。"),
    ("custom", {"duration_minutes": 15}, 100117, ["body", "duration_minutes"], "请求中包含不允许提交的字段。"),
    ("today", {"end_at": f"{DAY}T10:00:00+08:00"}, 100117, ["body", "end_at"], "请求中包含不允许提交的字段。"),
])
async def test_closure_mode_returns_specific_validation_error(
    api_client, setup_booking, mode, fields, code, location, message,
):
    staff = headers(setup_booking, "operator", audience=AUDIENCE)
    response = await api_client.post("/api/admin/closures", headers=staff, json={
        "closure_mode": mode, "request_id": str(uuid4()), **fields,
    })
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == 100001
    assert body["data"]["errors"] == [{"code": code, "loc": location, "message": message}]


# 暂停按整个服务加缓冲判断，既有预约保留；两条相交暂停可分开撤销。
async def test_booking_closures_overlap_and_workbench(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    staff = headers(setup_booking, "operator", audience=AUDIENCE)
    booked, _ = await reserve_v08(api_client, setup_booking, "10:30")
    assert (await api_client.get("/api/admin/workbench", headers=owner)).status_code == 403
    forms = [
        {"closure_mode": "custom", "request_id": str(uuid4()),
         "start_at": f"{DAY}T10:00:00+08:00", "end_at": f"{DAY}T11:00:00+08:00"},
        {"closure_mode": "custom", "request_id": str(uuid4()),
         "start_at": f"{DAY}T10:30:00+08:00", "end_at": f"{DAY}T12:00:00+08:00"},
    ]
    first, second = [await api_client.post("/api/admin/closures", headers=staff, json=form) for form in forms]
    assert first.status_code == second.status_code == 201
    assert (await api_client.post("/api/admin/closures", headers=staff, json=forms[0])).json() == first.json()
    changed = {**forms[0], "end_at": f"{DAY}T11:30:00+08:00"}
    assert (await api_client.post("/api/admin/closures", headers=staff, json=changed)).json()["code"] == 500029
    cards = {card["start_time"]: card for card in (await slots(api_client, setup_booking)).json()["data"]["slots"]}
    assert cards["09:00"]["available"]
    assert cards["09:15"]["unavailable_reason"] == "booking_paused"
    assert (await api_client.post("/api/bookings", headers=owner, json=payload(setup_booking, "09:15"))).json()["code"] == 500025
    assert (await api_client.get(f"/api/bookings/{booked}", headers=owner)).json()["data"]["status"] == "confirmed"

    revoked = f"/api/admin/closures/{first.json()['data']['id']}/revoke"
    assert (await api_client.post(revoked, headers=staff)).status_code == 200
    cards = {card["start_time"]: card for card in (await slots(api_client, setup_booking)).json()["data"]["slots"]}
    assert cards["09:15"]["available"] and cards["10:00"]["unavailable_reason"] == "booking_paused"
    booking_clock(monkeypatch, 10, 31)
    overview = (await api_client.get("/api/admin/workbench", headers=staff)).json()["data"]
    assert overview["online_booking_state"] == "paused" and overview["confirmed_count"] == 1
    assert [item["id"] for item in overview["booking_closures"]] == [second.json()["data"]["id"]]
    stopped = await api_client.post("/api/admin/closures", headers=staff, json={"closure_mode": "today", "request_id": str(uuid4())})
    assert stopped.json()["data"]["end_at"] == "2026-10-30T00:00:00+08:00"
    assert (await slots(api_client, setup_booking, day="2026-10-30")).json()["data"]["slots"][0]["available"]


# 跨日期待处理先筛选再分页，结果变化后同步工作台数量。
async def test_workbench_pending_actions_share_filter(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    staff = headers(setup_booking, "operator")
    listing = "/api/admin/bookings"
    workbench = "/api/admin/workbench"
    prior = await api_client.post(
        "/api/bookings", headers=owner, json=payload(setup_booking, "10:00", date="2026-10-28"),
    )
    assert prior.status_code == 201
    missed = prior.json()["data"]["id"]
    notified_later, _ = await reserve_v08(api_client, setup_booking, "09:00")
    in_service, _ = await reserve_v08(api_client, setup_booking, "10:00")
    future, _ = await reserve_v08(api_client, setup_booking, "11:00")
    await api_client.post(
        f"{listing}/{notified_later}/cancel", headers=staff,
        json={"cancellation_reason": "门店调整", "customer_notification_status": "pending"},
    )
    booking_clock(monkeypatch, 9, 30)
    signed = await api_client.post(
        f"{listing}/{in_service}/check-in", headers=staff,
        json={"check_in_code": (await api_client.get(f"/api/bookings/{in_service}", headers=owner)).json()["data"]["check_in_code"]},
    )
    assert signed.status_code == 200
    booking_clock(monkeypatch, 10, 44)
    before_end = (await api_client.get(listing, headers=staff, params={"pending_action": "service_outcome"})).json()["data"]
    assert [item["id"] for item in before_end["items"]] == [missed]
    booking_clock(monkeypatch, 10, 45)
    query = {"pending_action": "all", "limit": 1}
    pages = [
        (await api_client.get(listing, headers=staff, params={**query, "offset": offset})).json()["data"]
        for offset in range(3)
    ]
    assert [page["total"] for page in pages] == [3, 3, 3]
    assert [page["items"][0]["id"] for page in pages] == [missed, notified_later, in_service]
    summary = (await api_client.get(workbench, headers=staff)).json()["data"]
    assert summary["pending_action_count"] == 3
    assert summary["pending_notification_count"] == 1
    assert (await api_client.get(listing, headers=owner, params=query)).status_code == 403
    assert (await api_client.get(listing, headers=staff, params={"pending_action": "invalid"})).status_code == 422

    assert (await api_client.post(f"{listing}/{missed}/no-show", headers=staff)).status_code == 200
    assert (await api_client.post(f"{listing}/{in_service}/complete", headers=staff)).status_code == 200
    assert (await api_client.post(
        f"{listing}/{notified_later}/cancel", headers=staff, json={"customer_notification_status": "notified"},
    )).status_code == 200
    for group in ("all", "service_outcome", "customer_notification"):
        empty = (await api_client.get(listing, headers=staff, params={"pending_action": group})).json()["data"]
        assert empty["total"] == 0 and empty["items"] == []
    assert (await api_client.get(workbench, headers=staff)).json()["data"]["pending_action_count"] == 0
    ordinary = (await api_client.get(listing, headers=staff, params={"date": DAY, "status": "confirmed"})).json()["data"]
    assert [item["id"] for item in ordinary["items"]] == [future]


# 预约编号在同一列表中和日期、状态等条件一起筛选，分页总数仍以过滤结果为准。
async def test_admin_booking_list_filters_by_booking_id(api_client, setup_booking):
    staff = headers(setup_booking, "operator")
    owner = headers(setup_booking, "customer")
    first, _ = await reserve_v08(api_client, setup_booking, "10:00")
    second, _ = await reserve_v08(api_client, setup_booking, "11:00")
    listing = "/api/admin/bookings"
    response = await api_client.get(listing, headers=staff, params={"booking_id": second, "date": DAY})
    assert response.status_code == 200
    page = response.json()["data"]
    assert page["total"] == 1 and [item["id"] for item in page["items"]] == [second]

    for params, total in [
        ({"booking_id": first, "status": "completed"}, 0),
        ({"booking_id": second, "date": "2026-11-01"}, 0),
        ({"booking_id": second, "pending_action": "customer_notification"}, 0),
        ({"booking_id": 2147483647}, 0),
        ({"booking_id": second, "offset": 1}, 1),
    ]:
        response = await api_client.get(listing, headers=staff, params=params)
        page = response.json()["data"]
        assert page["total"] == total and page["items"] == []

    for invalid in ("", "null", "abc", 0, 2147483648):
        response = await api_client.get(listing, headers=staff, params={"booking_id": invalid})
        assert response.status_code == 422
    forbidden = await api_client.get(listing, headers=owner, params={"booking_id": second})
    assert forbidden.status_code == 403


# 关键词按项目快照或昵称匹配，再与筛选取交集，匿名历史单仍可按项目搜索。
async def test_admin_booking_list_filters_by_keyword(api_client, setup_booking):
    staff = headers(setup_booking, "operator")
    customer = headers(setup_booking, "customer")
    first, _ = await reserve_v08(api_client, setup_booking, "10:00")
    second, _ = await reserve_v08(api_client, setup_booking, "11:00")
    historical, _ = await reserve_v08(api_client, setup_booking, "12:00")
    async with aclosing(app.dependency_overrides[get_db]()) as sessions:
        db = await anext(sessions)
        user = await db.get(User, setup_booking[0]["customer"].id)
        user.display_name = "小白_体验"
        (await db.get(Appointment, first)).service_name_snapshot = "肩颈%护理"
        (await db.get(Appointment, second)).service_name_snapshot = "头部放松"
        old = await db.get(Appointment, historical)
        old.service_name_snapshot = "肩颈历史护理"
        old.status = "completed"
        old.user_id = old.check_in_code = old.request_id = old.booking_phone_snapshot = None
        await db.commit()

    listing = "/api/admin/bookings"
    for params, total, ids in [
        ({"keyword": " 肩颈 ", "limit": 1, "offset": 1}, 2, [historical]),
        ({"keyword": "肩颈", "status": "completed", "date": DAY}, 1, [historical]),
        ({"keyword": "肩颈", "pending_action": "customer_notification"}, 0, []),
        ({"keyword": "小白", "booking_id": second}, 1, [second]),
        ({"keyword": "小白"}, 2, [first, second]),
        ({"keyword": "%"}, 1, [first]),
        ({"keyword": "_"}, 2, [first, second]),
        ({"keyword": "   "}, 3, [first, second, historical]),
    ]:
        response = await api_client.get(listing, headers=staff, params=params)
        assert response.status_code == 200
        page = response.json()["data"]
        assert page["total"] == total
        assert [item["id"] for item in page["items"]] == ids
        assert all("display_name" not in item and "booking_phone_snapshot" not in item for item in page["items"])

    for limit in (100, 200):
        response = await api_client.get(listing, headers=staff, params={"keyword": "肩颈", "limit": limit})
        assert response.status_code == 200
        page = response.json()["data"]
        assert page["limit"] == limit and page["total"] == 2

    oversized = await api_client.get(listing, headers=staff, params={"limit": 201})
    assert oversized.status_code == 422
    invalid = await api_client.get(listing, headers=staff, params={"keyword": "字" * 51})
    assert invalid.status_code == 422
    forbidden = await api_client.get(listing, headers=customer, params={"keyword": "小白"})
    assert forbidden.status_code == 403


# 配置修改立即参与预览及写入，0是明确允许正常取消；到点仍统一拒绝。
async def test_configured_zero_late_threshold_and_cancel_cutoff(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    admin = headers(setup_booking, "admin", audience=AUDIENCE)
    one, _ = await reserve_v08(api_client, setup_booking, "10:00")
    two, _ = await reserve_v08(api_client, setup_booking, "11:00")
    config = {"name": "自定义取消门店", "open_time": "07:30", "close_time": "21:30", "late_cancel_threshold_minutes": 0}
    saved = await api_client.put("/api/admin/store", headers=admin, json=config)
    assert saved.json()["data"]["late_cancel_threshold_minutes"] == 0
    config.pop("late_cancel_threshold_minutes")
    assert (await api_client.put("/api/admin/store", headers=admin, json=config)).json()["data"]["late_cancel_threshold_minutes"] == 0
    booking_clock(monkeypatch, 9, 59)
    form = {"cancellation_reason": "plan_changed"}
    result = await api_client.post(f"/api/bookings/{one}/cancel", headers=owner, json=form)
    assert result.json()["data"]["is_late_cancel"] is False
    booking_clock(monkeypatch, 11)
    base = f"/api/bookings/{two}/cancel"
    assert (await api_client.get(base + "-preview", headers=owner)).json()["code"] == 500013
    assert (await api_client.post(base, headers=owner, json=form)).json()["code"] == 500013


# 事务提交失败时两边占用和改约历史一起回滚，仍可用同一编号重试。
async def test_reschedule_commit_failure_preserves_old_booking(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    admin = headers(setup_booking, "admin", audience=AUDIENCE)
    booked, _ = await reserve_v08(api_client, setup_booking, "10:00")
    base = f"/api/bookings/{booked}"
    form = {"date": DAY, "start_time": "12:00", "request_id": str(uuid4())}

    # 先执行SQL再模拟提交失败，验证回滚撤销已经发送的变化。
    async def failing_commit(db):
        await db.flush()
        raise OperationalError("COMMIT", {}, RuntimeError("isolated failure"))

    with monkeypatch.context() as isolated:
        isolated.setattr(AsyncSession, "commit", failing_commit)
        result = await api_client.post(base + "/reschedule", headers=owner, json=form)
    assert result.status_code == 503
    before = (await api_client.get(f"/api/admin/bookings/{booked}", headers=admin)).json()["data"]
    assert before["start_at"].endswith("10:00:00+08:00")
    assert [event["event_type"] for event in before["status_history"]] == ["submitted"]
    assert (await api_client.post(base + "/reschedule", headers=owner, json=form)).status_code == 200


# 到期的确切时刻恢复资格，滚动窗口仍保留旧计次，新违规才重新触发。
async def test_restriction_expiry_does_not_retrigger_by_itself(api_client, setup_booking, monkeypatch):
    owner = headers(setup_booking, "customer")
    admin = headers(setup_booking, "admin", audience=AUDIENCE)
    user_id = setup_booking[0]["customer"].id
    first, _ = await reserve_v08(api_client, setup_booking, "10:00")
    second, _ = await reserve_v08(api_client, setup_booking, "14:00")
    booking_clock(monkeypatch, 10, 45)
    assert (await api_client.post(f"/api/admin/bookings/{first}/no-show", headers=admin)).status_code == 200
    booking_clock(monkeypatch, 12, 1)
    form = {"cancellation_reason": "plan_changed", "accept_late_cancel": True, "accepted_restriction_days": 7}
    assert (await api_client.post(f"/api/bookings/{second}/cancel", headers=owner, json=form)).status_code == 200
    expiry = datetime(2026, 11, 5, 12, 1, tzinfo=booking.BOOKING_ZONE)
    future = payload(setup_booking, "14:00", date="2026-11-05")
    monkeypatch.setattr(booking, "now_in_store", lambda: expiry - timedelta(seconds=1))
    assert (await api_client.post("/api/bookings", headers=owner, json=future)).json()["code"] == 500024
    monkeypatch.setattr(booking, "now_in_store", lambda: expiry)
    restrictions = f"/api/admin/users/{user_id}/restrictions"
    result = await api_client.get(restrictions, headers=admin)
    assert result.json()["data"] == {"items": [], "booking_violation_count_in_window": 2}
    third = await api_client.post("/api/bookings", headers=owner, json=future)
    assert third.status_code == 201
    bid = third.json()["data"]["id"]
    assert (await api_client.post(f"/api/bookings/{bid}/cancel", headers=owner, json=form)).json()["data"]["triggered_booking_restriction"]

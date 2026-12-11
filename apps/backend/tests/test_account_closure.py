"""注销回归：使用虚构微信身份、隔离数据库和模拟OSS，验证清理、阻断与恢复边界。"""

from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from config import app_config
from error_codes import BusinessError, ErrorCode
from integrations import oss, wechat
from models.appointment import Appointment, AppointmentEvent
from models.booking_control import BookingRestriction, RetainedBookingRestriction
from models.media import MediaAsset, MediaUsage
from models.user import User
from security import AUDIENCE, WECHAT_AUDIENCE
from services import booking, media, retained_restrictions
from test_appointments import NOW, fixed_clock, headers, payload, setup_booking
from test_auth import add_user, user_session
from test_customer_bookings import auth

pytestmark = pytest.mark.anyio
PATH = "/api/wechat/auth/account-closure"
BODY = {"code": "isolated-closure-code", "confirm": True}


# 准备普通微信顾客和模拟换码；其他客户资料保留原隔离 fixture 默认值。
@pytest.fixture
async def closure_customer(monkeypatch, user_session):
    user = await add_user(
        user_session, username=None, password_hash=None, role="customer",
        wechat_appid=app_config.WECHAT_APP_ID, wechat_openid="isolated_closure_identity",
        wechat_unionid="isolated_closure_union", booking_phone="13800000000", display_name="注销测试",
    )
    exchanger = AsyncMock(return_value=(app_config.WECHAT_APP_ID, user.wechat_openid, user.wechat_unionid))
    monkeypatch.setattr(wechat, "exchange_code", exchanger)
    monkeypatch.setattr(app_config, "WECHAT_RESTRICTION_HMAC_KEY", "isolated-closure-key-" * 3)
    return user, exchanger


# 为未结单或历史事件准备同一账号的预约，所有私人字段使用虚构测试值。
async def old_booking(user_session, user, setup_booking, status, end, **changes):
    row = Appointment(
        user_id=user.id, service_id=setup_booking[1][45].id, service_name_snapshot="测试项",
        price_cent_snapshot=9900, booking_phone_snapshot=user.booking_phone, note="虚构个人备注",
        start_at=end - timedelta(minutes=45), end_at=end, occupied_until=end + timedelta(minutes=15),
        check_in_code="012345", request_id="a" * 36, status=status,
    )
    for field, value in changes.items():
        setattr(row, field, value)
    async with user_session() as sessions:
        db = await anext(sessions)
        db.add(row)
        await db.commit()
    return row.id


# 未来单、服务中和只差一点满七天的旧单均拦截，不提交任何清理。
@pytest.mark.parametrize(("status", "age"), [
    ("confirmed", timedelta(days=-1)), ("in_service", timedelta(minutes=-5)),
    ("confirmed", timedelta(days=7) - timedelta(seconds=1)),
])
async def test_open_bookings_block(api_client, closure_customer, setup_booking, user_session, status, age):
    user, exchange = closure_customer
    assert (await api_client.get(PATH, headers=auth(user))).status_code == 200
    item = await old_booking(user_session, user, setup_booking, status, booking.to_utc(NOW) - age)
    preview = await api_client.get(PATH, headers=auth(user))
    assert (preview.status_code, preview.json()["code"]) == (409, 200021)
    exchange.assert_not_awaited()
    result = await api_client.post(PATH, json=BODY, headers=auth(user))
    assert result.status_code == 409 and result.json()["code"] == 200021
    async with user_session() as sessions:
        db = await anext(sessions)
        assert (await db.get(User, user.id)).display_name == "注销测试"
        assert (await db.get(Appointment, item)).user_id == user.id


# 满7天释放注销拦截，清除个人字段，旧单可查看也不会进入原状态队列。
@pytest.mark.parametrize("status", ["confirmed", "in_service"])
async def test_close_old_unresolved_booking(api_client, closure_customer, setup_booking, user_session, status):
    user, exchanger = closure_customer
    end = booking.to_utc(NOW) - timedelta(days=7)
    item = await old_booking(user_session, user, setup_booking, status, end)
    preview = await api_client.get(PATH, headers=auth(user))
    assert preview.status_code == 200 and preview.json()["data"] is None
    assert preview.headers["Cache-Control"] == "no-store"
    exchanger.assert_not_awaited()
    async with user_session() as sessions:
        db = await anext(sessions)
        assert await db.get(User, user.id) is not None
        assert (await db.get(Appointment, item)).user_id == user.id
    result = await api_client.post(PATH, json=BODY, headers=auth(user))
    assert result.json() == {"code": 0, "message": "账号已注销。", "data": None}
    exchanger.assert_awaited_once_with(BODY["code"])

    detail_path = f"/api/admin/bookings/{item}"
    detail = (await api_client.get(detail_path, headers=headers(setup_booking))).json()["data"]
    assert detail["status"] == "closed_unverified"
    assert detail["user_id"] is None and detail["note"] is None and detail["booking_phone_snapshot"] is None
    assert [e["event_type"] for e in detail["status_history"]] == ["submitted"]
    assert (await api_client.post(detail_path + "/complete", headers=headers(setup_booking))).json()["code"] == 500012
    for query, total in ((status, 0), ("closed_unverified", 1)):
        page = await api_client.get("/api/admin/bookings", params={"status": query}, headers=headers(setup_booking))
        assert page.json()["data"]["total"] == total
    async with user_session() as sessions:
        db = await anext(sessions)
        saved = await db.get(Appointment, item)
        assert saved.status == status and saved.check_in_code is saved.request_id is None
        assert saved.price_cent_snapshot == 9900
        assert await db.get(User, user.id) is None


# 已取消的历史单允许注销；清除事件备注、防重UUID和本人ID，保留真实告知记录。
async def test_terminal_history_is_anonymized(api_client, closure_customer, setup_booking, user_session):
    user, _ = closure_customer
    end = booking.to_utc(NOW) + timedelta(days=1)
    item = await old_booking(user_session, user, setup_booking, "cancelled", end)
    staff = setup_booking[0]["admin"]
    async with user_session() as sessions:
        db = await anext(sessions)
        db.add_all([
            AppointmentEvent(appointment_id=item, actor_user_id=staff.id, event_type="store_cancelled",
                occurred_at=end, reason_text="门店记录了虚构隐私"),
            AppointmentEvent(appointment_id=item, actor_user_id=user.id, event_type="rescheduled",
                occurred_at=end - timedelta(minutes=1), reschedule_request_id="b" * 36,
                previous_start_at=end - timedelta(days=1), new_start_at=end - timedelta(minutes=45)),
        ])
        await db.commit()
    assert (await api_client.post(PATH, json=BODY, headers=auth(user))).status_code == 200
    auth_staff = headers(setup_booking)
    detail = (await api_client.get(f"/api/admin/bookings/{item}", headers=auth_staff)).json()["data"]
    workbench = (await api_client.get("/api/admin/workbench", headers=auth_staff)).json()["data"]
    assert detail["status"] == "cancelled" and detail["customer_notification_status"] is None
    assert workbench["pending_notification_count"] == 0
    assert "虚构隐私" not in detail["cancellation_reason"]
    async with user_session() as sessions:
        db = await anext(sessions)
        event = await db.scalar(select(AppointmentEvent).where(AppointmentEvent.event_type == "rescheduled"))
        assert event.actor_user_id is event.reschedule_request_id is None


# 真实接口重新创建账号并沿用保留限制，到期即允许新预约，然后清除已到期的摘要。
async def test_relogin_preserves_original_restriction(api_client, closure_customer, setup_booking, user_session, monkeypatch):
    user, _ = closure_customer
    now = booking.to_utc(NOW)
    booking_id = await old_booking(user_session, user, setup_booking, "no_show", now - timedelta(days=1))
    until = now + timedelta(hours=1)
    async with user_session() as sessions:
        db = await anext(sessions)
        event = AppointmentEvent(appointment_id=booking_id, event_type="no_show_marked", occurred_at=now - timedelta(days=1))
        db.add(event)
        await db.flush()
        db.add(BookingRestriction(
            user_id=user.id, source_event_id=event.id, source_type="no_show", starts_at=event.occurred_at,
            expires_at=until, violation_window_start_at=now - timedelta(days=30),
            booking_violation_count_threshold_snapshot=2,
        ))
        await db.commit()
    original = auth(user)
    assert (await api_client.post(PATH, json=BODY, headers=original)).status_code == 200
    assert (await api_client.post(PATH, json=BODY, headers=original)).json()["code"] == 200004
    login = await api_client.post("/api/wechat/auth/login", json={"code": "fresh-login-code"})
    new_auth = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    me = (await api_client.get("/api/wechat/auth/me", headers=new_auth)).json()["data"]
    assert me["id"] != user.id and me["display_name"] is me["booking_phone_masked"] is None
    assert me["booking_restricted_until"] == (NOW + timedelta(hours=1)).isoformat()
    assert (await api_client.get("/api/bookings", headers=new_auth)).json()["data"]["total"] == 0
    assert (await api_client.get("/api/wechat/auth/me", headers=original)).json()["code"] == 200004
    await api_client.put("/api/wechat/profile/booking-phone", json={"booking_phone": user.booking_phone}, headers=new_auth)
    data = payload(setup_booking)
    assert (await api_client.post("/api/bookings", headers=new_auth, json=data)).json()["code"] == 500024
    async with user_session() as sessions:
        db = await anext(sessions)
        rows = list(await db.scalars(select(RetainedBookingRestriction)))
        assert len(rows) == 1 and len(rows[0].wechat_identity_hmac) == 32 and rows[0].expires_at == until
        assert await db.scalar(select(BookingRestriction.id)) is None
        assert await retained_restrictions.purge_expired(db, until - timedelta(seconds=1)) == 0
    monkeypatch.setattr(booking, "now_in_store", lambda: NOW + timedelta(hours=1))
    assert (await api_client.post("/api/bookings", headers=new_auth, json=data)).status_code == 201
    async with user_session() as sessions:
        db = await anext(sessions)
        assert await retained_restrictions.purge_expired(db, until) == 1


# 后台JWT、微信身份不一致或运营身份时均拒绝，不让旧资料消失。
async def test_closure_checks_both_identity_and_role(api_client, closure_customer, setup_booking):
    user, exchanger = closure_customer
    wrong_audience = await api_client.post(PATH, json=BODY, headers=auth(user, AUDIENCE))
    assert wrong_audience.status_code == 401
    exchanger.return_value = (app_config.WECHAT_APP_ID, "another_identity", None)
    different = await api_client.post(PATH, json=BODY, headers=auth(user))
    assert different.status_code == 403 and different.json()["code"] == 200022
    staff = setup_booking[0]["operator"]
    preview = await api_client.get(PATH, headers=auth(staff))
    assert (preview.status_code, preview.json()["code"]) == (403, 200020)
    exchanger.return_value = (staff.wechat_appid, staff.wechat_openid, None)
    denied = await api_client.post(PATH, json=BODY, headers=auth(staff))
    assert denied.status_code == 403 and denied.json()["code"] == 200020


# 参数错误不消费临时码，响应不回显敏感凭证。
@pytest.mark.parametrize("confirmation", [False, "true", 1, None])
async def test_closure_requires_json_true(api_client, closure_customer, confirmation):
    user, exchange = closure_customer
    result = await api_client.post(PATH, json={**BODY, "confirm": confirmation}, headers=auth(user))
    assert result.status_code == 422 and result.json()["code"] == 100001
    assert result.json()["data"]["errors"][0]["loc"] == ["body", "confirm"]
    assert BODY["code"] not in result.text
    exchange.assert_not_awaited()


# 保存失败时账号和预约一起回滚，旧会话仍可继续读取原资料。
async def test_closure_database_rollback(api_client, closure_customer, setup_booking, user_session, monkeypatch):
    user, _ = closure_customer
    item = await old_booking(user_session, user, setup_booking, "completed", booking.to_utc(NOW))
    with monkeypatch.context() as patch:
        patch.setattr(AsyncSession, "commit", AsyncMock(side_effect=OperationalError("commit", {}, Exception())))
        result = await api_client.post(PATH, json=BODY, headers=auth(user))
        assert result.status_code == 503
    assert (await api_client.get("/api/wechat/auth/me", headers=auth(user))).status_code == 200
    async with user_session() as sessions:
        assert (await (await anext(sessions)).get(Appointment, item)).user_id == user.id


# OSS失败保持待清理状态；头像已解绑并且已注销，重新执行原清理逻辑可完成物理删除。
async def test_failed_avatar_cleanup_is_retried(api_client, closure_customer, user_session, monkeypatch):
    user, _ = closure_customer
    now = booking.to_utc(NOW)
    async with user_session() as sessions:
        db = await anext(sessions)
        asset = MediaAsset(
            bucket_name="isolated-bucket", object_key=f"avatars/{'c' * 32}.png",
            uploaded_by_user_id=user.id, upload_purpose="avatar", mime_type="image/png",
            byte_size=50, width_px=2, height_px=2, file_status="ready", created_at=now,
        )
        db.add(asset)
        await db.flush()
        db.add(MediaUsage(media_id=asset.id, user_id=user.id, usage_location="avatar", group_sort_order=0))
        await db.commit()
    deleter = AsyncMock(side_effect=BusinessError(ErrorCode.OSS_UNAVAILABLE))
    monkeypatch.setattr(oss, "delete_object", deleter)
    assert (await api_client.post(PATH, json=BODY, headers=auth(user))).status_code == 200
    deleter.assert_awaited_once()
    async with user_session() as sessions:
        db = await anext(sessions)
        assert await db.scalar(select(MediaUsage.id)) is None
        stored = await db.get(MediaAsset, asset.id)
        assert stored.file_status == "deleting" and stored.uploaded_by_user_id is None
        bind = db.bind
    deleter.side_effect = None
    assert await media.delete_registered(bind, asset.id)


# 缺密钥但还存在有效摘要时拒绝放行，防止配置错误绕过原限制。
async def test_missing_digest_key_fails_closed(api_client, closure_customer, setup_booking, user_session, monkeypatch):
    user, _ = closure_customer
    now = booking.to_utc(NOW)
    async with user_session() as sessions:
        db = await anext(sessions)
        await retained_restrictions.retain(db, user.wechat_appid, user.wechat_openid, now + timedelta(days=1))
        await db.commit()
    monkeypatch.setattr(app_config, "WECHAT_RESTRICTION_HMAC_KEY", "")
    request = await api_client.post("/api/bookings", headers=auth(user), json=payload(setup_booking))
    assert request.status_code == 500 and request.json()["code"] == 900099

"""顾客预约回归：隔离数据库验证微信接入、改号快照、防重、本人归属及隐私，不请求真实微信。"""

from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from config import app_config
from crud import appointment as appointment_crud, user as user_crud
from integrations import wechat
from models.appointment import Appointment
from models.user import User
from security import AUDIENCE, WECHAT_AUDIENCE, create_access_token
from test_appointments import fixed_clock, payload, setup_booking
from test_auth import user_session


pytestmark = pytest.mark.anyio
APP_ID = "wx_customer_booking_isolated"
PHONE_A = "13800000000"  # 虚构号码，仅写入隔离测试库。
PHONE_B = "13900000000"


# 注入虚构小程序配置：不读取真实.env，不向微信发送请求。
@pytest.fixture(autouse=True)
def wechat_config(monkeypatch):
    monkeypatch.setattr(app_config, "WECHAT_APP_ID", APP_ID)


# 准备两个没有密码凭据的微信顾客：共用隔离门店和项目。
@pytest.fixture
async def customers(setup_booking, user_session):
    async with user_session() as sessions:
        db = await anext(sessions)
        users = [User(wechat_appid=APP_ID, wechat_openid="isolated_customer_" + str(i)) for i in range(2)]
        db.add_all(users)
        await db.commit()
        return users


# 生成指定用途凭据：角色与账号状态仍由真实后端依赖读取，不绕过鉴权。
def auth(user, audience=WECHAT_AUDIENCE):
    return {"Authorization": "Bearer " + create_access_token(user.id, user.token_version, audience=audience)}


# 在隔离数据库读取原始预约：核对快照确实保存，响应脱敏并未改变数据库内容。
async def saved_bookings(user_session):
    async with user_session() as sessions:
        db = await anext(sessions)
        return list(await db.scalars(select(Appointment).order_by(Appointment.id)))


# 完整链路：真实路由登录、手填号码、选时间、预约及本人列表/详情；只有外部微信被模拟。
async def test_customer_booking_flow(api_client, customers, setup_booking, user_session, monkeypatch, security_logs):
    customer = customers[0]
    monkeypatch.setattr(wechat, "exchange_code", AsyncMock(return_value=(APP_ID, customer.wechat_openid, None)))
    login = await api_client.post("/api/wechat/auth/login", json={"code": "isolated-login-code"})
    assert login.status_code == 200
    token = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    me = await api_client.get("/api/wechat/auth/me", headers=token)
    assert me.json()["data"]["booking_phone_masked"] is None
    data = payload(setup_booking, note="  家人到店，使用本账号联系电话  ")
    missing = await api_client.post("/api/bookings", headers=token, json=data)
    assert missing.status_code == 422 and missing.json()["code"] == 500010
    phone = await api_client.put("/api/wechat/profile/booking-phone", headers=token, json={"booking_phone": PHONE_A})
    assert phone.json()["data"] == {"booking_phone_masked": "138****0000"}
    assert (await api_client.get("/api/wechat/auth/me", headers=token)).json()["data"]["booking_phone_masked"] == "138****0000"
    slots = await api_client.get(f"/api/services/{data['service_id']}/time-slots", params={"date": data["date"]})
    assert slots.status_code == 200 and any(s["start_time"] == "10:00" and s["available"] for s in slots.json()["data"]["slots"])
    created = await api_client.post("/api/bookings", headers=token, json=data)
    assert created.status_code == 201
    result = created.json()["data"]
    assert result["user_id"] == customer.id and result["status"] == "confirmed"
    assert result["note"] == data["note"].strip()
    assert result["booking_phone_snapshot_masked"] == "138****0000"
    mine = (await api_client.get("/api/bookings", headers=token)).json()["data"]
    assert mine == {"items": [{**result, "service_cover": None}], "total": 1, "offset": 0, "limit": 20}
    detail = await api_client.get(f"/api/bookings/{result['id']}", headers=token)
    owner_data = detail.json()["data"]
    check_in_code = owner_data.pop("check_in_code")
    assert len(check_in_code) == 6 and check_in_code.isascii() and check_in_code.isdigit()
    assert owner_data == {
        **result, "cancelled_by_store": False, "cancellation_reason": None, "is_late_cancel": None,
        "triggered_booking_restriction": False,
        "previous_start_at": None, "no_show_marked_at": None,
    }
    records = await saved_bookings(user_session)
    assert records[0].booking_phone_snapshot == PHONE_A and records[0].note == data["note"].strip()
    output = phone.text + me.text + created.text + detail.text + (security_logs / "security.log").read_text(encoding="utf-8")
    for private in (PHONE_A, customer.wechat_openid, "password_hash", "booking_phone_snapshot\""):
        assert private not in output
    log = (security_logs / "security.log").read_text(encoding="utf-8")
    assert data["note"].strip() not in log and data["request_id"] not in log


# 号码格式及白名单：错误响应不能回显整份请求或完整号码，不接受指定另一个账号。
@pytest.mark.parametrize("body", [{}, {"booking_phone": None}, {"booking_phone": 13800000000},
    {"booking_phone": ""}, {"booking_phone": "123"}, {"booking_phone": "23800000000"},
    {"booking_phone": PHONE_A, "user_id": 123}, {"booking_phone": PHONE_A, "role": "admin"}])
async def test_phone_validation_is_safe(api_client, customers, user_session, body):
    response = await api_client.put("/api/wechat/profile/booking-phone", headers=auth(customers[0]), json=body)
    assert response.status_code == 422 and response.json()["code"] == 100001
    assert "input" not in response.text and "ctx" not in response.text and PHONE_A not in response.text
    async with user_session() as sessions:
        assert (await (await anext(sessions)).get(User, customers[0].id)).booking_phone is None


# 改号与重试：原预约及原编号重试保留旧快照，只有新请求读取新号码；不撤销现有JWT。
async def test_phone_change_preserves_history_and_replay(api_client, customers, setup_booking, user_session):
    token = auth(customers[0])
    for _ in range(2):
        assert (await api_client.put("/api/wechat/profile/booking-phone", headers=token, json={"booking_phone": PHONE_A})).status_code == 200
    data = payload(setup_booking)
    first = await api_client.post("/api/bookings", headers=token, json=data)
    assert first.status_code == 201
    changed = await api_client.put("/api/wechat/profile/booking-phone", headers=token, json={"booking_phone": PHONE_B})
    assert changed.status_code == 200
    replay = await api_client.post("/api/bookings", headers=token, json=data)
    assert replay.json() == first.json()
    second = await api_client.post("/api/bookings", headers=token, json=payload(setup_booking, "12:00"))
    assert second.status_code == 201 and second.json()["data"]["booking_phone_snapshot_masked"] == "139****0000"
    records = await saved_bookings(user_session)
    assert [b.booking_phone_snapshot for b in records] == [PHONE_A, PHONE_B]
    async with user_session() as sessions:
        current = await (await anext(sessions)).get(User, customers[0].id)
        assert current.booking_phone == PHONE_B and current.token_version == 0


# 编号按账号隔离，手机号不唯一：两个人可以使用相同号码和UUID，但只能看到自己的记录。
async def test_ownership_and_request_id_scope(api_client, customers, setup_booking):
    data = payload(setup_booking)
    ids = []
    for customer in customers:
        assert (await api_client.put("/api/wechat/profile/booking-phone", headers=auth(customer), json={"booking_phone": PHONE_A})).status_code == 200
        created = await api_client.post("/api/bookings", headers=auth(customer), json=data)
        assert created.status_code == 201
        ids.append(created.json()["data"]["id"])
    assert ids[0] != ids[1]
    for index, customer in enumerate(customers):
        mine = (await api_client.get("/api/bookings", headers=auth(customer))).json()["data"]
        assert mine["total"] == 1 and [r["id"] for r in mine["items"]] == [ids[index]]
        other = await api_client.get(f"/api/bookings/{ids[1-index]}", headers=auth(customer))
        missing = await api_client.get("/api/bookings/2147483647", headers=auth(customer))
        assert other.status_code == missing.status_code == 404
        assert other.json() == missing.json() == {"code": 500011, "message": "未找到这笔预约。", "data": None}


# 相同编号只允许相同业务内容；备注规范化后比较，不能用重试更新原备注。
async def test_notes_and_retries(api_client, customers, setup_booking):
    token = auth(customers[0])
    await api_client.put("/api/wechat/profile/booking-phone", headers=token, json={"booking_phone": PHONE_A})
    data = payload(setup_booking, note=" ")
    first = await api_client.post("/api/bookings", headers=token, json=data)
    assert first.status_code == 201 and first.json()["data"]["note"] is None
    for note in (None, "", "   "):
        assert (await api_client.post("/api/bookings", headers=token, json={**data, "note": note})).json() == first.json()
    changed = await api_client.post("/api/bookings", headers=token, json={**data, "note": "另一条备注"})
    assert changed.status_code == 409 and changed.json()["code"] == 500009
    too_long = await api_client.post("/api/bookings", headers=token, json={**data, "note": "私" * 501})
    assert too_long.status_code == 422 and "私" * 501 not in too_long.text
    injected = await api_client.post("/api/bookings", headers=token, json={**data, "booking_phone": PHONE_B})
    assert injected.status_code == 422 and PHONE_B not in injected.text


# 微信统一角色不等于后台准入：顾客、运营及管理员均可预约，后台JWT仍检查角色和临时密码。
@pytest.mark.parametrize("role", ["customer", "operator", "admin"])
async def test_wechat_roles_do_not_open_management(api_client, customers, setup_booking, user_session, role):
    async with user_session() as sessions:
        db = await anext(sessions)
        user = await db.get(User, customers[0].id)
        user.role, user.must_change_password, user.booking_phone = role, True, PHONE_A
        await db.commit()
    customer = customers[0]
    response = await api_client.post("/api/bookings", headers=auth(customer), json=payload(setup_booking))
    assert response.status_code == 201
    assert (await api_client.get("/api/admin/store", headers=auth(customer))).status_code == 401
    assert (await api_client.get("/api/bookings", headers=auth(customer, AUDIENCE))).status_code == 401
    assert (await api_client.put("/api/wechat/profile/booking-phone", headers=auth(customer, AUDIENCE), json={"booking_phone": PHONE_A})).status_code == 401


# 等待账号锁期间身份可能变化；创建和改号都要锁后拒绝旧状态，并且不留下半笔数据。
@pytest.mark.parametrize("field,value,error", [("token_version", 1, 200003), ("is_active", False, 200004),
    ("wechat_openid", None, 200002), ("wechat_appid", "wx_other_application", 200002)])
@pytest.mark.parametrize("operation", ["create", "phone"])
async def test_state_rechecked_after_lock(api_client, customers, setup_booking, user_session, monkeypatch, field, value, error, operation):
    original = user_crud.lock_users

    # 模拟路由查完身份后，等锁读取到的新账号状态；不是用SQLite模拟真实并发锁。
    async def changed_state(db, ids):
        users = await original(db, ids)
        setattr(users[customers[0].id], field, value)
        return users

    monkeypatch.setattr(user_crud, "lock_users", changed_state)
    if operation == "create":
        response = await api_client.post("/api/bookings", headers=auth(customers[0]), json=payload(setup_booking))
    else:
        response = await api_client.put("/api/wechat/profile/booking-phone", headers=auth(customers[0]), json={"booking_phone": PHONE_A})
    assert response.status_code == 401 and response.json()["code"] == error
    assert await saved_bookings(user_session) == []


# 失败回滚：实际INSERT后模拟数据库异常，预约不能留下，后续重试可正常创建。
async def test_insert_failure_rolls_back(api_client, customers, setup_booking, user_session, monkeypatch):
    token = auth(customers[0])
    await api_client.put("/api/wechat/profile/booking-phone", headers=token, json={"booking_phone": PHONE_A})
    original = appointment_crud.insert_appointment

    # 先执行真实flush，再制造错误，验证回滚覆盖已执行的写入。
    async def failed_insert(db, appointment):
        await original(db, appointment)
        raise SQLAlchemyError("isolated failure must not expose phone or note")

    monkeypatch.setattr(appointment_crud, "insert_appointment", failed_insert)
    data = payload(setup_booking, note="测试回滚备注")
    response = await api_client.post("/api/bookings", headers=token, json=data)
    assert response.status_code == 503 and response.json()["code"] == 900002
    assert await saved_bookings(user_session) == []
    monkeypatch.setattr(appointment_crud, "insert_appointment", original)
    assert (await api_client.post("/api/bookings", headers=token, json=data)).status_code == 201


# 改号提交失败不能覆盖原号码，也不能使旧预约快照发生变化。
async def test_phone_commit_failure_rolls_back(api_client, customers, user_session, monkeypatch):
    token = auth(customers[0])
    await api_client.put("/api/wechat/profile/booking-phone", headers=token, json={"booking_phone": PHONE_A})
    original = AsyncSession.commit
    monkeypatch.setattr(AsyncSession, "commit", AsyncMock(side_effect=SQLAlchemyError("isolated commit failure")))
    response = await api_client.put("/api/wechat/profile/booking-phone", headers=token, json={"booking_phone": PHONE_B})
    assert response.status_code == 503
    monkeypatch.setattr(AsyncSession, "commit", original)
    async with user_session() as sessions:
        assert (await (await anext(sessions)).get(User, customers[0].id)).booking_phone == PHONE_A


# 验证同组本人预约和微信资料在OpenAPI中都使用微信令牌。
async def test_customer_routes_keep_wechat_security_in_openapi(api_client):
    schema = (await api_client.get("/openapi.json")).json()
    booking_paths = [
        ("/api/bookings", "post"), ("/api/bookings", "get"), ("/api/bookings/{booking_id}", "get"),
        ("/api/bookings/{booking_id}/cancel-preview", "get"), ("/api/bookings/{booking_id}/cancel", "post"),
        ("/api/bookings/{booking_id}/time-slots", "get"), ("/api/bookings/{booking_id}/reschedule", "post"),
    ]
    for path, method in booking_paths:
        operation = schema["paths"][path][method]
        assert operation["security"] == [{"WeChatBearer": []}]
        assert operation["tags"] == ["本人预约（微信顾客）"]
    assert schema["paths"]["/api/wechat/profile/booking-phone"]["put"]["security"] == [{"WeChatBearer": []}]


# 个人数据清理演练：在隔离库手工匿名化新字段并撤销身份，证明可清空；不冒充已实现正式注销接口。
async def test_personal_data_cleanup(api_client, customers, setup_booking, user_session):
    customer = customers[0]
    token = auth(customer)
    await api_client.put("/api/wechat/profile/booking-phone", headers=token, json={"booking_phone": PHONE_A})
    created = await api_client.post("/api/bookings", headers=token, json=payload(setup_booking, note="需要清理的可识别备注"))
    booking_id = created.json()["data"]["id"]
    async with user_session() as sessions:
        db = await anext(sessions)
        user = await db.get(User, customer.id)
        user.booking_phone = user.wechat_appid = user.wechat_openid = user.wechat_unionid = None
        user.token_version += 1
        record = await db.get(Appointment, booking_id)
        record.booking_phone_snapshot = record.note = None
        await db.commit()
    assert (await api_client.get("/api/bookings", headers=token)).json()["code"] == 200003
    async with user_session() as sessions:
        db = await anext(sessions)
        assert await db.scalar(select(func.count()).select_from(Appointment)) == 1
        record = await db.get(Appointment, booking_id)
        assert record.booking_phone_snapshot is None and record.note is None
        assert record.service_name_snapshot and record.price_cent_snapshot == 9900


# 就绪联动：旧库若漏加联系电话列，/ready必须失败，不能等到用户预约才发现结构缺失。
async def test_ready_rejects_missing_phone_column(api_client, user_session):
    async with user_session() as sessions:
        db = await anext(sessions)
        await db.execute(text("ALTER TABLE users DROP COLUMN booking_phone"))
        await db.commit()
    response = await api_client.get("/ready")
    assert response.status_code == 503
    assert "ALTER TABLE" not in response.text and "SELECT" not in response.text

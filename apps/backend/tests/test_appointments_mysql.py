"""MySQL并发验收：仅显式启用的空白test_库，验证预约行锁、防重、项目唯一及删除保护。"""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, time, timedelta
import os
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from config import app_config
from crud import appointment as crud
from crud import service as service_crud, user as user_crud
from db.connection import database_url, get_db
from main import app
from integrations import wechat
from models.appointment import Appointment, AppointmentEvent
from models.booking_control import BookingRestriction
from models.category import ServiceCategory
from models.service import ServiceItem
from models.store import StoreProfile
from models.user import User
from security import WECHAT_AUDIENCE, create_access_token, decode_access_token
from services import booking


pytestmark = [pytest.mark.anyio, pytest.mark.skipif(os.getenv("TEST_MYSQL") != "1", reason="需显式启用独立MySQL测试库")]


# 使用真实独立连接：每个并发请求有自己的事务，不共享SQLite或外层保存点。
@pytest.fixture
async def mysql_booking(monkeypatch):
    if database_url is None or not database_url.database.startswith("test_"):
        pytest.fail("并发验收必须配置已建表的独立test_数据库，不允许连接业务库。")
    engine = create_async_engine(database_url, pool_size=25, max_overflow=5, isolation_level="REPEATABLE READ", hide_parameters=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(app_config, "JWT_SECRET_KEY", "isolated-mysql-booking-test-key-" * 3)
    monkeypatch.setattr(app_config, "WECHAT_APP_ID", "wx_mysql_booking_isolated")
    monkeypatch.setattr(booking, "now_in_store", lambda: datetime(2026, 10, 28, 6, tzinfo=booking.BOOKING_ZONE))
    user_id = service_id = category_id = None

    # 并发请求使用的会话依赖：请求结束释放连接，失败事务由服务层和会话关闭回滚。
    async def isolated_db():
        async with factory() as db:
            yield db

    try:
        async with factory() as db:
            if await db.scalar(select(StoreProfile.id).limit(1)) is not None:
                pytest.fail("MySQL并发验收需要空白test_库，不覆盖已有门店资料。")
            store = StoreProfile(id=1, name="并发测试门店", introduction="", address="", phone="", open_time=time(7, 30), close_time=time(21, 30))
            user = User(
                username="mysql_booking_test", role="admin", is_active=True,
                wechat_appid=app_config.WECHAT_APP_ID, wechat_openid="mysql_booking_test",
                booking_phone="13800000000",
            )
            category = ServiceCategory(name="并发测试分类", business_type="wellness")
            db.add(category)
            await db.flush()
            category_id = category.id
            service = ServiceItem(name="并发测试项目", business_type="wellness", category_id=category_id, description="", price_cent=9900, duration_minutes=45, published=True)
            db.add_all([store, user, service])
            await db.commit()
            user_id, service_id = user.id, service.id
        app.dependency_overrides[get_db] = isolated_db
        auth = {"Authorization": f"Bearer {create_access_token(user_id)}"}
        transport = ASGITransport(app=app, client=("127.0.0.1", 50000))
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            yield client, factory, service_id, user_id, auth
    finally:
        app.dependency_overrides.pop(get_db, None)
        if user_id is not None:
            # 只清理本夹具创建的记录，按外键顺序删除，不清空用户或其他测试数据。
            async with factory() as db:
                await db.execute(delete(BookingRestriction).where(BookingRestriction.user_id == user_id))
                await db.execute(delete(AppointmentEvent).where(AppointmentEvent.appointment_id.in_(
                    select(Appointment.id).where(Appointment.user_id == user_id),
                )))
                await db.execute(delete(Appointment).where(Appointment.user_id == user_id))
                await db.execute(delete(ServiceItem).where(ServiceItem.id == service_id))
                await db.execute(delete(ServiceCategory).where(ServiceCategory.id == category_id))
                await db.execute(delete(User).where(User.id == user_id))
                await db.execute(delete(StoreProfile).where(StoreProfile.id == 1))
                await db.commit()
        await engine.dispose()


# 生成隔离微信凭证：本人预约按微信用途鉴权，账号仍是夹具中的虚构账号。
def booking_auth(user_id):
    return {"Authorization": "Bearer " + create_access_token(user_id, audience=WECHAT_AUDIENCE)}


# 让所有请求先完成JWT查询并等待门店锁，确保测试覆盖MySQL重复读旧快照场景。
async def submit_behind_gate(mysql_booking, monkeypatch, request_ids):
    client, factory, service_id, user_id, auth = mysql_booking
    original = crud.get_store
    arrived = 0
    ready = asyncio.Event()

    # 记录请求到达锁入口：只用于测试同步，不替换数据库真实FOR UPDATE。
    async def counted_store(db, *, for_update=False):
        nonlocal arrived
        if for_update:
            arrived += 1
            if arrived == len(request_ids):
                ready.set()
        return await original(db, for_update=for_update)

    monkeypatch.setattr(crud, "get_store", counted_store)
    tasks = []
    try:
        async with factory() as gate:
            await gate.execute(select(StoreProfile.id).where(StoreProfile.id == 1).with_for_update())
            for request_id in request_ids:
                data = {"service_id": service_id, "date": "2026-10-29", "start_time": "10:00", "request_id": request_id}
                tasks.append(asyncio.create_task(client.post("/api/bookings", json=data, headers=booking_auth(user_id))))
            await asyncio.wait_for(ready.wait(), timeout=15)
            await gate.commit()
        return await asyncio.wait_for(asyncio.gather(*tasks), timeout=30)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


# 20个独立提交抢同一空时段：真实MySQL行锁下只能保存2笔，其余409，不受旧快照影响。
async def test_mysql_twenty_requests_do_not_overbook(mysql_booking, monkeypatch):
    responses = await submit_behind_gate(mysql_booking, monkeypatch, [str(uuid4()) for number in range(20)])
    codes = [response.status_code for response in responses]
    assert codes.count(201) == 2 and codes.count(409) == 18, codes
    async with mysql_booking[1]() as db:
        assert await db.scalar(select(func.count()).select_from(Appointment)) == 2
        assert (await db.scalar(select(StoreProfile.name).where(StoreProfile.id == 1))) == "并发测试门店"


# 20次重试使用同一编号：所有请求拿到同一预约，数据库只有一行。
async def test_mysql_concurrent_retries_create_one(mysql_booking, monkeypatch):
    responses = await submit_behind_gate(mysql_booking, monkeypatch, [str(uuid4())] * 20)
    assert all(response.status_code == 201 for response in responses)
    assert len({response.json()["data"]["id"] for response in responses}) == 1
    async with mysql_booking[1]() as db:
        assert await db.scalar(select(func.count()).select_from(Appointment)) == 1


# 验证SQL导入后的唯一键与外键：不能绕过防重，删除关联账号不会静默级联清除预约。
async def test_mysql_constraints_preserve_appointments(mysql_booking):
    client, factory, service_id, user_id, auth = mysql_booking
    data = {"service_id": service_id, "date": "2026-10-29", "start_time": "10:00", "request_id": str(uuid4())}
    assert (await client.post("/api/bookings", json=data, headers=booking_auth(user_id))).status_code == 201
    async with factory() as db:
        with pytest.raises(IntegrityError):
            await db.execute(delete(User).where(User.id == user_id))
        await db.rollback()
        assert await db.scalar(select(func.count()).select_from(Appointment)) == 1
        with pytest.raises(IntegrityError):
            await db.execute(text(
                "INSERT INTO appointments (user_id,service_id,service_name_snapshot,price_cent_snapshot,"
                "start_at,end_at,occupied_until,status,request_id,created_at,check_in_code) "
                "SELECT user_id,service_id,service_name_snapshot,price_cent_snapshot,start_at,end_at,"
                "occupied_until,status,request_id,created_at,IF(check_in_code='123456','654321','123456') FROM appointments LIMIT 1"
            ))
        await db.rollback()


# 创建第二个后台身份：避免同一用户行锁掩盖需要验证的项目唯一键/项目行锁竞态。
@asynccontextmanager
async def other_staff(factory):
    async with factory() as db:
        staff = User(username="mysql_staff_" + uuid4().hex[:16], role="admin", is_active=True)
        db.add(staff)
        await db.commit()
        staff_id = staff.id
        headers = {"Authorization": "Bearer " + create_access_token(staff_id)}
    try:
        yield headers
    finally:
        async with factory() as db:
            await db.execute(delete(User).where(User.id == staff_id))
            await db.commit()


# 两个请求都先查到名称不存在，再同时插入：唯一约束必须只允许一个成功。
async def test_mysql_concurrent_service_names(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, auth = mysql_booking
    async with other_staff(factory) as other_auth:
        name = "并发新建_" + uuid4().hex
        category_id = (await client.get(f"/api/admin/services/{service_id}", headers=auth)).json()["data"]["category_id"]
        data = {"name": name, "business_type": "wellness", "category_id": category_id, "price_cent": 9900, "duration_minutes": 45}
        checked = 0
        ready = asyncio.Event()
        original = service_crud.check_service_name

        # 在真实查重之后同步两个请求，明确覆盖“都查不到但同时写入”的窗口。
        async def checked_together(db, data, exclude_id=None):
            nonlocal checked
            await original(db, data, exclude_id)
            checked += 1
            if checked == 2:
                ready.set()
            await asyncio.wait_for(ready.wait(), timeout=10)

        monkeypatch.setattr(service_crud, "check_service_name", checked_together)
        try:
            responses = await asyncio.wait_for(asyncio.gather(
                client.post("/api/admin/services", json=data, headers=auth),
                client.post("/api/admin/services", json=data, headers=other_auth),
            ), timeout=15)
            assert sorted(response.status_code for response in responses) == [201, 409]
            assert next(response for response in responses if response.status_code == 409).json()["code"] == 400002
            async with factory() as db:
                assert await db.scalar(select(func.count()).select_from(ServiceItem).where(ServiceItem.name == name)) == 1
            # MySQL名称比较沿用当前排序规则，英文大小写变化也不能绕过唯一约束。
            monkeypatch.setattr(service_crud, "check_service_name", original)
            assert (await client.post("/api/admin/services", json={**data, "name": name.upper()}, headers=auth)).status_code == 409
        finally:
            async with factory() as db:
                await db.execute(delete(ServiceItem).where(ServiceItem.name == name))
                await db.commit()

# 两个不同项目同时改为同一个名称：一个成功，一个409，失败的修改必须回滚。
async def test_mysql_concurrent_service_rename(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, auth = mysql_booking
    async with other_staff(factory) as other_auth:
        original_name = "待改名_" + uuid4().hex
        target = "同一新名称_" + uuid4().hex
        category_id = (await client.get(f"/api/admin/services/{service_id}", headers=auth)).json()["data"]["category_id"]
        data = {"name": original_name, "business_type": "wellness", "category_id": category_id, "price_cent": 9900, "duration_minutes": 45}
        other_id = (await client.post("/api/admin/services", json=data, headers=auth)).json()["data"]["id"]
        original = service_crud.check_service_name
        ready = asyncio.Event()
        checked = 0

        # 等两个编辑都通过前置查重后再继续，验证最终提交仍由数据库裁决。
        async def checked_together(db, data, exclude_id=None):
            nonlocal checked
            await original(db, data, exclude_id)
            checked += 1
            if checked == 2:
                ready.set()
            await asyncio.wait_for(ready.wait(), timeout=10)

        monkeypatch.setattr(service_crud, "check_service_name", checked_together)
        try:
            data["name"] = target
            responses = await asyncio.wait_for(asyncio.gather(
                client.put(f"/api/admin/services/{service_id}", json=data, headers=auth),
                client.put(f"/api/admin/services/{other_id}", json=data, headers=other_auth),
            ), timeout=15)
            assert sorted(response.status_code for response in responses) == [200, 409]
            async with factory() as db:
                assert await db.scalar(select(func.count()).select_from(ServiceItem).where(ServiceItem.name == target)) == 1
                assert await db.scalar(select(func.count()).select_from(ServiceItem).where(ServiceItem.id.in_([service_id, other_id]))) == 2
        finally:
            async with factory() as db:
                await db.execute(delete(ServiceItem).where(ServiceItem.id == other_id))
                await db.commit()

# 删除已通过前置查询但尚未拿到行锁时，新预约先提交：外键必须阻止删除，快照不丢失。
async def test_mysql_booking_wins_delete_race(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, auth = mysql_booking
    async with other_staff(factory) as other_auth:
        deleting = asyncio.Event()
        original = AsyncSession.execute

        # 标记DELETE已进入真实执行入口，不替换数据库锁与外键检查。
        async def observed_execute(db, statement, *args, **kwargs):
            if ((getattr(statement, "is_delete", False) and statement.table.name == "service_item")
                    or (getattr(statement, "is_select", False) and getattr(statement, "_for_update_arg", None) is not None
                        and "service_item" in str(statement))):
                deleting.set()
            return await original(db, statement, *args, **kwargs)

        monkeypatch.setattr(AsyncSession, "execute", observed_execute)
        task = None
        try:
            async with factory() as gate:
                await gate.execute(select(ServiceItem.id).where(ServiceItem.id == service_id).with_for_update())
                task = asyncio.create_task(client.delete(f"/api/admin/services/{service_id}", headers=other_auth))
                await asyncio.wait_for(deleting.wait(), timeout=10)
                start = datetime(2026, 10, 29, 2)
                gate.add(Appointment(user_id=user_id, service_id=service_id, service_name_snapshot="并发测试项目", price_cent_snapshot=9900,
                                     start_at=start, end_at=start + timedelta(minutes=45), occupied_until=start + timedelta(hours=1),
                                     request_id=str(uuid4()), check_in_code="123456"))
                await gate.commit()
            response = await asyncio.wait_for(task, timeout=10)
            assert response.status_code == 409 and "下架" in response.json()["message"]
            assert len((await client.get("/api/bookings", headers=booking_auth(user_id))).json()["data"]["items"]) == 1
            assert (await client.get(f"/api/services/{service_id}")).status_code == 200
        finally:
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

# DELETE已经持有行锁时再提交预约：删除成功后，等待中的预约应404且不写入记录。
async def test_mysql_delete_wins_booking_race(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, auth = mysql_booking
    async with other_staff(factory) as other_auth:
        deleted = asyncio.Event()
        booking_waits = asyncio.Event()
        finish_delete = asyncio.Event()
        original_execute = AsyncSession.execute
        original_service = crud.get_service

        # 暂停在DELETE完成但尚未提交的位置，保留真实行锁供另一个请求等待。
        async def paused_delete(db, statement, *args, **kwargs):
            result = await original_execute(db, statement, *args, **kwargs)
            if getattr(statement, "is_delete", False) and statement.table.name == "service_item":
                deleted.set()
                await asyncio.wait_for(finish_delete.wait(), timeout=10)
            return result

        # 记录预约已到达项目锁入口，随后仍执行原有FOR UPDATE和不存在检查。
        async def observed_service(db, service_id, *, for_update=False):
            if for_update:
                booking_waits.set()
            return await original_service(db, service_id, for_update=for_update)

        monkeypatch.setattr(AsyncSession, "execute", paused_delete)
        monkeypatch.setattr(crud, "get_service", observed_service)
        tasks = []
        try:
            tasks.append(asyncio.create_task(client.delete(f"/api/admin/services/{service_id}", headers=other_auth)))
            await asyncio.wait_for(deleted.wait(), timeout=10)
            data = {"service_id": service_id, "date": "2026-10-29", "start_time": "10:00", "request_id": str(uuid4())}
            tasks.append(asyncio.create_task(client.post("/api/bookings", json=data, headers=booking_auth(user_id))))
            await asyncio.wait_for(booking_waits.wait(), timeout=10)
            finish_delete.set()
            responses = await asyncio.wait_for(asyncio.gather(*tasks), timeout=15)
            assert [response.status_code for response in responses] == [200, 404]
            assert (await client.get("/api/bookings", headers=booking_auth(user_id))).json()["data"]["items"] == []
        finally:
            finish_delete.set()
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

# 并发建立同名分类由唯一键裁决，不必再为分类名称新增业务锁。
async def test_mysql_concurrent_category_names(mysql_booking):
    client, factory, service_id, user_id, auth = mysql_booking
    name = "并发分类_" + uuid4().hex[:16]
    path = "/api/admin/services/categories"
    try:
        data = {"name": name, "business_type": "wellness"}
        responses = await asyncio.gather(client.post(path, json=data, headers=auth), client.post(path, json=data, headers=auth))
        assert sorted(response.status_code for response in responses) == [201, 409]
        async with factory() as db:
            assert await db.scalar(select(func.count()).select_from(ServiceCategory).where(ServiceCategory.name == name)) == 1
    finally:
        async with factory() as db:
            await db.execute(delete(ServiceCategory).where(ServiceCategory.name == name))
            await db.commit()


# 等待门店锁期间提前量改为两天，预约拿到锁后必须读取新值，不能沿用请求开始时的旧规则。
async def test_mysql_waiting_booking_reads_current_advance(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, auth = mysql_booking
    original = crud.get_store
    waiting = asyncio.Event()

    # 只标记锁请求已开始，随后仍执行真实MySQL FOR UPDATE。
    async def observed_store(db, *, for_update=False):
        if for_update:
            waiting.set()
        return await original(db, for_update=for_update)

    monkeypatch.setattr(crud, "get_store", observed_store)
    task = None
    try:
        async with factory() as gate:
            store = await gate.scalar(select(StoreProfile).where(StoreProfile.id == 1).with_for_update())
            data = {"service_id": service_id, "date": "2026-10-29", "start_time": "10:00", "request_id": str(uuid4())}
            task = asyncio.create_task(client.post("/api/bookings", json=data, headers=booking_auth(user_id)))
            await asyncio.wait_for(waiting.wait(), timeout=10)
            store.booking_min_advance_minutes = 2880
            await gate.commit()
        response = await asyncio.wait_for(task, timeout=10)
        assert response.status_code == 422 and response.json()["code"] == 500002 and "48小时" in response.json()["message"]
        assert (await client.get("/api/bookings", headers=booking_auth(user_id))).json()["data"]["items"] == []
    finally:
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


# 项目通过分类查询后分类被删除，真实联合外键仍阻止写入，接口回滚后不留孤立项目。
async def test_mysql_category_removed_before_service_insert(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, auth = mysql_booking
    path = "/api/admin/services/categories"
    category = (await client.post(path, json={"name": "待删除分类", "business_type": "wellness"}, headers=auth)).json()["data"]
    checked = asyncio.Event()
    proceed = asyncio.Event()
    original = service_crud.check_category

    # 暂停在分类存在检查之后，明确制造“检查时存在、提交时已删除”的窗口。
    async def checked_category(db, data):
        await original(db, data)
        checked.set()
        await asyncio.wait_for(proceed.wait(), timeout=10)

    monkeypatch.setattr(service_crud, "check_category", checked_category)
    task = None
    try:
        data = {"name": "不能写入的项目", "business_type": "wellness", "category_id": category["id"], "price_cent": 9900, "duration_minutes": 45}
        task = asyncio.create_task(client.post("/api/admin/services", json=data, headers=auth))
        await asyncio.wait_for(checked.wait(), timeout=10)
        assert (await client.delete(f"{path}/{category['id']}", headers=auth)).status_code == 200
        proceed.set()
        response = await asyncio.wait_for(task, timeout=10)
        assert response.status_code == 409 and "分类" in response.json()["message"]
        async with factory() as db:
            assert await db.scalar(select(func.count()).select_from(ServiceItem).where(ServiceItem.name == data["name"])) == 0
    finally:
        proceed.set()
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        async with factory() as db:
            await db.execute(delete(ServiceCategory).where(ServiceCategory.id == category["id"]))
            await db.commit()


# 两笔请求之间容量被调低时，等待门店行锁的预约必须按新容量拒绝，不能超卖。
async def test_mysql_waiting_booking_reads_current_capacity(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, auth = mysql_booking
    first = {"service_id": service_id, "date": "2026-10-29", "start_time": "10:00", "request_id": str(uuid4())}
    assert (await client.post("/api/bookings", json=first, headers=booking_auth(user_id))).status_code == 201
    original = crud.get_store
    waiting = asyncio.Event()

    # 只观察锁请求，实际仍执行MySQL的FOR UPDATE。
    async def observed_store(db, *, for_update=False):
        if for_update:
            waiting.set()
        return await original(db, for_update=for_update)

    monkeypatch.setattr(crud, "get_store", observed_store)
    task = None
    try:
        async with factory() as gate:
            store = await gate.scalar(select(StoreProfile).where(StoreProfile.id == 1).with_for_update())
            data = {**first, "request_id": str(uuid4())}
            task = asyncio.create_task(client.post("/api/bookings", json=data, headers=booking_auth(user_id)))
            await asyncio.wait_for(waiting.wait(), timeout=10)
            store.booking_capacity = 1
            await gate.commit()
        response = await asyncio.wait_for(task, timeout=10)
        assert response.status_code == 409 and response.json()["code"] == 500001
        assert (await client.get("/api/bookings", headers=booking_auth(user_id))).json()["data"]["total"] == 1
    finally:
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


# 同一微信身份20次并发首次登录：强制都先看到空结果，验证唯一约束回读而非重复账号。
async def test_mysql_concurrent_first_wechat_login(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, backend_headers = mysql_booking
    appid = "wx_mysql_" + uuid4().hex
    openid, unionid = "openid_mysql_race", "unionid_" + uuid4().hex
    monkeypatch.setattr(app_config, "WECHAT_APP_ID", appid)
    original = user_crud.get_user_by_wechat
    arrived = 0
    ready = asyncio.Event()

    # 微信网络在测试中只返回同一已核验身份；不访问真实微信或业务库。
    async def exchange(code):
        return appid, openid, unionid

    # 各请求先在独立MySQL事务内读到不存在，再一起执行插入，覆盖真实唯一键等待。
    async def gated_read(db, current_appid, current_openid):
        nonlocal arrived
        user = await original(db, current_appid, current_openid)
        if user is None and current_appid == appid:
            arrived += 1
            if arrived == 20:
                ready.set()
            await asyncio.wait_for(ready.wait(), timeout=15)
        return user

    monkeypatch.setattr(wechat, "exchange_code", exchange)
    monkeypatch.setattr(user_crud, "get_user_by_wechat", gated_read)
    try:
        responses = await asyncio.wait_for(asyncio.gather(*[
            client.post("/api/wechat/auth/login", json={"code": "mysql-isolated-code-" + str(number)})
            for number in range(20)
        ]), timeout=35)
        assert [response.status_code for response in responses] == [200] * 20
        ids = {decode_access_token(response.json()["data"]["access_token"], audience=WECHAT_AUDIENCE)[0] for response in responses}
        assert len(ids) == 1
        async with factory() as db:
            users = list(await db.scalars(select(User).where(User.wechat_appid == appid)))
            assert len(users) == 1 and users[0].id in ids
            assert users[0].wechat_unionid == unionid and users[0].role == "customer"
    finally:
        async with factory() as db:
            await db.execute(delete(User).where(User.wechat_appid == appid))
            await db.commit()


# 微信退出等待锁时账号被停用或版本更新，锁后必须读取当前状态，不得再成功退出。
@pytest.mark.parametrize("field,value,error", [("is_active", False, 200004), ("token_version", 1, 200003)])
async def test_mysql_wechat_logout_rechecks_after_lock(mysql_booking, monkeypatch, field, value, error):
    client, factory, service_id, user_id, backend_headers = mysql_booking
    appid = "wx_mysql_" + uuid4().hex
    monkeypatch.setattr(app_config, "WECHAT_APP_ID", appid)
    async with factory() as db:
        user = User(wechat_appid=appid, wechat_openid="openid_mysql_logout", role="customer", is_active=True)
        db.add(user)
        await db.commit()
        target_id = user.id
    token = create_access_token(target_id, audience=WECHAT_AUDIENCE)
    original = user_crud.lock_users
    entered = asyncio.Event()
    task = None

    # 标记退出事务已通过路由核验并到达账号锁；门闩事务随后提交新状态。
    async def waiting_lock(db, ids):
        if target_id in ids:
            entered.set()
        return await original(db, ids)

    monkeypatch.setattr(user_crud, "lock_users", waiting_lock)
    try:
        async with factory() as gate:
            locked = await gate.scalar(select(User).where(User.id == target_id).with_for_update())
            task = asyncio.create_task(client.post("/api/wechat/auth/logout", headers={"Authorization": "Bearer " + token}))
            await asyncio.wait_for(entered.wait(), timeout=15)
            setattr(locked, field, value)
            await gate.commit()
        response = await asyncio.wait_for(task, timeout=15)
        assert response.status_code == 401 and response.json()["code"] == error
        async with factory() as db:
            current = await db.get(User, target_id)
            assert current.token_version == (1 if field == "token_version" else 0)
    finally:
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        async with factory() as db:
            await db.execute(delete(User).where(User.id == target_id))
            await db.commit()


# MySQL真实排序规则：微信标识区分大小写，多个NULL合法，已知UnionID重复绑定被数据库拒绝。
async def test_mysql_wechat_identity_collation_and_constraints(mysql_booking):
    client, factory, service_id, user_id, backend_headers = mysql_booking
    appid = "wx_mysql_" + uuid4().hex
    try:
        async with factory() as db:
            db.add_all([
                User(wechat_appid=appid, wechat_openid="OpenIdCase", wechat_unionid="UnionCase"),
                User(wechat_appid=appid, wechat_openid="openidcase", wechat_unionid="unioncase"),
            ])
            await db.commit()
            assert await db.scalar(select(func.count()).select_from(User).where(User.wechat_appid == appid)) == 2
            db.add(User(wechat_appid=appid, wechat_openid="other_openid", wechat_unionid="UnionCase"))
            with pytest.raises(IntegrityError):
                await db.commit()
            await db.rollback()
            assert await db.scalar(select(func.count()).select_from(User).where(User.wechat_appid == appid)) == 2
    finally:
        async with factory() as db:
            await db.execute(delete(User).where(User.wechat_appid == appid))
            await db.commit()


# 将当前隔离账号设为微信顾客：只用于独立test_库，不改测试夹具以外的账号。
async def mysql_customer(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, backend_auth = mysql_booking
    appid = "wx_customer_mysql_" + uuid4().hex
    monkeypatch.setattr(app_config, "WECHAT_APP_ID", appid)
    async with factory() as db:
        user = await db.get(User, user_id)
        user.wechat_appid, user.wechat_openid = appid, "isolated_mysql_customer"
        user.booking_phone, user.role = "13800000000", "customer"
        await db.commit()
    auth = {"Authorization": "Bearer " + create_access_token(user_id, audience=WECHAT_AUDIENCE)}
    return client, factory, service_id, user_id, auth


# 微信20次并发预约共用原门店锁：同编号只生成一笔，不同编号不能突破容量。
@pytest.mark.parametrize("same_request", [False, True])
async def test_mysql_customer_capacity_and_retries(mysql_booking, monkeypatch, same_request):
    customer = await mysql_customer(mysql_booking, monkeypatch)
    request_id = str(uuid4())
    request_ids = [request_id if same_request else str(uuid4()) for _ in range(20)]
    responses = await submit_behind_gate(customer, monkeypatch, request_ids)
    async with customer[1]() as db:
        saved = list(await db.scalars(select(Appointment).where(Appointment.user_id == customer[3])))
    expected = 20 if same_request else 2
    assert sum(response.status_code == 201 for response in responses) == expected
    assert len(saved) == (1 if same_request else 2)
    assert all(record.booking_phone_snapshot == "13800000000" for record in saved)
    if same_request:
        assert len({response.json()["data"]["id"] for response in responses}) == 1


# 改号先持有用户锁，预约等待后必须读到新号码，不能沿用鉴权时的MySQL旧快照。
async def test_mysql_phone_change_before_booking_snapshot(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, auth = await mysql_customer(mysql_booking, monkeypatch)
    entered = asyncio.Event()
    original = user_crud.lock_users
    task = None

    # 标记预约到达用户锁：门店锁已取得，账号锁仍被另一个事务持有。
    async def waiting_lock(db, ids):
        if user_id in ids:
            entered.set()
        return await original(db, ids)

    monkeypatch.setattr(user_crud, "lock_users", waiting_lock)
    try:
        async with factory() as gate:
            user = await gate.scalar(select(User).where(User.id == user_id).with_for_update())
            task = asyncio.create_task(client.post("/api/bookings", headers=auth, json={
                "service_id": service_id, "date": "2026-10-29", "start_time": "10:00", "request_id": str(uuid4()),
            }))
            await asyncio.wait_for(entered.wait(), timeout=10)
            user.booking_phone = "13900000000"
            await gate.commit()
        response = await asyncio.wait_for(task, timeout=10)
        assert response.status_code == 201
        async with factory() as db:
            saved = await db.scalar(select(Appointment).where(Appointment.user_id == user_id))
            assert saved.booking_phone_snapshot == "13900000000"
    finally:
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


# 预约先取得用户锁时，改号必须等预约提交；旧预约保留旧号码，改号只影响之后的新预约。
async def test_mysql_phone_update_waits_for_booking(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, auth = await mysql_customer(mysql_booking, monkeypatch)
    before_insert = asyncio.Event()
    phone_waiting = asyncio.Event()
    release_insert = asyncio.Event()
    original_insert = crud.insert_appointment
    original_lock = user_crud.lock_users
    tasks = []

    # 预约已锁定用户后暂缓INSERT，让另一个真实HTTP请求尝试修改同一账号号码。
    async def held_insert(db, appointment):
        before_insert.set()
        await asyncio.wait_for(release_insert.wait(), timeout=15)
        return await original_insert(db, appointment)

    # 预约已越过账号锁，此后进入此函数的是改号请求；它应等待预约事务提交。
    async def waiting_phone(db, ids):
        if before_insert.is_set():
            phone_waiting.set()
        return await original_lock(db, ids)

    monkeypatch.setattr(crud, "insert_appointment", held_insert)
    monkeypatch.setattr(user_crud, "lock_users", waiting_phone)
    try:
        created = asyncio.create_task(client.post("/api/bookings", headers=auth, json={
            "service_id": service_id, "date": "2026-10-29", "start_time": "10:00", "request_id": str(uuid4()),
        }))
        tasks.append(created)
        await asyncio.wait_for(before_insert.wait(), timeout=10)
        updated = asyncio.create_task(client.put("/api/wechat/profile/booking-phone", headers=auth, json={"booking_phone": "13900000000"}))
        tasks.append(updated)
        await asyncio.wait_for(phone_waiting.wait(), timeout=10)
        release_insert.set()
        create_response, update_response = await asyncio.wait_for(asyncio.gather(*tasks), timeout=15)
        assert create_response.status_code == 201 and update_response.status_code == 200
        async with factory() as db:
            saved = await db.scalar(select(Appointment).where(Appointment.user_id == user_id))
            assert saved.booking_phone_snapshot == "13800000000"
            assert (await db.get(User, user_id)).booking_phone == "13900000000"
    finally:
        release_insert.set()
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


# 创建等锁时账号状态变化：真实MySQL当前读必须拒绝旧微信凭证，不留下新预约。
@pytest.mark.parametrize("field,value,error", [("is_active", False, 200004), ("token_version", 1, 200003), ("wechat_openid", None, 200002)])
async def test_mysql_customer_rechecks_after_lock(mysql_booking, monkeypatch, field, value, error):
    client, factory, service_id, user_id, auth = await mysql_customer(mysql_booking, monkeypatch)
    entered = asyncio.Event()
    original = user_crud.lock_users
    task = None

    # 仅添加到达通知；实际锁和等待仍由InnoDB执行。
    async def waiting_lock(db, ids):
        if user_id in ids:
            entered.set()
        return await original(db, ids)

    monkeypatch.setattr(user_crud, "lock_users", waiting_lock)
    try:
        async with factory() as gate:
            user = await gate.scalar(select(User).where(User.id == user_id).with_for_update())
            task = asyncio.create_task(client.post("/api/bookings", headers=auth, json={
                "service_id": service_id, "date": "2026-10-29", "start_time": "10:00", "request_id": str(uuid4()),
            }))
            await asyncio.wait_for(entered.wait(), timeout=10)
            setattr(user, field, value)
            await gate.commit()
        response = await asyncio.wait_for(task, timeout=10)
        assert response.status_code == 401 and response.json()["code"] == error
        async with factory() as db:
            assert await db.scalar(select(func.count()).select_from(Appointment)) == 0
    finally:
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)



# 两个不同取消决定并发时只提交一份；并发补记只保留一条告知事件。
async def test_mysql_concurrent_store_cancellation_and_notification(mysql_booking):
    client, factory, service_id, user_id, staff = mysql_booking
    created = await client.post("/api/bookings", headers=booking_auth(user_id), json={
        "service_id": service_id, "date": "2026-10-29", "start_time": "10:00", "request_id": str(uuid4()),
    })
    assert created.status_code == 201
    booking_id = created.json()["data"]["id"]
    path = f"/api/admin/bookings/{booking_id}/cancel"
    results = await asyncio.gather(*(
        client.post(path, headers=staff, json={
            "cancellation_reason": reason, "customer_notification_status": "pending",
        })
        for reason in ("门店原因甲", "门店原因乙")
    ))
    assert sorted(result.status_code for result in results) == [200, 409]
    replies = await asyncio.gather(*(
        client.post(path, headers=staff, json={"customer_notification_status": "notified"}) for _ in range(2)
    ))
    assert all(reply.status_code == 200 for reply in replies)
    async with factory() as db:
        events = await db.scalars(select(AppointmentEvent).where(AppointmentEvent.appointment_id == booking_id))
        assert sorted(event.event_type for event in events) == ["customer_notified", "store_cancelled"]
        assert (await db.get(Appointment, booking_id)).status == "cancelled"

# 快捷查码通过不同连接并发请求，单一账号仍只放行窗口内的二十次。
async def test_mysql_concurrent_staff_check_in_lookup(mysql_booking):
    client, factory, _, user_id, admin_auth = mysql_booking
    path = "/api/admin/bookings/check-in-candidates"
    results = await asyncio.gather(*(
        client.post(path, headers=admin_auth, json={"check_in_code": "002731"}) for _ in range(24)
    ))
    assert sorted(response.status_code for response in results) == [200] * 20 + [429] * 4
    for response in results:
        if response.status_code == 200:
            assert response.json()["data"] == []
        else:
            assert response.json()["code"] == 500018 and response.headers["retry-after"] == "60"
    async with factory() as db:
        actor = await db.get(User, user_id)
        assert actor.check_in_lookup_request_count == 20


# MySQL 同单并发验码：失败计数跨连接可见，签到和完成事件各只落一条。
async def test_mysql_concurrent_check_in_and_completion(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, admin_auth = mysql_booking
    customer_auth = booking_auth(user_id)
    booked = await client.post("/api/bookings", headers=customer_auth, json={
        "service_id": service_id, "date": "2026-10-29", "start_time": "10:00", "request_id": str(uuid4()),
    })
    assert booked.status_code == 201
    booking_id = booked.json()["data"]["id"]
    detail = (await client.get(f"/api/bookings/{booking_id}", headers=customer_auth)).json()["data"]
    correct = detail["check_in_code"]
    wrong = "123456" if correct != "123456" else "654321"
    path = f"/api/admin/bookings/{booking_id}"
    day_open = datetime(2026, 10, 29, tzinfo=booking.BOOKING_ZONE)
    monkeypatch.setattr(booking, "now_in_store", lambda: day_open)
    checks = await asyncio.gather(*(
        client.post(path + "/check-in", headers=admin_auth, json={"check_in_code": wrong}) for _ in range(5)
    ))
    assert sorted(response.status_code for response in checks) == [422, 422, 422, 422, 429]
    async with factory() as db:
        row = await db.get(Appointment, booking_id)
        assert row.check_in_failed_count == 5 and row.status == "confirmed"

    start = datetime(2026, 10, 29, 10, tzinfo=booking.BOOKING_ZONE)
    monkeypatch.setattr(booking, "now_in_store", lambda: start)
    async with other_staff(factory) as second_staff:
        checks = await asyncio.gather(*(
            client.post(path + "/check-in", headers=token, json={"check_in_code": correct})
            for token in (admin_auth, second_staff)
        ))
        assert [response.status_code for response in checks] == [200, 200]
        results = await asyncio.gather(*(
            client.post(path + "/complete", headers=token) for token in (admin_auth, second_staff)
        ))
        assert [response.status_code for response in results] == [200, 200]
    async with factory() as db:
        events = await db.scalars(select(AppointmentEvent).where(AppointmentEvent.appointment_id == booking_id))
        assert sorted(event.event_type for event in events) == ["checked_in", "completed"]
        assert (await db.get(Appointment, booking_id)).status == "completed"


# MySQL 并发签到与完成：按事务先后持久化真实事件，保留首次完成分支。
async def test_mysql_check_in_races_with_missed_completion(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, admin_auth = mysql_booking
    owner = booking_auth(user_id)
    created = await client.post("/api/bookings", headers=owner, json={
        "service_id": service_id, "date": "2026-10-29", "start_time": "10:00", "request_id": str(uuid4()),
    })
    booking_id = created.json()["data"]["id"]
    code = (await client.get(f"/api/bookings/{booking_id}", headers=owner)).json()["data"]["check_in_code"]
    path = f"/api/admin/bookings/{booking_id}"
    start = datetime(2026, 10, 29, 10, tzinfo=booking.BOOKING_ZONE)
    monkeypatch.setattr(booking, "now_in_store", lambda: start)
    note = "顾客已完成服务，补记完成"
    async with other_staff(factory) as second_staff:
        checked_in, completed = await asyncio.gather(
            client.post(path + "/check-in", headers=admin_auth, json={"check_in_code": code}),
            client.post(path + "/complete", headers=second_staff, json={"completion_note": note}),
        )
    result = completed.json()["data"]
    assert completed.status_code == 200 and result["status"] == "completed"
    if checked_in.status_code == 200:
        assert result["completion_note"] is None
        assert [event["event_type"] for event in result["status_history"]] == ["submitted", "checked_in", "completed"]
    else:
        assert checked_in.status_code == 409 and checked_in.json()["code"] == 500012
        assert result["completion_note"] == note
        assert [event["event_type"] for event in result["status_history"]] == ["submitted", "completed"]


# 真实MySQL并发：同一改约编号两次提交只写一条历史，原创建编号仍按旧时间辨认。
async def test_mysql_concurrent_reschedule_and_original_replay(mysql_booking):
    client, factory, service_id, user_id, _ = mysql_booking
    owner = booking_auth(user_id)
    original = {"service_id": service_id, "date": "2026-10-29", "start_time": "10:00", "request_id": str(uuid4())}
    created = await client.post("/api/bookings", headers=owner, json=original)
    assert created.status_code == 201
    booking_id = created.json()["data"]["id"]
    path = f"/api/bookings/{booking_id}/reschedule"
    form = {"date": "2026-10-30", "start_time": "10:00", "request_id": str(uuid4())}
    replies = await asyncio.gather(*(client.post(path, headers=owner, json=form) for _ in range(2)))
    assert [item.status_code for item in replies] == [200, 200]
    assert replies[0].json() == replies[1].json()
    replay = await client.post("/api/bookings", headers=owner, json=original)
    assert replay.status_code == 201 and replay.json()["data"]["start_at"].startswith("2026-10-30")
    assert replay.json()["data"]["id"] == booking_id
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(AppointmentEvent).where(
            AppointmentEvent.appointment_id == booking_id, AppointmentEvent.event_type == "rescheduled",
        )) == 1


# 真实MySQL并发：两次临期提交竞态仍只在达到门槛后生成一条限制。
async def test_mysql_concurrent_cancellations_only_trigger_one_restriction(mysql_booking, monkeypatch):
    client, factory, service_id, user_id, _ = mysql_booking
    owner = booking_auth(user_id)
    ids = []
    for start in ("14:00", "14:15"):
        created = await client.post("/api/bookings", headers=owner, json={
            "service_id": service_id, "date": "2026-10-29", "start_time": start, "request_id": str(uuid4()),
        })
        assert created.status_code == 201
        ids.append(created.json()["data"]["id"])
    now = datetime(2026, 10, 29, 13, tzinfo=booking.BOOKING_ZONE)
    monkeypatch.setattr(booking, "now_in_store", lambda: now)
    form = {"cancellation_reason": "plan_changed", "accept_late_cancel": True, "accepted_restriction_days": 7}
    replies = await asyncio.gather(*(
        client.post(f"/api/bookings/{bid}/cancel", headers=owner, json=form)
        for bid in ids
    ))
    assert all(reply.status_code == 200 for reply in replies)
    assert sorted(reply.json()["data"]["triggered_booking_restriction"] for reply in replies) == [False, True]
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(BookingRestriction)) == 1


# 独立连接模拟两种抢锁顺序：注销先提交后不能建单，建单先提交则保护其联系人。
@pytest.mark.parametrize("booking_first", [True, False])
async def test_mysql_booking_races_account_closure(mysql_booking, monkeypatch, booking_first):
    client, factory, service_id, _, _ = mysql_booking
    openid = "mysql_booking_closure_race"
    async with factory() as db:
        guest = User(role="customer", wechat_appid=app_config.WECHAT_APP_ID, wechat_openid=openid, booking_phone="13800000000")
        db.add(guest)
        await db.commit()
        guest_id = guest.id

    # 通过微信对接层替换外部调用；请求、令牌校验和数据库加锁仍使用真实入口。
    async def exchange(_code):
        return app_config.WECHAT_APP_ID, openid, None

    monkeypatch.setattr(wechat, "exchange_code", exchange)
    auth = booking_auth(guest_id)
    real_get_store = crud.get_store
    has_lock, waiter, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    # 第一请求持有真实数据库行锁，等第二请求到达同一把锁再放行。
    async def observe_store(db, *, for_update=False):
        name = asyncio.current_task().get_name()
        if for_update and name == "closure-race-second":
            waiter.set()
        row = await real_get_store(db, for_update=for_update)
        if for_update and name == "closure-race-first":
            has_lock.set()
            await release.wait()
        return row

    monkeypatch.setattr(crud, "get_store", observe_store)
    create = client.post("/api/bookings", headers=auth, json={
        "service_id": service_id, "date": "2026-10-29", "start_time": "10:00", "request_id": str(uuid4()),
    })
    close = client.post("/api/wechat/auth/account-closure", headers=auth, json={"code": "test", "confirm": True})
    first, second = (create, close) if booking_first else (close, create)
    first_task = asyncio.create_task(first, name="closure-race-first")
    second_task = None
    try:
        await asyncio.wait_for(has_lock.wait(), timeout=6)
        second_task = asyncio.create_task(second, name="closure-race-second")
        await asyncio.wait_for(waiter.wait(), timeout=6)
        release.set()
        one, two = await asyncio.wait_for(asyncio.gather(first_task, second_task), timeout=10)
        if booking_first:
            assert one.status_code == 201
            assert two.status_code == 409 and two.json()["code"] == 200021
        else:
            assert one.status_code == 200
            assert two.status_code == 401 and two.json()["code"] == 200004
        async with factory() as db:
            assert ((await db.get(User, guest_id)) is not None) == booking_first
            count = await db.scalar(select(func.count()).select_from(Appointment).where(Appointment.service_id == service_id))
            assert count == int(booking_first)
    finally:
        release.set()
        if second_task is None:
            second.close()
        await asyncio.gather(*(t for t in (first_task, second_task) if t is not None), return_exceptions=True)
        async with factory() as db:
            await db.execute(delete(Appointment).where(Appointment.service_id == service_id))
            await db.execute(delete(User).where(User.id == guest_id))
            await db.commit()

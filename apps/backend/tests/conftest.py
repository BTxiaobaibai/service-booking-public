"""接口测试夹具：使用独立测试连接和事务，不访问开发库中的业务数据。"""

import os

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

# 普通回归测试不加载开发者的真实.env；配置加载测试使用临时虚构文件。
os.environ["PYTHON_DOTENV_DISABLED"] = "1"

from db.base import Base
from db.connection import database_url, get_db
from main import app
from models.category import ServiceCategory
import audit


# 将每个用例的日志写入pytest临时目录：测试不会访问或生成开发者真实安全日志。
@pytest.fixture(autouse=True)
def security_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "LOG_DIRECTORY", tmp_path / "logs")
    audit.configure_logging()
    try:
        yield audit.LOG_DIRECTORY
    finally:
        audit.close_logging()


# 选择异步测试运行器：供后端异步回归用例统一使用asyncio。
@pytest.fixture
def anyio_backend():
    """现有AnyIO测试插件只使用asyncio，不额外引入另一套异步运行环境。"""
    return "asyncio"


# 提供隔离接口客户端：用于业务和认证回归，将请求读写限定在测试数据库中。
@pytest.fixture
async def api_client(tmp_path):
    """默认SQLite快速验证；显式TEST_MYSQL=1时验证已建表的专用MySQL测试库。"""
    if os.getenv("TEST_MYSQL") == "1":
        # 真实MySQL回归必须显式启用且使用test_库名，避免误用门店业务库。
        if database_url is None or not database_url.database.startswith("test_"):
            pytest.fail("MySQL测试必须显式配置test_开头的专用数据库。")
        test_engine = create_async_engine(database_url, hide_parameters=True)
    else:
        # tmp_path由pytest提供独立临时目录；SQLite只供快速测试，不替代生产MySQL。
        test_engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'api.db'}")
        # SQLite默认不检查外键；开启后才能验证分类归属和被引用记录的删除保护。
        @event.listens_for(test_engine.sync_engine, "connect")
        def enable_foreign_keys(connection, record):
            # 显式管理BEGIN，保证PRAGMA在事务外生效，随后接口commit仍只提交保存点。
            connection.isolation_level = None
            connection.execute("PRAGMA foreign_keys=ON")

        # 测试事务入口：使用SQLAlchemy控制BEGIN，外层回滚才能撤销用例中的全部保存点。
        @event.listens_for(test_engine.sync_engine, "begin")
        def begin_test_transaction(connection):
            connection.exec_driver_sql("BEGIN")
    try:
        if os.getenv("TEST_MYSQL") != "1":
            # 仅SQLite测试库按模型建表；run_sync用于适配建表API，不是同步业务查询。
            async with test_engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)

        # 外层事务隔离每个用例；接口commit只提交保存点，测试结束整体回滚。
        async with test_engine.connect() as connection:
            transaction = await connection.begin()

            # 替换请求会话依赖：用于接口测试，让每次请求共用隔离事务但使用独立会话。
            async def override_db():
                async with AsyncSession(
                    bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False,
                ) as db:
                    try:
                        yield db
                    except Exception:
                        await db.rollback()
                        raise

            app.dependency_overrides[get_db] = override_db
            try:
                # ASGITransport直接调用应用，不启动监听端口。
                transport = ASGITransport(app=app, client=("127.0.0.1", 50000))
                async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
                    yield client
            finally:
                app.dependency_overrides.pop(get_db, None)
                await transaction.rollback()
    finally:
        # 异步连接池须显式释放，不能留到事件循环关闭之后再回收。
        await test_engine.dispose()


# 为需要项目的用例准备分类：普通空库测试不使用此夹具，不自动注入生产默认分类。
@pytest.fixture
async def service_categories(api_client):
    categories = {}
    async for db in app.dependency_overrides[get_db]():
        for business_type in ("wellness", "life_service"):
            for name in ("单项", "组合"):
                category = ServiceCategory(business_type=business_type, name=name)
                db.add(category)
                await db.flush()
                categories[(business_type, name)] = category.id
        await db.commit()
    return categories

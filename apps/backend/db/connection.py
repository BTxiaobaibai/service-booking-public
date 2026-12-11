"""异步数据库连接：创建MySQL连接池，为每个请求提供独立异步会话。"""

from error_codes import BusinessError, ErrorCode
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from config.app_config import DB_HOST, DB_NAME, DB_PASSWORD, DB_PORT, DB_USER


# URL.create能正确处理密码中的@等特殊字符，不手工拼接连接字符串。
database_url = (
    URL.create(
        "mysql+aiomysql", username=DB_USER, password=DB_PASSWORD,
        host=DB_HOST, port=DB_PORT, database=DB_NAME,
        query={"charset": "utf8mb4"},
    )
    if DB_NAME and DB_USER else None
)
# 创建异步引擎和连接池，按需连接MySQL；不会自动建表或创建业务数据。
engine = (
    create_async_engine(
        database_url, pool_pre_ping=True, hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )
    if database_url is not None else None
)
# 每次调用工厂产生独立AsyncSession；提交后保留属性，避免读取时隐式触发查询。
SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)


# 提供请求级数据库会话：供接口Depends调用，请求结束关闭，异常时回滚。
async def get_db():
    """请求结束关闭会话；发生错误时回滚，避免留下未完成的事务。"""
    if engine is None:
        raise BusinessError(ErrorCode.DATABASE_NOT_CONFIGURED)
    # async with异步关闭会话、释放连接；每个请求独立使用，不跨并发任务共享。
    async with SessionLocal() as db:
        try:
            # yield把会话交给Depends(get_db)的接口参数，接口结束后再继续清理。
            yield db
        except Exception:
            # 撤销当前未提交的操作，不能撤回已经成功commit的事务。
            await db.rollback()
            raise

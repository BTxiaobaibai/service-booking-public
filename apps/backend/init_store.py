"""一次性门店初始化：将初始资料及预约规则落库，已有门店不覆盖；不建表。"""

import asyncio
import os

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from crud.store import get_store
from db import connection
from models.store import StoreProfile
from schemas.store import StoreSave


# 初始化门店资料：用于新部署，只有查不到id=1时才读取初值并插入。
async def initialize_store(db: AsyncSession) -> bool:
    store = await get_store(db, for_update=True)
    if store is not None:
        await db.commit()
        return False
    # 未配置时使用通用占位名称和默认营业时间，不把具体品牌写死在代码里。
    data = StoreSave(
        name=os.getenv("STORE_NAME", "待完善门店"),
        introduction=os.getenv("STORE_INTRODUCTION", ""),
        address=os.getenv("STORE_ADDRESS", ""),
        phone=os.getenv("STORE_PHONE", ""),
        open_time=os.getenv("STORE_OPEN_TIME", "07:30"),
        close_time=os.getenv("STORE_CLOSE_TIME", "21:30"),
    )
    # StoreSave复用接口校验；可配置默认值由config读取.env，随后保存到数据库。
    db.add(StoreProfile(id=1, **data.model_dump(exclude={"images"})))
    await db.commit()
    return True


# 执行一次数据库初始化：用于命令入口，结束后释放连接池，异常时回滚插入。
async def run_initialization() -> bool:
    try:
        async with connection.SessionLocal() as db:
            try:
                return await initialize_store(db)
            except Exception:
                await db.rollback()
                raise
    finally:
        await connection.engine.dispose()


# 手动运行本文件时初始化：正常启动后端、登录或读取配置不会触发写入。
def main() -> int:
    print("范围：当前配置的数据库，仅初始化单门店记录（id=1）。")
    try:
        if connection.engine is None:
            print("结果：门店初始化未执行，数据库连接未配置。")
            print("下一步：检查后端 .env，新库先导入 sql/init.sql。")
            return 1
        created = asyncio.run(run_initialization())
    except ValidationError as exc:
        print("结果：门店初始配置有误。")
        for error in exc.errors(include_input=False, include_context=False, include_url=False):
            location = ".".join(str(part) for part in error["loc"]).upper()
            field = f"STORE_{location}" if location else "STORE_OPEN_TIME / STORE_CLOSE_TIME"
            message = error["msg"].removeprefix("Value error, ")
            print(f"  {field}：{message}")
        print("下一步：修正后端 .env 中的对应配置后重新运行。")
        return 1
    except SQLAlchemyError:
        print("结果：初始化遇到数据库错误，无法确认门店是否已创建。")
        print("下一步：检查 MySQL 连接和表结构，先核对门店是否存在再重试。")
        return 1
    except Exception as exc:
        print(f"结果：门店初始化执行异常（{type(exc).__name__}）。")
        print("下一步：先核对门店是否存在，再检查本地运行环境。")
        return 1
    else:
        if created:
            print("结果：成功创建 1 家初始门店。")
            print("下一步：登录后台，检查并完善门店资料和预约规则。")
        else:
            print("结果：跳过。门店已存在，保留全部原值。")
            print("下一步：如需修改设定，请使用后台门店配置。")
        return 0
    finally:
        print("日志：诊断见当前终端，本命令不生成独立日志文件。")


if __name__ == "__main__":
    raise SystemExit(main())

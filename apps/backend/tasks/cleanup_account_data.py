"""注销数据维护：删除到期的预约限制摘要，不访问历史预约或个人资料。"""

import asyncio
from datetime import datetime, timezone

from db.connection import SessionLocal, engine
from error_codes import BusinessError, ErrorCode
from services.retained_restrictions import purge_expired


# 输出本轮实际删除行数；发生故障由命令入口反馈类别并返回非零退出码。
async def main():
    if engine is None:
        raise BusinessError(ErrorCode.DATABASE_NOT_CONFIGURED)
    try:
        async with SessionLocal() as db:
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            removed = await purge_expired(db, now)
        print(f"已清理{removed}条过期注销限制摘要。未生成独立日志。")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except BusinessError as error:
        print(f"清理未完成：{error.detail}（错误码{int(error.code)}）。未生成独立日志。")
        raise SystemExit(1) from None
    except Exception as error:
        print(f"清理未完成：{type(error).__name__}。请检查数据库配置或连接，修复后重新运行。未生成独立日志。")
        raise SystemExit(1) from None

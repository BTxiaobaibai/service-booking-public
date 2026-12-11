"""图片清理命令：重试已登记的删除失败文件及过期未使用文件，不扫描整个OSS桶。"""

import argparse
import asyncio
from db.connection import engine
from error_codes import BusinessError, ErrorCode
from services.media import cleanup_expired


# 执行完整本轮清理：limit只控制每批大小；终端汇总所有批次，有失败退出1。
async def main(limit):
    if engine is None:
        raise BusinessError(ErrorCode.DATABASE_NOT_CONFIGURED)
    try:
        print(f"每批最多检查{limit}项，将分批处理本轮全部候选。", flush=True)
        stats = await cleanup_expired(engine, limit)
        print(f"本轮实际检查{stats['checked']}项。")
        print(f"删除确认成功{stats['deleted']}项；跳过{stats['skipped']}项；失败{stats['failed']}项。")
        print("删除确认成功包含文件已不存在的幂等结果；跳过项可能仍被使用或不属于受管文件。")
        for failure in stats["failures"]:
            print(f"失败图片ID={failure['media_id']}；错误类别={failure['error']}。")
        print("详细诊断见当前终端；本次未生成独立日志文件。失败记录保留，修复后可重新执行。")
        return 1 if stats["failed"] else 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="清理已登记、未使用的图片；不会删除仍被引用的文件。")
    parser.add_argument("--limit", type=int, default=100, help="每批检查数量（1至1000，默认100），本次会自动处理后续批次")
    arguments = parser.parse_args()
    if not 1 <= arguments.limit <= 1000:
        parser.error("--limit应为1至1000")
    try:
        exit_code = asyncio.run(main(arguments.limit))
    except BusinessError as error:
        print(f"清理未完成：{error.detail}（错误码{int(error.code)}）。")
        print("本次未生成独立日志文件，请先检查配置或服务状态。")
        exit_code = 1
    except Exception as error:
        # 不打印数据库连接、SQL参数或异常正文；异常类型帮助定位启动/批次故障。
        print(f"清理中断：{type(error).__name__}。请检查数据库及后端配置；本次未生成独立日志文件。")
        exit_code = 1
    raise SystemExit(exit_code)

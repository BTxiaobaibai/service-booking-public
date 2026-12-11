"""一次性管理员初始化入口：交互输入凭据，仅向空账号表写入首个管理员。"""

import asyncio
from getpass import getpass

from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from config.app_config import DB_NAME
from crud.user import InitialAdminRejected, create_initial_admin
from db import connection
from error_codes import InputError
from security import hash_password, normalize_username, validate_password
import audit


# 写入首个管理员：用于一次性初始化流程，计算密码哈希并调用CRUD保存账号。
async def initialize_admin(username: str, password: str):
    """用现有数据库连接写入哈希，结束释放连接池；不建表、不覆盖已有账号。"""
    try:
        async with connection.SessionLocal() as db:
            password_hash = await run_in_threadpool(hash_password, password)
            await create_initial_admin(db, username, password_hash)
    finally:
        await connection.engine.dispose()


# 执行初始化交互：手动运行本脚本时收集和校验凭据，再启动异步写入流程。
def main() -> int:
    """只有显式执行此文件才提示输入；普通启动后端不会创建管理员或默认密码。"""
    print("范围：当前配置的数据库，仅为空账号表创建首个后台管理员。")
    if connection.engine is None:
        print("结果：初始化未执行，数据库连接未配置。")
        print("下一步：检查后端 .env，新库先导入 sql/init.sql。本次未启用安全审计日志。")
        return 1
    print(f"目标数据库：{DB_NAME}")
    try:
        log_path = audit.configure_logging()
    except OSError:
        print("结果：无法写入安全日志，账号初始化未开始。")
        print(f"下一步：检查日志目录的写入权限：{audit.LOG_DIRECTORY}")
        return 1
    try:
        username = normalize_username(input("后台管理员用户名："))
        # getpass不在屏幕回显密码，不把密码写入命令参数、历史记录或SQL文件。
        password = getpass("首次登录密码（15至128个字符）：")
        validate_password(password)
        if password != getpass("再次输入密码："):
            print("结果：两次密码不一致，初始化未执行。")
            print("下一步：重新运行命令，输入两次相同的密码。")
            return 1
        asyncio.run(initialize_admin(username, password))
        audit.record("initialize_admin", None, 1, "success")
    except InputError as exc:
        print(f"结果：输入无效。{exc}")
        print("下一步：按提示修正后重新运行。")
        return 1
    except InitialAdminRejected as exc:
        print(f"结果：拒绝初始化。{exc}")
        print("下一步：已有管理员忘记密码时，使用 python reset_admin_password.py。")
        return 1
    except SQLAlchemyError:
        print("结果：初始化遇到数据库错误，无法确认是否已创建管理员。")
        print("下一步：检查 MySQL 连接、表结构和写入权限，先核对账号状态再重试。")
        return 1
    except (EOFError, KeyboardInterrupt):
        print("结果：已取消初始化。")
        print("下一步：若已开始写入，先核对账号状态再重试。")
        return 1
    except Exception as exc:
        print(f"结果：初始化执行异常（{type(exc).__name__}）。")
        print("下一步：核对当前账号状态，再检查本地运行环境。")
        return 1
    else:
        print("结果：成功创建 1 个初始管理员。")
        print("下一步：启动后端并使用新账号登录。")
        return 0
    finally:
        audit.close_logging()
        print(f"安全审计日志：{log_path}（查看已记录的操作事件）。")


if __name__ == "__main__":
    raise SystemExit(main())

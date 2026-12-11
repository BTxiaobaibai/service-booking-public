"""离线管理员恢复：由本地维护者交互重设已有管理员密码，不提供HTTP恢复入口。"""

import asyncio
from getpass import getpass

from error_codes import BusinessError, InputError
from sqlalchemy.exc import SQLAlchemyError

import audit
from db import connection
from security import normalize_username, validate_password
from services.auth import AdminRecoveryRejected, recover_admin


# 执行已有管理员恢复：供本地命令调用，异常回滚，不创建账号或改变角色及启停状态。
async def reset_admin(username: str, password: str):
    try:
        async with connection.SessionLocal() as db:
            try:
                await recover_admin(db, username, password)
            except Exception:
                await db.rollback()
                raise
    finally:
        await connection.engine.dispose()


# 收集恢复凭据：只有显式运行脚本才执行，密码不作为命令参数或写入终端历史。
def main() -> int:
    print("范围：当前配置的数据库，仅恢复一个已有管理员账号的密码。")
    if connection.engine is None:
        print("结果：恢复未执行，数据库连接未配置。")
        print("下一步：检查后端 .env 和数据库结构。本次未启用安全审计日志。")
        return 1
    try:
        log_path = audit.configure_logging()
    except OSError:
        print("结果：无法写入安全日志，密码恢复未开始。")
        print(f"下一步：检查日志目录的写入权限：{audit.LOG_DIRECTORY}")
        return 1
    try:
        username = normalize_username(input("需要恢复的管理员用户名："))
        password = getpass("新密码（15至128个字符）：")
        validate_password(password)
        if password != getpass("再次输入新密码："):
            print("结果：两次密码不一致，恢复未执行。")
            print("下一步：重新运行命令，输入两次相同的新密码。")
            return 1
        asyncio.run(reset_admin(username, password))
    except InputError as exc:
        print(f"结果：输入无效。{exc}")
        print("下一步：按提示修正后重新运行。")
        return 1
    except AdminRecoveryRejected as exc:
        print(f"结果：拒绝恢复。{exc}")
        print("下一步：确认填写的是已有管理员的用户名。")
        return 1
    except BusinessError as exc:
        print(f"结果：恢复未完成。{exc.detail}")
        print("下一步：按提示修正输入或联系维护人员。")
        return 1
    except SQLAlchemyError:
        print("结果：恢复遇到数据库错误，无法确认新密码是否已保存。")
        print("下一步：检查 MySQL 连接、表结构和写入权限。确认恢复结果后再重试。")
        return 1
    except (EOFError, KeyboardInterrupt):
        print("结果：已取消恢复。")
        print("下一步：若已开始写入，先确认恢复结果再重试。")
        return 1
    except Exception as exc:
        print(f"结果：恢复执行异常（{type(exc).__name__}）。")
        print("下一步：先确认恢复结果，再检查本地运行环境。")
        return 1
    else:
        print("结果：成功重置 1 个管理员密码，旧登录已失效。账号角色和启停状态保持原值。")
        print("下一步：账号已启用时，请用新密码重新登录。")
        return 0
    finally:
        audit.close_logging()
        print(f"安全审计日志：{log_path}（查看已记录的操作事件）。")


if __name__ == "__main__":
    raise SystemExit(main())

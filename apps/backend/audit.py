"""安全日志：只写内部账号ID、动作与结果，按UTC日期轮转，不保存凭据或请求体。"""

import logging
from datetime import date, datetime, timedelta, timezone
from logging.handlers import TimedRotatingFileHandler
import os
from pathlib import Path
import time


LOG_DIRECTORY = Path(__file__).resolve().parent / "logs"
logger = logging.getLogger("service_booking.security")
logger.propagate = False
logger.setLevel(logging.INFO)


class PrivateLogHandler(TimedRotatingFileHandler):
    """Linux日志文件按0600创建；Windows文件权限继承所属目录的NTFS权限。"""

    # 打开私有日志文件：用于首次写入和轮转后新文件创建，避免Linux默认权限过宽。
    def _open(self):
        descriptor = os.open(self.baseFilename, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        return os.fdopen(descriptor, self.mode, encoding=self.encoding, errors=self.errors)

    # 确定应清理的归档：只识别本日志的日期文件，补充七天时限，避免稀疏写入无限留存。
    def getFilesToDelete(self):
        expired = set(super().getFilesToDelete())
        base = Path(self.baseFilename)
        cutoff = datetime.now(timezone.utc).date() - timedelta(days=7)
        for path in base.parent.glob(base.name + ".*"):
            try:
                log_date = date.fromisoformat(path.name.removeprefix(base.name + "."))
            except ValueError:
                continue
            if log_date <= cutoff and path.is_file() and not path.is_symlink():
                expired.add(str(path))
        return sorted(expired)


# 初始化安全日志：应用或维护命令启动时调用，导入模块不会创建文件。
def configure_logging() -> Path:
    close_logging()
    LOG_DIRECTORY.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name == "posix":
        LOG_DIRECTORY.chmod(0o700)
    # 已有当前日志超过七天未更新时也清理；路径固定，不扫描其他业务或备份文件。
    current = LOG_DIRECTORY / "security.log"
    if current.is_file() and not current.is_symlink() and current.stat().st_mtime < time.time() - 7 * 86400:
        current.unlink()
    handler = PrivateLogHandler(
        current, when="midnight", backupCount=7,
        utc=True, encoding="utf-8", delay=False,
    )
    # 启动及日志轮转时清理过期归档。失败时关闭未注册的日志句柄。
    try:
        for filename in handler.getFilesToDelete():
            Path(filename).unlink()
    except OSError:
        handler.close()
        raise
    formatter = logging.Formatter("%(asctime)sZ %(message)s")
    formatter.converter = time.gmtime
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    return Path(handler.baseFilename)


# 释放日志句柄：用于应用关闭和测试清理，避免重复注册或Windows文件占用。
def close_logging():
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)


# 写入最小操作事件：认证业务只传固定动作、结果及内部ID，不传密码或异常正文。
def record(action: str, actor_id: int | None, target_id: int | None, result: str):
    logger.info("action=%s actor_id=%s target_id=%s result=%s", action, actor_id, target_id, result)

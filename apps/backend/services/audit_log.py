"""后台日志读取：解析现有安全日志，按北京时间和白名单筛选后分页。"""

from datetime import date, datetime, timedelta, timezone
from heapq import nlargest
import re

import audit
from schemas.audit_log import AuditLogRead
from schemas.response import PageData


BEIJING = timezone(timedelta(hours=8))
ACTION_CATEGORIES = {
    "login": "login", "logout": "login", "wechat_login": "login",
    "wechat_logout": "login", "token_check": "login",
    "create_user": "account", "update_access": "account", "change_password": "account",
    "reset_password": "account", "reset_password_verify": "account",
    "recover_admin": "account", "initialize_admin": "account", "account_closure": "account",
    "booking_checked_in": "booking", "booking_completed": "booking",
    "booking_store_cancelled": "booking", "booking_customer_notified": "booking",
    "booking_no_show_marked": "booking", "booking_no_show_corrected": "booking",
    "booking_restriction_released": "booking", "booking_violations_reset": "booking",
    "booking_closure_created": "booking", "booking_closure_revoked": "booking",
    "booking_customer_cancelled": "booking", "booking_rescheduled": "booking",
}
SESSION_ACTIONS = {"login", "logout", "wechat_login", "wechat_logout"}
RESULTS = {
    "success": "success", "throttled": "throttled", "denied": "denied",
    "bad_password": "denied", "bad_credentials": "denied", "invalid": "denied",
    "inactive_or_missing": "denied", "revoked": "denied",
}
LINE_PATTERN = re.compile(
    r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3})Z action=([a-z_]+) "
    r"actor_id=(None|[1-9][0-9]{0,9}) target_id=(None|[1-9][0-9]{0,9}) result=([a-z_]+)"
)
LOG_NAME = re.compile(r"security\.log(?:\.(\d{4}-\d{2}-\d{2}))?")


# 只识别安全日志既定格式，任何额外文字或未登记操作都不进入接口响应。
def parse_log_line(line):
    match = LINE_PATTERN.fullmatch(line.rstrip("\r\n"))
    if not match:
        return None
    timestamp, action, actor, target, raw_result = match.groups()
    category = ACTION_CATEGORIES.get(action)
    result = RESULTS.get(raw_result)
    if not category or not result:
        return None
    try:
        occurred_at = datetime.fromisoformat(timestamp).replace(tzinfo=timezone.utc).astimezone(BEIJING)
    except (ValueError, OverflowError):
        return None
    return AuditLogRead(
        occurred_at=occurred_at, category=category, action=action, result=result,
        actor_user_id=int(actor) if actor != "None" else None,
        target_id=int(target) if target != "None" else None,
    )


# 先按轮转日期缩小归档读取范围，再逐行筛选实际发生时间和事件。
def matching_logs(day, category, result, *, include_session_successes):
    today = datetime.now(BEIJING).date()
    cutoff = today - timedelta(days=6)
    if day is not None and not cutoff <= day <= today:
        return
    # 北京时间零点落在前一个 UTC 日期，当前日志没有日期后缀，仍逐行核对。
    archive_start = ((day or cutoff) - timedelta(days=1)).isoformat()
    archive_end = (day or today).isoformat()
    try:
        paths = sorted(audit.LOG_DIRECTORY.iterdir())
    except FileNotFoundError:
        return
    for path in paths:
        match = LOG_NAME.fullmatch(path.name)
        if match is None:
            continue
        archive_day = match.group(1)
        if archive_day and not archive_start <= archive_day <= archive_end:
            continue
        if path.is_symlink() or not path.is_file():
            continue
        try:
            with path.open(encoding="utf-8", errors="replace") as source:
                for line in source:
                    entry = parse_log_line(line)
                    if entry is None:
                        continue
                    local_day = entry.occurred_at.date()
                    if not cutoff <= local_day <= today or (day and local_day != day):
                        continue
                    if category and entry.category != category:
                        continue
                    if result and entry.result != result:
                        continue
                    if not include_session_successes and entry.result == "success" and entry.action in SESSION_ACTIONS:
                        continue
                    yield entry
        except FileNotFoundError:
            continue


# 统计筛选后的总数，只保留排序取页所需的记录。
def list_logs(day: date | None, category, result, offset, limit, *, include_session_successes=True):
    total = 0

    # 按读取顺序打破同毫秒并列，分页结果在文件不变时保持一致。
    def indexed_logs():
        nonlocal total
        for entry in matching_logs(day, category, result, include_session_successes=include_session_successes):
            total += 1
            yield (entry.occurred_at, total, entry)

    recent = nlargest(offset + limit, indexed_logs(), key=lambda row: (row[0], row[1]))
    items = [entry for _, _, entry in recent[offset:]]
    return PageData[AuditLogRead](total=total, offset=offset, limit=limit, items=items)

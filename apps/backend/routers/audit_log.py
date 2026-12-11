"""后台操作日志路由：仅已改密的管理员可读取近期操作记录。"""

from datetime import date as Date

from fastapi import APIRouter, Depends, Query, Response

from routers.dependencies import require_admin
from schemas.audit_log import AuditCategory, AuditLogRead, AuditResult
from schemas.response import ApiResponse, ERROR_RESPONSES, PageData
from services import audit_log

router = APIRouter(
    prefix="/api/admin/audit-logs", tags=["操作日志"],
    dependencies=[Depends(require_admin)], responses=ERROR_RESPONSES,
)


# 同步日志文件读取由 FastAPI 放在线程池，管理员可按日期、事件和结果筛选。
@router.get("", response_model=ApiResponse[PageData[AuditLogRead]],
            summary="查询近期操作日志（仅管理员）",
            description="管理员在 PC 后台查看近七个北京时间自然日的操作摘要，按事件时间倒序。")
def list_admin_audit_logs(
    response: Response, day: Date | None = Query(None, alias="date", description="北京时间日期"),
    category: AuditCategory | None = Query(None), result: AuditResult | None = Query(None),
    include_session_successes: bool = Query(True, description="是否包含后台和微信登录、退出成功的记录"),
    offset: int = Query(0, ge=0, le=1000000), limit: int = Query(20, ge=1, le=100),
):
    response.headers["Cache-Control"] = "no-store"
    page = audit_log.list_logs(day, category, result, offset, limit, include_session_successes=include_session_successes)
    return {"code": 0, "message": "查询成功。", "data": page}

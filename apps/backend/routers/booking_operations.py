"""运营工作台、暂停和预约限制路由，账号计次重置仅管理员。"""

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from db.connection import get_db
from models.user import User
from routers.dependencies import get_booking_admin, get_booking_staff
from schemas.booking_control import (
    ActiveRestrictionRead, BookingWorkbenchRead, ClosureRead, ClosureSave, RestrictionListRead,
    RestrictionRead, RestrictionReason, ViolationResetRead,
)
from schemas.response import ApiResponse, ERROR_RESPONSES, PageData
from services import booking_operations as operations


router = APIRouter(
    prefix="/api/admin", tags=["预约管理（管理员、运营可用）"],
    responses=ERROR_RESPONSES,
)


# PC 与小程序工作台读取预约及接单状态，PC 预约列表也使用门店日期和待处理数。
@router.get("/workbench", response_model=ApiResponse[BookingWorkbenchRead],
            summary="今日预约工作台", description="管理员、运营可用。PC 与小程序工作台查看预约和接单状态，PC 预约列表复用门店日期及待处理数。")
async def read_workbench(
    db: AsyncSession = Depends(get_db), _staff: tuple[User, str] = Depends(get_booking_staff),
):
    return {"code": 0, "message": "查询成功。", "data": await operations.workbench(db)}


# PC 与小程序工作台在接单管理弹窗确认预计区间后创建暂停。
@router.post("/closures", response_model=ApiResponse[ClosureRead], status_code=201,
             summary="暂停线上接单", description="管理员、运营可用。PC 与小程序工作台共用固定时长、今日停止和自定义暂停。")
async def save_booking_closure(
    data: ClosureSave, db: AsyncSession = Depends(get_db),
    staff: tuple[User, str] = Depends(get_booking_staff),
):
    actor, audience = staff
    row = await operations.create_closure(db, actor.id, actor.token_version, audience, data)
    return {"code": 0, "message": "暂停已设置。", "data": row}


# PC 与小程序工作台撤销所选暂停，其他有效暂停各自保留。
@router.post("/closures/{closure_id}/revoke", response_model=ApiResponse[ClosureRead],
             summary="撤销接单暂停", description="管理员、运营可用。PC 或小程序工作台撤销所选暂停，按剩余区间重新读取接单状态。")
async def revoke_booking_closure(
    closure_id: int = Path(ge=1), db: AsyncSession = Depends(get_db),
    staff: tuple[User, str] = Depends(get_booking_staff),
):
    actor, audience = staff
    row = await operations.revoke_closure(db, actor.id, actor.token_version, audience, closure_id)
    return {"code": 0, "message": "暂停已处理。", "data": row}


# 管理员点开顾客限制区，读取当前有效的限制和滚动违规次数。
@router.get("/users/{user_id}/restrictions", response_model=ApiResponse[RestrictionListRead],
            summary="查询顾客预约限制（仅管理员）", description="用于 PC 账号管理的「预约违规」弹框。回显当前计次、有效限制的到期时间及触发预约。")
async def list_booking_restrictions(
    user_id: int = Path(ge=1), db: AsyncSession = Depends(get_db),
    _staff: tuple[User, str] = Depends(get_booking_admin),
):
    data = await operations.list_customer_restrictions(db, user_id)
    return {"code": 0, "message": "查询成功。", "data": data}


# 小程序工作台和 PC「预约管理 → 预约限制」按顾客昵称或编号查当前生效的限制。
@router.get("/restrictions", response_model=ApiResponse[PageData[ActiveRestrictionRead]],
            summary="查询当前有效的预约限制", description="管理员、运营可用。小程序和 PC 预约限制列表可先搜索顾客，再按到期时间、限制编号升序分页。")
async def list_active_booking_restrictions(
    response: Response, offset: int = Query(0, ge=0, le=1000000), limit: int = Query(20, ge=1, le=100),
    keyword: str = Query("", max_length=50, description="昵称包含文本或顾客账号编号，空白表示不筛选。"),
    db: AsyncSession = Depends(get_db), _staff: tuple[User, str] = Depends(get_booking_staff),
):
    response.headers["Cache-Control"] = "no-store"
    data = await operations.list_active_restrictions(db, offset, limit, keyword.strip())
    return {"code": 0, "message": "查询成功。", "data": data}


# 小程序和 PC 预约限制列表填写依据后解除指定限制，原计次保留。
@router.post("/restrictions/{restriction_id}/release", response_model=ApiResponse[RestrictionRead],
             summary="提前解除预约限制", description="管理员、运营可用。小程序和 PC 预约限制列表中仅解除所选限制，后续新违规仍按窗口判断。")
async def release_booking_restriction(
    data: RestrictionReason, restriction_id: int = Path(ge=1), db: AsyncSession = Depends(get_db),
    staff: tuple[User, str] = Depends(get_booking_staff),
):
    actor, audience = staff
    result = await operations.release_restriction(db, actor.id, actor.token_version, audience, restriction_id, data.reason)
    return {"code": 0, "message": "限制已处理。", "data": result}


# 管理员在 PC「账号管理 → 预约违规」弹框填写原因并确认，顾客从操作时间重新计次。
@router.post("/users/{user_id}/booking-violations/reset", response_model=ApiResponse[ViolationResetRead],
             summary="重置顾客预约违规计次（仅管理员）", description="用于 PC 账号管理的预约违规重置确认。变更计次起点并解除当前有效限制，保留历史预约。")
async def reset_booking_violations(
    data: RestrictionReason, user_id: int = Path(ge=1), db: AsyncSession = Depends(get_db),
    staff: tuple[User, str] = Depends(get_booking_admin),
):
    actor, audience = staff
    result = await operations.reset_customer_violations(db, actor.id, actor.token_version, audience, user_id, data.reason)
    return {"code": 0, "message": "预约违规计次已重置。", "data": result}

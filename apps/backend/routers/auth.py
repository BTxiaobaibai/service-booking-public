"""后台认证接口：校验后台账号密码，并通过JWT查询当前账号。"""

from error_codes import BusinessError, InputError
from services import profile as profile_service

from fastapi import APIRouter, Depends
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession

from config.app_config import ACCESS_TOKEN_EXPIRE_MINUTES
from db.connection import get_db
from schemas.response import ApiResponse, ERROR_RESPONSES
from models.user import User
from routers.dependencies import get_current_user
from schemas.auth import PasswordChange, TokenResponse, CurrentUserRead
from services import auth as auth_service
from security import (
    create_access_token, normalize_username, require_jwt_config, validate_password,
)


router = APIRouter(responses=ERROR_RESPONSES,
    prefix="/api/admin/auth", tags=["后台登录"],
)


# 处理后台登录：接收表单、校验账号密码及后台资格，成功后签发JWT。
# 使用场景：PC后台登录页、Swagger授权框；需已开通用户名密码的管理员或运营账号。
@router.post("/login", response_model=TokenResponse, summary="后台账号密码登录（管理员、运营可用）", description="使用场景：PC后台登录页、Swagger授权框；需已开通用户名密码的管理员或运营账号。")
async def login(form: OAuth2PasswordRequestForm = Depends(), db: AsyncSession = Depends(get_db)):
    """表单与Swagger授权框兼容；角色不由登录请求传入，只有当前后台账号能获令牌。"""
    require_jwt_config() # 检查签名密钥是否存在
    try:
        username = normalize_username(form.username)
        validate_password(form.password)
    except InputError as exc:
        # 自定义格式错误不附带原始输入，避免默认校验响应回显密码。
        raise BusinessError(exc.code) from None
    # 校验哈希及持久化失败计数集中到业务服务，登录表单和原有校验规则不变。
    user = await auth_service.login(db, username, form.password)
    return TokenResponse(
        access_token=create_access_token(user.id, user.token_version),
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        must_change_password=user.must_change_password,
    )


# 查询当前账号：用于登录后读取本人资料，先由get_current_user验证身份和状态。
# 使用场景：PC后台登录后读取当前账号及权限；当前只接受后台JWT。
@router.get("/me", response_model=ApiResponse[CurrentUserRead], summary="获取当前后台账号（管理员、运营可用）", description="使用场景：PC后台登录后读取当前账号及权限；当前只接受后台JWT。")
async def read_me(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """查询本人，每次重新读取数据库；响应模型排除密码哈希，不允许指定其他用户ID。"""
    data = CurrentUserRead.model_validate(user).model_dump()
    data.update(await profile_service.profile_payload(db, user))
    return {"code": 0, "message": "查询成功。", "data": data}


# 本人修改密码：临时密码账号也允许进入，成功后必须用新密码重新登录。
# 使用场景：PC后台首次改密和安全设置；修改自己的密码，成功后重新登录。
@router.post("/change-password", response_model=ApiResponse[None], summary="修改本人密码（管理员、运营可用）", description="使用场景：PC后台首次改密和安全设置；修改自己的密码，成功后重新登录。")
async def change_password(data: PasswordChange, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await auth_service.change_password(db, user.id, user.token_version, data.old_password.get_secret_value(), data.new_password.get_secret_value())
    return {"code": 0, "message": "密码已修改，请使用新密码重新登录。", "data": None}


# 真正退出登录：由服务器作废此账号所有旧JWT，Swagger的Logout按钮本身不会调用此接口。
# 使用场景：PC后台退出按钮；撤销该账号所有旧JWT，Swagger自身的Logout按钮不会代为调用。
@router.post("/logout", response_model=ApiResponse[None], summary="退出后台登录（管理员、运营可用）", description="使用场景：PC后台退出按钮；撤销该账号所有旧JWT，Swagger自身的Logout按钮不会代为调用。")
async def logout(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await auth_service.logout(db, user.id, user.token_version)
    return {"code": 0, "message": "已退出，此账号所有设备需要重新登录。", "data": None}

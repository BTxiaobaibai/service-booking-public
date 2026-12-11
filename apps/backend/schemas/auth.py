"""登录响应模型：只返回令牌或必要用户资料，不向客户端返回密码哈希。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from error_codes import ErrorCode, InputError
from schemas.media import MediaRead


class TokenResponse(BaseModel):
    """登录成功返回Bearer令牌；expires_in以秒表示有效期。"""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    must_change_password: bool


class UserRead(BaseModel):
    """响应白名单：即使ORM对象含password_hash，也不会序列化该字段。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str | None
    role: Literal["customer", "operator", "admin"]
    is_active: bool
    must_change_password: bool


class CurrentUserRead(UserRead):
    """本人读取才扩展显示名称和头像；账号管理列表保持原白名单。"""

    display_name: str | None = None
    avatar: MediaRead | None = None


class PasswordChange(BaseModel):
    """本人改密输入：身份来自JWT，不接收另一个user_id；SecretStr避免调试打印明文。"""

    model_config = ConfigDict(extra="forbid")
    old_password: SecretStr = Field(max_length=128)
    new_password: SecretStr = Field(max_length=128)


class WechatLogin(BaseModel):
    """微信登录输入：只接收临时code，不接受用户ID、OpenID或角色；打印模型时隐藏凭证。"""

    model_config = ConfigDict(extra="forbid")
    code: SecretStr = Field(min_length=1, max_length=512, description="开发者工具或小程序uni.login取得的新code，只能兑换一次")


# 最终注销确认：复用微信临时码的校验与脱敏，确认字段只接受JSON的true。
class WechatAccountClosure(WechatLogin):
    confirm: Literal[True]

    # 拒绝字符串、数字和false，只有二次确认才允许提交注销。
    @field_validator("confirm", mode="before")
    @classmethod
    def require_confirmation(cls, value):
        if value is not True:
            raise InputError(ErrorCode.OPTION_INVALID, field="注销确认", options="已确认")
        return value


class WechatTokenResponse(BaseModel):
    """微信登录结果：使用普通成功外层；不返回微信身份、session_key或后台改密标记。"""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class WechatUserRead(BaseModel):
    """当前微信账号白名单：附带脱敏联系电话，角色只用于页面展示。"""

    model_config = ConfigDict(from_attributes=True)
    id: int
    display_name: str | None = None
    role: Literal["customer", "operator", "admin"]
    is_active: bool
    booking_phone_masked: str | None = None
    booking_restricted_until: str | None = None

    # 头像对象较长，统一放在基础资料之后。
    avatar: MediaRead | None = None

"""账号管理请求：定义管理员创建账号、设置运营角色和启停状态的输入。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from schemas.auth import UserRead


class UserListItem(UserRead):
    """管理员账号列表包括微信登录标记和脱敏预约联系电话。"""

    display_name: str | None = Field(description="用户当前昵称，尚未设置为null")
    has_wechat_identity: bool = Field(description="账号已保存微信OpenID，仅返回是否存在")
    booking_phone_masked: str | None = Field(description="当前预约联系电话，仅前三位和后四位，未填写为null")


class UserCreate(BaseModel):
    """只接收用户名、密码和普通/运营角色；禁止指定ID、密码哈希或管理员角色。"""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(description="3至32位字母、数字或下划线，保存时统一小写")
    # SecretStr隐藏对象打印中的密码；实际长度校验及哈希沿用security中的函数。
    password: SecretStr = Field(description="15至128个字符，不去空格或改变大小写")
    role: Literal["customer", "operator"] = Field(default="customer", description="运营填operator，普通账号填customer")


class UserAccessUpdate(BaseModel):
    """角色和启停分别可选，省略保留；字段白名单和严格布尔校验继续生效。"""

    model_config = ConfigDict(extra="forbid")

    # customer表示收回后台权限，operator表示授予运营权限；本接口不能创建管理员。
    role: Literal["customer", "operator"] = Field(default_factory=lambda: None, description="省略保留原角色")
    is_active: bool = Field(default_factory=lambda: None, strict=True, description="省略保留原状态；true启用，false停用整个账号")


class PasswordReset(BaseModel):
    """管理员重置输入：重新验证管理员本人的密码，再为目标设置临时密码。"""

    model_config = ConfigDict(extra="forbid")
    admin_password: SecretStr = Field(max_length=128)
    temporary_password: SecretStr = Field(max_length=128, description="目标账号临时密码，登录后须修改")

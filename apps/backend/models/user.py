"""账号模型：映射最小用户表，保存登录凭据、固定角色和启用状态。"""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, String, UniqueConstraint, false, true
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base


# with_variant按数据库选择比较规则：MySQL标识区分大小写，SQLite测试使用默认二进制比较。
wechat_identity_type = String(128).with_variant(String(128, collation="utf8mb4_bin"), "mysql")


class User(Base):
    """一个实例对应一个内部用户；角色不是MySQL连接账号的数据库权限。"""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('customer', 'operator', 'admin')", name="ck_users_role"),
        UniqueConstraint("username", name="uq_users_username"),
        UniqueConstraint("wechat_appid", "wechat_openid", name="uq_users_wechat_app_openid"),
        # 本实例只关联一个微信开放平台；多个NULL允许存在，已知UnionID不能重复绑定。
        UniqueConstraint("wechat_unionid", name="uq_users_wechat_unionid"),
        CheckConstraint("token_version >= 0 AND login_failed_count >= 0", name="ck_users_security_counts"),
        # 注销后重新注册必须取得新编号，SQLite也不能复用旧JWT的sub。
        {"sqlite_autoincrement": True},
    )

    # 内部主键稳定不变；用户名不是主键，后续预约等业务关联此id。
    id: Mapped[int] = mapped_column(primary_key=True)
    # NULL表示尚未开通密码登录；后台账号初始化必须同时提供用户名和密码。
    username: Mapped[str | None] = mapped_column(String(32))
    # 显示名称用于页面展示，可与登录名不同；旧账号升级后为空。
    display_name: Mapped[str | None] = mapped_column(String(50))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    # 微信身份由后端核验后写入；原密码账号为NULL，不自动与微信账号合并。
    wechat_appid: Mapped[str | None] = mapped_column(wechat_identity_type)
    wechat_openid: Mapped[str | None] = mapped_column(wechat_identity_type)
    # 能获取则补存；未返回时保留原值，不把缺少UnionID视为登录失败。
    wechat_unionid: Mapped[str | None] = mapped_column(wechat_identity_type)
    # 当前预约联系电话只用于联系；修改后不追改任何已存在的预约快照。
    booking_phone: Mapped[str | None] = mapped_column(String(32))
    # 默认普通用户，客户端不能自行指定管理员；角色仅在受控入口设置。
    role: Mapped[str] = mapped_column(String(16), default="customer", server_default="customer")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # 新建/重置的临时密码要先改密；已有账号及本人初始化的管理员默认无需强制改密。
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    token_version: Mapped[int] = mapped_column(default=0, server_default="0")
    login_failed_count: Mapped[int] = mapped_column(default=0, server_default="0")
    # 统一保存后端生成的无时区UTC时间，不接受客户端指定冷却时刻。
    login_window_started_at: Mapped[datetime | None] = mapped_column(DateTime)
    login_locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    # 快捷查码的独立账号额度，多个设备共用同一UTC窗口。
    check_in_lookup_window_started_at: Mapped[datetime | None] = mapped_column(DateTime().with_variant(DATETIME(fsp=6), "mysql"))
    check_in_lookup_request_count: Mapped[int] = mapped_column(default=0, server_default="0")
    # 管理员重置后只统计严格晚于此UTC时刻的违规。
    booking_violation_reset_at: Mapped[datetime | None] = mapped_column(DateTime().with_variant(DATETIME(fsp=6), "mysql"))

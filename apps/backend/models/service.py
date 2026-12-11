"""项目模型：保存养生、生活服务的介绍、标价、时长和上架状态。"""

from sqlalchemy import Boolean, CheckConstraint, ForeignKeyConstraint, Index, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.base import Base
from models.category import ServiceCategory


# 基于Base创建项目模型类，约定表名、字段类型和约束；一个实例对应一条项目记录。
class ServiceItem(Base):
    __tablename__ = "service_item"
    # 数据库约束兜底，防止绕过接口后写入负数金额或不合法的服务类型、时长。
    __table_args__ = (
        # 同一类型名称唯一，含下架项目；数据库也能阻止两个请求同时创建同名项目。
        UniqueConstraint("business_type", "name", name="uq_service_type_name"),
        ForeignKeyConstraint(
            ["category_id", "business_type"], ["service_category.id", "service_category.business_type"],
            name="fk_service_category", ondelete="RESTRICT",
        ),
        CheckConstraint("price_cent >= 0", name="ck_service_price"),
        CheckConstraint("sort_order >= 0", name="ck_service_sort_order"),
        CheckConstraint(
            "(business_type = 'life_service' AND duration_minutes IS NULL) OR "
            "(business_type = 'wellness' AND duration_minutes IS NOT NULL "
            "AND duration_minutes BETWEEN 15 AND 1440 AND duration_minutes % 15 = 0)",
            name="ck_service_type_duration",
        ),
        # 联合索引匹配公开列表常用的上架筛选、类型筛选和排序，不是另一张业务表。
        Index("ix_service_public_list", "published", "business_type", "sort_order"),
    )

    # 整数主键由数据库自增生成，创建接口不接受客户端指定id。
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    business_type: Mapped[str] = mapped_column(String(32))
    # 用分类ID关联名称；联合外键同时检查分类存在、业务类型一致，不允许误删分类。
    category_id: Mapped[int]
    # 查询项目时一起读取分类，响应访问名称时不会隐式发起异步查询。
    category: Mapped[ServiceCategory] = relationship(lazy="joined")
    description: Mapped[str] = mapped_column(Text)
    # 整数分避免浮点金额误差：9900表示99元，不代表开启在线支付。
    price_cent: Mapped[int]
    # int | None表示允许为空；生活服务不配置预约时长。
    duration_minutes: Mapped[int | None]
    # default用于ORM新增，server_default用于数据库直接插入；新项目默认不公开。
    published: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # 数值越小越靠前，相同值由查询中的id继续排序。
    sort_order: Mapped[int] = mapped_column(default=0, server_default="0")

    # 提供响应中的分类名称：统一读取分类表，分类改名后无需逐个修改项目。
    @property
    def category_name(self):
        return self.category.name

    # 提供公开列表的分类排序：读取已关联的分类资料，不在项目表重复存储。
    @property
    def category_sort_order(self) -> int:
        return self.category.sort_order

"""项目分类模型：维护名称、业务类型和展示顺序。"""

from sqlalchemy import CheckConstraint, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base


# 一条记录对应一个分类；同一业务类型不能重名，不与价格、时长建立计算关系。
class ServiceCategory(Base):
    __tablename__ = "service_category"
    __table_args__ = (
        UniqueConstraint("business_type", "name", name="uq_category_type_name"),
        # 供项目的联合外键引用，保证所选分类和项目属于同一种业务类型。
        UniqueConstraint("id", "business_type", name="uq_category_id_type"),
        CheckConstraint("business_type IN ('wellness', 'life_service')", name="ck_category_type"),
        CheckConstraint("trim(name) <> ''", name="ck_category_name"),
        CheckConstraint("sort_order >= 0", name="ck_category_sort_order"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(32))
    business_type: Mapped[str] = mapped_column(String(32))
    sort_order: Mapped[int] = mapped_column(default=100, server_default="100")

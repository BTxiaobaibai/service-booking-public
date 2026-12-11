"""分类接口数据：校验自定义名称和展示顺序，创建时确定业务类型。"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from schemas.service import ServiceType


# 名称可自由填写；去首尾空白、限制长度，拒绝换行等控制字符。
CategoryName = Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=1, max_length=32, pattern=r"^[^\x00-\x1f\x7f-\x9f]+$",
)]
CategorySortOrder = Annotated[int, Field(
    ge=0, le=2147483647, strict=True, description="数字越小越靠前，相同值按分类 ID 升序",
)]


# 分类创建输入：业务类型只在新增时指定，展示顺序默认100。
class CategoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CategoryName
    business_type: ServiceType
    sort_order: CategorySortOrder = 100


# 局部更新：缺省值仅用于标识省略，显式null仍按非空字段类型校验。
class CategoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CategoryName = Field(default_factory=lambda: None, description="省略时保留原分类名称")
    sort_order: CategorySortOrder = Field(default_factory=lambda: None, description="省略时保留原展示顺序")


# 分类列表和保存结果：返回分类资料和展示顺序。
class CategoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    name: CategoryName
    business_type: ServiceType
    sort_order: CategorySortOrder

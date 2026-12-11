"""项目接口数据：校验服务类型、整数分金额、时长和上架状态。"""

from error_codes import ErrorCode, InputError
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from schemas.media import ImageBinding, MediaRead
from schemas.response import PageData


# 业务类型仅区分养生/生活；具体分类名称在独立分类表中自由维护。
ServiceType = Literal["wellness", "life_service"]


# 项目完整字段：创建时校验，局部修改时与库内资料合并后校验。
class ServiceFields(BaseModel):
    # 清理字符串两端空白，并拒绝多传字段（例如试图指定数据库生成的id）。
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    # ge/le限制取值范围，multiple_of=15约定服务时长必须是15分钟倍数。
    name: str = Field(min_length=1, max_length=100)
    business_type: ServiceType
    # 必须选择已有分类；分类名称由分类接口维护，不能在此另填一份名称。
    category_id: int = Field(ge=1)
    description: str = Field(default="", max_length=10000)
    price_cent: int = Field(ge=0, le=2147483647, description="整数分，如9900表示99元")
    duration_minutes: int | None = Field(default=None, ge=15, le=1440, multiple_of=15)
    published: bool = False
    sort_order: int = Field(default=0, ge=0, le=2147483647)

    # 校验项目时长：用于后台新增和修改项目，检查业务分类与预约时长是否匹配。
    @model_validator(mode="after")
    def validate_duration(self):
        if self.business_type == "wellness" and self.duration_minutes is None:
            raise InputError(ErrorCode.SERVICE_DURATION_REQUIRED)
        if self.business_type == "life_service" and self.duration_minutes is not None:
            raise InputError(ErrorCode.LIFE_SERVICE_DURATION_INVALID)
        return self


# 新建项目输入：完整业务字段与可选图片关联。
class ServiceSave(ServiceFields):
    # model_fields_set区分未提交和明确清空；原客户端可以继续只提交业务字段。
    cover_media_id: int | None = Field(default=None, ge=1)
    poster_media_id: Annotated[StrictInt, Field(ge=1)] | None = Field(
        default=None, description="项目海报：省略保留，null清空，传已上传的项目详情图片编号。",
    )
    detail_images: list[ImageBinding] = Field(default_factory=list)


# 局部编辑输入：只放宽省略，显式null仍由原字段类型校验。
class ServiceUpdate(ServiceSave):
    name: str = Field(default_factory=lambda: None, min_length=1, max_length=100, description="省略保留原名称")
    business_type: ServiceType = Field(default_factory=lambda: None, description="省略保留原业务类型")
    category_id: int = Field(default_factory=lambda: None, ge=1, description="省略保留原分类")
    price_cent: int = Field(default_factory=lambda: None, ge=0, le=2147483647, description="省略保留原价格，单位为分，0有效")

    # 单字段编辑尚缺库内资料，时长联动交给行锁内的完整模型校验。
    @model_validator(mode="after")
    def validate_duration(self):
        return self


# 项目响应基础资料：从项目和已加载的分类提取字段。
class ServiceResponseFields(ServiceFields):
    model_config = ConfigDict(from_attributes=True)
    id: int
    category_name: str


# 项目响应：列表只加载封面，详情再加载详情图。
class ServiceRead(ServiceResponseFields):
    cover: MediaRead | None = None
    detail_images: list[MediaRead] = Field(default_factory=list)


# 项目详情在原有图片之外返回可选海报，列表和首页预览保持原响应。
class ServiceDetailRead(ServiceRead):
    poster: MediaRead | None = Field(default=None, description="项目单张海报，无图时为null。")


# 公开目录项目：额外返回分类排序供目录按分类分组，项目排序仍用sort_order。
class PublicServiceListItem(ServiceResponseFields):
    category_sort_order: int = Field(description="所属分类的排序值，越小越靠前")
    cover: MediaRead | None = None
    detail_images: list[MediaRead] = Field(default_factory=list)


# 公开目录查询：保留分页字段，limit为空表示未限制本次返回条数。
class PublicServiceListData(PageData[PublicServiceListItem]):
    limit: int | None

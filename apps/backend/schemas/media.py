"""图片接口数据：文件只通过media_id关联，读取时附带临时URL及到期时间。"""

from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_serializer


class ImageBinding(BaseModel):
    """表单中的一张项目图片；数组顺序决定排序，不接受Bucket、Key或上传者。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    media_id: int = Field(ge=1)
    caption: str = Field(default="", max_length=255)
    is_visible: bool = True


class StoreImageBinding(ImageBinding):
    """门店表单增加展示分区；只有logo是单图，其余分区可排序。"""

    usage_location: Literal["logo", "exterior", "environment", "certificate", "poster"]


class DisplayImage(BaseModel):
    """按展示位置签发的轻量图片地址。"""

    url: str
    expires_at: datetime


class MediaRead(BaseModel):
    """文件响应白名单：不单独返回上传者、存储定位和清理错误；临时URL会包含必要访问路径。"""

    media_id: int
    url: str
    expires_at: datetime
    mime_type: str
    byte_size: int
    width_px: int
    height_px: int
    usage_location: str | None = None
    group_sort_order: int = 0
    caption: str = ""
    is_visible: bool = True
    display_image: DisplayImage | None = None


class ProfileSave(BaseModel):
    """本人显示名称输入；登录名、角色及微信标识不属于普通资料。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    display_name: str = Field(min_length=1, max_length=50)


class ProfileRead(BaseModel):
    """两端资料保存结果：头像与显示名称共用结构，账号身份仍分别鉴权。"""

    id: int
    display_name: str | None
    avatar: MediaRead | None = None

# 管理查询沿用当前数据库取值；旧上传接口purpose和关联kind不在本轮改名。
UploadPurpose = Literal["avatar", "store_logo", "store_gallery", "service_cover", "service_detail"]
FileStatus = Literal["uploading", "ready", "deleting", "deleted"]


class MediaUsageRead(BaseModel):
    """管理员查看一处关联；只返回内部对象编号和位置，不带联系方式或微信身份。"""

    resource_type: Literal["user", "store", "service"] = Field(description="关联对象：用户、门店或服务项目")
    resource_id: int = Field(description="对应对象的内部编号，不是图片编号")
    usage_location: Literal["avatar", "logo", "exterior", "environment", "certificate", "poster", "cover", "detail", "service_poster"] = Field(
        description="使用位置：头像、Logo、门头、环境、资质、门店宣传图、封面、项目详情图或项目海报")


class MediaAdminRead(BaseModel):
    """管理列表白名单：仅数据库元数据，不调用OSS生成地址，不返回Bucket/Key或原始错误。"""

    media_id: int = Field(description="图片编号，可交给已有DELETE接口")
    upload_purpose: UploadPurpose = Field(description="上传时登记的用途")
    file_status: FileStatus = Field(description="文件状态；ready是否在用还需看关联")
    uploaded_by_user_id: int | None = Field(description="上传账号的内部编号；账号已注销时为空")
    created_at: datetime = Field(description="文件登记时间，响应明确标注UTC")
    unreferenced_since: datetime | None = Field(description="未被使用的起算时间；在用时为null")
    usage_count: int = Field(description="当前关联数量，隐藏图片也计入")
    can_delete: bool = Field(description="当前是否可尝试删除；DELETE仍会加锁重查，结果以删除请求为准")
    cleanup_reason: str | None = Field(description="已登记的安全清理说明，不包含厂商异常原文")
    usages: list[MediaUsageRead] = Field(description="关联清单；未使用时为空数组")

    # 将数据库的UTC时间写明时区：仅管理查询使用，不改变原有图片响应结构。
    @field_serializer("created_at", "unreferenced_since")
    def serialize_utc(self, value):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()

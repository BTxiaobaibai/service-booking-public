"""图片模型：文件记录定位OSS对象，使用记录关联用户、门店和项目，禁止悬空引用。"""

from datetime import datetime
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column
from db.base import Base


class MediaAsset(Base):
    """一行是一份实际文件；状态控制上传、引用和删除，不保存密钥或临时URL。"""

    __tablename__ = "media_asset"
    __table_args__ = (
        UniqueConstraint("bucket_name", "object_key", name="uq_media_object"),
        CheckConstraint("file_status IN ('uploading','ready','deleting','deleted')", name="ck_media_file_status"),
        CheckConstraint("upload_purpose IN ('avatar','store_logo','store_gallery','service_cover','service_detail')", name="ck_media_upload_purpose"),
        CheckConstraint("byte_size > 0 AND width_px > 0 AND height_px > 0", name="ck_media_pixel_dimensions"),
        Index("ix_media_cleanup", "file_status", "unreferenced_since", "id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    # Bucket也登记下来，避免以后更换配置后误删另一个桶中的同名对象。
    bucket_name: Mapped[str] = mapped_column(String(63))
    object_key: Mapped[str] = mapped_column(String(255))
    uploaded_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    upload_purpose: Mapped[str] = mapped_column(String(32))
    mime_type: Mapped[str] = mapped_column(String(32))
    byte_size: Mapped[int]
    width_px: Mapped[int]
    height_px: Mapped[int]
    # uploading先登记再上传；ready允许绑定；deleting禁止新绑定，删除失败保持此状态。
    file_status: Mapped[str] = mapped_column(String(16), default="uploading")
    created_at: Mapped[datetime] = mapped_column(DateTime)
    # 有引用时为NULL；没有引用时记录起点，清理未保存表单时按它计算保留时间。
    unreferenced_since: Mapped[datetime | None] = mapped_column(DateTime)
    # 只记录安全错误类别，不存SDK原异常、签名URL或凭据。
    cleanup_reason_code: Mapped[str | None] = mapped_column(String(32))


class MediaUsage(Base):
    """一行是一处图片使用；三个归属外键恰好一个有值，单图固定position=0。"""

    __tablename__ = "media_usage"
    __table_args__ = (
        CheckConstraint("(user_id IS NOT NULL) + (store_id IS NOT NULL) + (service_id IS NOT NULL) = 1", name="ck_media_one_owner"),
        CheckConstraint(
            "(user_id IS NOT NULL AND usage_location = 'avatar') OR "
            "(store_id IS NOT NULL AND usage_location IN ('logo','exterior','environment','certificate','poster')) OR "
            "(service_id IS NOT NULL AND usage_location IN ('cover','detail','service_poster'))", name="ck_media_usage_location",
        ),
        CheckConstraint("group_sort_order >= 0 AND (usage_location NOT IN ('avatar','logo','cover','service_poster') OR group_sort_order = 0)", name="ck_media_group_sort_order"),
        UniqueConstraint("user_id", "usage_location", "group_sort_order", name="uq_media_user_slot"),
        UniqueConstraint("store_id", "usage_location", "group_sort_order", name="uq_media_store_slot"),
        UniqueConstraint("service_id", "usage_location", "group_sort_order", name="uq_media_service_slot"),
        Index("ix_media_reference", "media_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    media_id: Mapped[int] = mapped_column(ForeignKey("media_asset.id", ondelete="RESTRICT"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    store_id: Mapped[int | None] = mapped_column(ForeignKey("store_profile.id", ondelete="RESTRICT"))
    service_id: Mapped[int | None] = mapped_column(ForeignKey("service_item.id", ondelete="RESTRICT"))
    # kind区分页面位置；门店多种图片共用store/gallery前缀，分类变化无需搬文件。
    usage_location: Mapped[str] = mapped_column(String(32))
    group_sort_order: Mapped[int]
    caption: Mapped[str] = mapped_column(String(255), default="")
    is_visible: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

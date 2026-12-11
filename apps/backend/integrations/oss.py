"""阿里云OSS对接：只负责外部存储，不修改业务数据库。

调用顺序：路由核验身份 → services/media登记文件 → 本模块put_object → OSS保存字节。
保存表单时services/media关联media_id；查询时signed_urls生成短期地址，由前端直接读取OSS。
Bucket来自部署配置/文件登记，Key来自后端UUID规则，data是校验后的真实图片字节。
SDK上传成功不会自动更新用户或项目；数据库提交也不能自动撤销OSS操作，所以两者分开处理。
"""

import logging
import re
from datetime import timedelta
from urllib.parse import urlsplit

import alibabacloud_oss_v2 as oss
import alibabacloud_oss_v2.aio as oss_aio

from config import app_config
from error_codes import BusinessError, ErrorCode

logger = logging.getLogger(__name__)
# SDK调试日志可能含签名地址；本模块只记录动作和安全错误码，不打印原始异常。
logging.getLogger("alibabacloud_oss_v2").setLevel(logging.WARNING)


# 检查部署配置：上传和签名之前调用；没有图片的旧业务不调用这里。
def require_oss_config():
    values = (app_config.OSS_ACCESS_KEY_ID, app_config.OSS_ACCESS_KEY_SECRET,
              app_config.OSS_REGION, app_config.OSS_BUCKET_NAME)
    if any(not value or value != value.strip() for value in values):
        raise BusinessError(ErrorCode.OSS_NOT_CONFIGURED)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", app_config.OSS_BUCKET_NAME):
        raise BusinessError(ErrorCode.OSS_NOT_CONFIGURED)
    if not re.fullmatch(r"[a-z0-9-]+", app_config.OSS_REGION):
        raise BusinessError(ErrorCode.OSS_NOT_CONFIGURED)
    endpoint = app_config.OSS_ENDPOINT
    if app_config.OSS_USE_CNAME and not endpoint:
        raise BusinessError(ErrorCode.OSS_NOT_CONFIGURED)
    if endpoint:
        parsed = urlsplit(endpoint)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or parsed.password or parsed.query or parsed.fragment or parsed.path not in ("", "/")):
            raise BusinessError(ErrorCode.OSS_NOT_CONFIGURED)


# 创建SDK配置：项目app_config读取.env，sdk_config按SDK需要的字段接收这些值。
def sdk_config():
    require_oss_config()
    config = oss.config.load_default()
    config.region = app_config.OSS_REGION
    # Static表示这一组值由调用方提供，不是在源码中硬编码真实凭据。
    config.credentials_provider = oss.credentials.StaticCredentialsProvider(
        access_key_id=app_config.OSS_ACCESS_KEY_ID,
        access_key_secret=app_config.OSS_ACCESS_KEY_SECRET,
    )
    if app_config.OSS_ENDPOINT:
        config.endpoint = app_config.OSS_ENDPOINT.rstrip("/")
    config.use_cname = app_config.OSS_USE_CNAME
    config.connect_timeout = app_config.OSS_CONNECT_TIMEOUT_SECONDS
    config.readwrite_timeout = app_config.OSS_READ_TIMEOUT_SECONDS
    config.retry_max_attempts = 1
    return config


# 限制日志字段：只接收短标识，拒绝URL/换行并排除当前OSS凭据，不记录异常正文。
def safe_log_identifier(value):
    if not isinstance(value, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value) is None:
        return "-"
    for credential in (app_config.OSS_ACCESS_KEY_ID, app_config.OSS_ACCESS_KEY_SECRET):
        if credential and credential in value:
            return "-"
    return value


# 转换厂商错误并输出脱敏诊断：operation由本模块固定，media_id由登记服务提供，不来自前端归属。
def storage_error(error, *, operation="unknown", media_id=None):
    cause = error
    if callable(getattr(error, "unwrap", None)):
        cause = error.unwrap()
    cloud_code = getattr(cause, "code", "")
    status = getattr(cause, "status_code", None)
    configuration_error = status in (401, 403) or cloud_code in {
        "InvalidAccessKeyId", "SignatureDoesNotMatch", "AccessDenied",
        "NoSuchBucket", "PublicEndpointForbidden", "InvalidBucketName",
    }
    code = ErrorCode.OSS_NOT_CONFIGURED if configuration_error else ErrorCode.OSS_UNAVAILABLE
    # WARNING默认进入后端运行终端；只打印白名单元数据，不用str(error)、exc_info或完整请求。
    logger.warning(
        "OSS operation failed; operation=%s media_id=%s exception_type=%s "
        "cloud_error_code=%s oss_request_id=%s application_code=%s",
        operation, media_id, safe_log_identifier(type(cause).__name__),
        safe_log_identifier(cloud_code), safe_log_identifier(getattr(cause, "request_id", None)), int(code),
    )
    return BusinessError(code)


# 上传文件字节：输入是服务端已校验的bytes；调用前必须结束文件登记短事务。
async def put_object(bucket, key, data, mime_type, *, media_id=None):
    config = sdk_config()
    try:
        async with oss_aio.AsyncClient(config) as client:
            await client.put_object(oss.PutObjectRequest(
                bucket=bucket, key=key, body=data, content_type=mime_type,
                # UUID正常不会重名，这个请求头进一步阻止意外覆盖已有对象。
                forbid_overwrite=True,
            ))
    except Exception as error:
        raise storage_error(error, operation="upload", media_id=media_id) from None


# 删除已确认无引用的对象：数据库服务先标记deleting再调用，外部请求不持有数据库锁。
async def delete_object(bucket, key, *, media_id=None):
    config = sdk_config()
    try:
        async with oss_aio.AsyncClient(config) as client:
            # OSS对不存在对象的删除本身是幂等的；不请求版本删除，dev桶按未启用版本控制接入。
            await client.delete_object(oss.DeleteObjectRequest(bucket=bucket, key=key))
    except Exception as error:
        raise storage_error(error, operation="delete", media_id=media_id) from None


# 在同一个SDK客户端批量签名：存图与按需缩图共用对象Key，处理参数随GET一起签名。
async def signed_urls(assets, *, display_processes=()):
    if not assets:
        return {}
    processes_by_id = {}
    for media_id, process in display_processes:
        processes_by_id.setdefault(media_id, set()).add(process)
    config = sdk_config()
    expires = timedelta(seconds=app_config.OSS_URL_EXPIRE_SECONDS)
    result = {}
    media_id = None
    try:
        async with oss_aio.AsyncClient(config) as client:
            for asset in assets:
                media_id = asset.id
                for process in (None, *processes_by_id.get(media_id, ())):
                    signed = await client.presign(
                        oss.GetObjectRequest(bucket=asset.bucket_name, key=asset.object_key, process=process),
                        expires=expires,
                    )
                    result[media_id, process] = (signed.url, signed.expiration)
    except Exception as error:
        raise storage_error(error, operation="sign", media_id=media_id) from None
    return result

"""运行配置：加载后端目录的.env，读取并校验运行和数据库参数。"""

import os
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv


# __file__是本文件位置；parents[1]找到backend目录，避免工作目录变化导致读错文件。
# override=False保留外部环境变量优先级；utf-8-sig兼容Windows编辑器保存的BOM。
load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False, encoding="utf-8-sig")

# 未配置时按本地开发启动；服务器部署时显式设置 production。
APP_ENV = os.getenv("APP_ENV", "development")
if APP_ENV not in {"development", "test", "production"}:
    raise ValueError("APP_ENV 必须是 development、test 或 production。")

# 本地两个前端使用固定端口，localhost 与 127.0.0.1 是不同源。
origins_value = os.getenv("CORS_ORIGINS", "")
if not origins_value and APP_ENV != "production":
    origins_value = (
        "http://127.0.0.1:5173,http://localhost:5173,"
        "http://127.0.0.1:5174,http://localhost:5174"
    )
CORS_ORIGINS = [value.strip() for value in origins_value.split(",") if value.strip()] # 列表推导式，把origins_value转换成列表

# 校验CORS_ORIGINS中的链接，启动时检查来源格式，配置错误尽早报出；CORS控制浏览器跨域，不替代鉴权。
if not CORS_ORIGINS:
    raise ValueError("生产环境必须显式设置 CORS_ORIGINS。")
for origin in CORS_ORIGINS:
    parsed = urlsplit(origin)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path
        or parsed.query
        or parsed.fragment
        or "*" in origin
    ):
        raise ValueError("CORS_ORIGINS 必须是逗号分隔的完整来源，不含路径或通配符。")
    if APP_ENV == "production" and parsed.scheme != "https":
        raise ValueError("生产环境 CORS_ORIGINS 必须使用 HTTPS。")

# 账号密码填写在本地.env，不写入源码或提交到Git。
# os.getenv读取当前进程的配置，第二个参数是缺省值；端口需从字符串转成整数。
DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_NAME = os.getenv("DB_NAME", "")
DB_USER = os.getenv("DB_USER", "")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
if not 1 <= DB_PORT <= 65535:
    raise ValueError("DB_PORT 必须在1至65535之间。")

# 密钥只在本地配置；未配置时认证接口返回503，不用默认值签名、不阻断既有门店接口。
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "")
try:
    ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
except ValueError:
    raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES 必须是整数分钟。") from None
if not 1 <= ACCESS_TOKEN_EXPIRE_MINUTES <= 1440:
    raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES 必须在1至1440之间。")

# 主动登录时固定微信会话的最晚到期时间，续期沿用该时间。
try:
    WECHAT_SESSION_MAX_HOURS = int(os.getenv("WECHAT_SESSION_MAX_HOURS", "24"))
except ValueError:
    raise ValueError("WECHAT_SESSION_MAX_HOURS 必须是整数小时。") from None
if WECHAT_SESSION_MAX_HOURS < 1:
    raise ValueError("WECHAT_SESSION_MAX_HOURS 必须大于0。")

# 微信凭据只由后端读取；未填写时仅关闭微信登录，不阻断原有后台和公开接口。
WECHAT_APP_ID = os.getenv("WECHAT_APP_ID", "")
WECHAT_APP_SECRET = os.getenv("WECHAT_APP_SECRET", "")
# 独立密钥用于注销后的限期预约限制摘要，换JWT密钥时不受影响。
WECHAT_RESTRICTION_HMAC_KEY = os.getenv("WECHAT_RESTRICTION_HMAC_KEY", "")

# 时区属于部署配置；下面四项只作为门店首次初始化的初值，正常预约读取门店表。
BOOKING_TIMEZONE = os.getenv("BOOKING_TIMEZONE", "Asia/Shanghai")
try:
    BOOKING_ZONE = ZoneInfo(BOOKING_TIMEZONE)
except ZoneInfoNotFoundError:
    raise ValueError("BOOKING_TIMEZONE 无效或缺少时区数据，请使用项目Conda环境。") from None
BOOKING_DAYS_AHEAD = int(os.getenv("BOOKING_DAYS_AHEAD", "3"))
BOOKING_SLOT_MINUTES = int(os.getenv("BOOKING_SLOT_MINUTES", "15"))
BOOKING_BUFFER_MINUTES = int(os.getenv("BOOKING_BUFFER_MINUTES", "15"))
BOOKING_CAPACITY = int(os.getenv("BOOKING_CAPACITY", "2"))
if not 0 <= BOOKING_DAYS_AHEAD <= 30 or not 1 <= BOOKING_CAPACITY <= 100:
    raise ValueError("BOOKING_DAYS_AHEAD 须为0至30，BOOKING_CAPACITY 须为1至100。")
if BOOKING_SLOT_MINUTES not in {15, 30, 45, 60}:
    raise ValueError("BOOKING_SLOT_MINUTES 须为15、30、45或60。")
if not 0 <= BOOKING_BUFFER_MINUTES <= 120 or BOOKING_BUFFER_MINUTES % 15 != 0:
    raise ValueError("BOOKING_BUFFER_MINUTES 须为0至120且为15的倍数。")


# 违规和改约规则只从环境取得初始化值，运行时统一读取门店表。
LATE_CANCEL_THRESHOLD_MINUTES = int(os.getenv("LATE_CANCEL_THRESHOLD_MINUTES", "120"))
if not 0 <= LATE_CANCEL_THRESHOLD_MINUTES <= 2147483647:
    raise ValueError("LATE_CANCEL_THRESHOLD_MINUTES 须为0至2147483647的整数。")
BOOKING_VIOLATION_WINDOW_DAYS = int(os.getenv("BOOKING_VIOLATION_WINDOW_DAYS", "30"))
if not 1 <= BOOKING_VIOLATION_WINDOW_DAYS <= 36500:
    raise ValueError("BOOKING_VIOLATION_WINDOW_DAYS 须为1至36500的整数。")
BOOKING_VIOLATION_COUNT_THRESHOLD = int(os.getenv("BOOKING_VIOLATION_COUNT_THRESHOLD", "2"))
if not 1 <= BOOKING_VIOLATION_COUNT_THRESHOLD <= 2147483647:
    raise ValueError("BOOKING_VIOLATION_COUNT_THRESHOLD 须为1至2147483647的整数。")
BOOKING_RESTRICTION_DAYS = int(os.getenv("BOOKING_RESTRICTION_DAYS", "7"))
if not 1 <= BOOKING_RESTRICTION_DAYS <= 36500:
    raise ValueError("BOOKING_RESTRICTION_DAYS 须为1至36500的整数。")
MAX_RESCHEDULES = int(os.getenv("MAX_RESCHEDULES", "1"))
if not 0 <= MAX_RESCHEDULES <= 1:
    raise ValueError("MAX_RESCHEDULES 须为0至1的整数。")


# OSS只由后端使用；未填写时不阻断原服务启动，图片入口会返回明确配置错误。
OSS_ACCESS_KEY_ID = os.getenv("OSS_ACCESS_KEY_ID", "")
OSS_ACCESS_KEY_SECRET = os.getenv("OSS_ACCESS_KEY_SECRET", "")
OSS_REGION = os.getenv("OSS_REGION", "")
OSS_BUCKET_NAME = os.getenv("OSS_BUCKET_NAME", "")
# 可选自定义完整HTTPS域名；填写时SDK按CNAME访问，不再拼接Bucket前缀。
OSS_ENDPOINT = os.getenv("OSS_ENDPOINT", "")
OSS_USE_CNAME = os.getenv("OSS_USE_CNAME", "false").lower() == "true"
OSS_URL_EXPIRE_SECONDS = int(os.getenv("OSS_URL_EXPIRE_SECONDS", "600"))
# 网络等待使用部署配置：连接默认5秒，读取等待默认30秒，不代表整次上传的总时限。
try:
    OSS_CONNECT_TIMEOUT_SECONDS = int(os.getenv("OSS_CONNECT_TIMEOUT_SECONDS", "5"))
    OSS_READ_TIMEOUT_SECONDS = int(os.getenv("OSS_READ_TIMEOUT_SECONDS", "30"))
except ValueError:
    raise ValueError("OSS_CONNECT_TIMEOUT_SECONDS 和 OSS_READ_TIMEOUT_SECONDS 必须为正整数秒。") from None
if OSS_CONNECT_TIMEOUT_SECONDS <= 0 or OSS_READ_TIMEOUT_SECONDS <= 0:
    raise ValueError("OSS_CONNECT_TIMEOUT_SECONDS 和 OSS_READ_TIMEOUT_SECONDS 必须为正整数秒。")
IMAGE_MAX_BYTES = int(os.getenv("IMAGE_MAX_BYTES", "5242880"))
IMAGE_MAX_PIXELS = int(os.getenv("IMAGE_MAX_PIXELS", "20000000"))
IMAGE_GROUP_MAX_COUNT = int(os.getenv("IMAGE_GROUP_MAX_COUNT", "20"))
MEDIA_UNBOUND_TTL_HOURS = int(os.getenv("MEDIA_UNBOUND_TTL_HOURS", "24"))
if not (OSS_URL_EXPIRE_SECONDS > 0 and IMAGE_MAX_BYTES > 0 and IMAGE_MAX_PIXELS > 0
        and IMAGE_GROUP_MAX_COUNT > 0 and MEDIA_UNBOUND_TTL_HOURS > 0):
    raise ValueError("图片限制、未使用文件保留时间和签名URL有效期必须为正数。")

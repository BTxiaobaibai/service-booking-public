"""图片内容校验：识别并完整解码JPEG/PNG/WebP，限制字节和像素，移除元信息后重新编码。"""

from io import BytesIO
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

from config import app_config
from error_codes import BusinessError, ErrorCode

FORMATS = {"JPEG": ("jpg", "image/jpeg"), "PNG": ("png", "image/png"), "WEBP": ("webp", "image/webp")}


# 校验及规范化图片：由图片服务放在线程中执行，避免解码占用FastAPI事件循环。
def validate_image(data):
    if len(data) > app_config.IMAGE_MAX_BYTES:
        raise BusinessError(ErrorCode.IMAGE_TOO_LARGE, max_mb=f"{app_config.IMAGE_MAX_BYTES / 1048576:g}")
    if not data:
        raise BusinessError(ErrorCode.IMAGE_UNREADABLE)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                image_format = image.format
                if image_format not in FORMATS:
                    raise BusinessError(ErrorCode.IMAGE_FORMAT_UNSUPPORTED)
                width, height = image.size
                if width * height > app_config.IMAGE_MAX_PIXELS:
                    raise BusinessError(ErrorCode.IMAGE_PIXELS_EXCEEDED)
                # 完整解码可以发现损坏文件；只取第一帧，首发上传的是静态图片。
                image.load()
                oriented = ImageOps.exif_transpose(image)
                has_alpha = "A" in oriented.getbands() or "transparency" in oriented.info
                mode = "RGB" if image_format == "JPEG" else ("RGBA" if has_alpha else "RGB")
                # 新建像素副本不复制EXIF、文本块等元信息，保留图像显示方向。
                clean = Image.frombytes(mode, oriented.size, oriented.convert(mode).tobytes())
                output = BytesIO()
                clean.save(output, format=image_format)
                normalized = output.getvalue()
                width, height = clean.size
    except BusinessError:
        raise
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        raise BusinessError(ErrorCode.IMAGE_PIXELS_EXCEEDED) from None
    except UnidentifiedImageError:
        # 常见不支持格式按格式提示，其余伪装或损坏内容按不可读取处理。
        unsupported = data.lstrip().startswith((b"<svg", b"<?xml", b"GIF8", b"BM", b"II*", b"MM"))
        code = ErrorCode.IMAGE_FORMAT_UNSUPPORTED if unsupported else ErrorCode.IMAGE_UNREADABLE
        raise BusinessError(code) from None
    except (OSError, ValueError, SyntaxError, EOFError):
        raise BusinessError(ErrorCode.IMAGE_UNREADABLE) from None
    if len(normalized) > app_config.IMAGE_MAX_BYTES:
        raise BusinessError(ErrorCode.IMAGE_TOO_LARGE, max_mb=f"{app_config.IMAGE_MAX_BYTES / 1048576:g}")
    extension, mime_type = FORMATS[image_format]
    return normalized, extension, mime_type, width, height

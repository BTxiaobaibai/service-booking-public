"""异常处理：将现有校验与业务异常转换为安全中文响应，保留HTTP协议和运行检查例外。"""

import logging

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from config.app_config import CORS_ORIGINS
from error_codes import BusinessError, ERROR_DEFINITIONS, ErrorCode, InputError, error_message

logger = logging.getLogger(__name__)

# 框架错误类型映射；不依赖英文msg，未识别类型使用已审核兜底，不自动创建新编号。
VALIDATION_CODES = {
    "missing": ErrorCode.FIELD_REQUIRED,
    "json_invalid": ErrorCode.JSON_INVALID,
    "model_type": ErrorCode.BODY_INVALID,
    "model_attributes_type": ErrorCode.BODY_INVALID,
    "dict_type": ErrorCode.BODY_INVALID,
    "int_type": ErrorCode.INTEGER_INVALID,
    "int_parsing": ErrorCode.INTEGER_INVALID,
    "int_parsing_size": ErrorCode.INTEGER_INVALID,
    "int_from_float": ErrorCode.INTEGER_INVALID,
    "finite_number": ErrorCode.INTEGER_INVALID,
    "bool_type": ErrorCode.BOOLEAN_INVALID,
    "bool_parsing": ErrorCode.BOOLEAN_INVALID,
    "string_type": ErrorCode.STRING_INVALID,
    "string_unicode": ErrorCode.STRING_INVALID,
    "literal_error": ErrorCode.OPTION_INVALID,
    "string_too_short": ErrorCode.STRING_TOO_SHORT,
    "string_too_long": ErrorCode.STRING_TOO_LONG,
    "greater_than": ErrorCode.NUMBER_TOO_SMALL,
    "greater_than_equal": ErrorCode.NUMBER_TOO_SMALL,
    "less_than": ErrorCode.NUMBER_TOO_LARGE,
    "less_than_equal": ErrorCode.NUMBER_TOO_LARGE,
    "multiple_of": ErrorCode.MULTIPLE_INVALID,
    "string_pattern_mismatch": ErrorCode.STRING_FORMAT_INVALID,
    "extra_forbidden": ErrorCode.EXTRA_FIELD,
}
FIELD_LABELS = {
    "display_name": "显示名称", "image": "图片", "upload_purpose": "上传用途",
    "media_id": "图片编号", "images": "门店图片", "cover_media_id": "封面",
    "upload_purpose": "上传用途", "file_status": "文件状态", "is_referenced": "是否已关联",
    "detail_images": "详情图片", "caption": "图片说明", "usage_location": "使用位置", "is_visible": "图片展示状态",
    "code": "微信登录凭证", "booking_phone": "预约联系电话", "note": "预约备注",
    "username": "用户名", "password": "密码", "old_password": "原密码",
    "new_password": "新密码", "temporary_password": "临时密码", "admin_password": "管理员密码", "business_type": "业务类型",
    "category_id": "服务分类", "description": "项目描述", "price_cent": "价格",
    "duration_minutes": "服务时长", "published": "上架状态", "sort_order": "排序值",
    "introduction": "门店介绍", "address": "地址", "phone": "门店电话",
    "wechat_contact": "门店微信联系方式", "latitude": "门店纬度", "longitude": "门店经度",
    "open_time": "开门时间", "close_time": "关门时间", "booking_min_advance_minutes": "最小提前预约分钟数",
    "booking_capacity": "线上预约容量", "booking_days_ahead": "提前开放天数",
    "booking_slot_minutes": "开始时间粒度", "booking_buffer_minutes": "服务后缓冲分钟数",
    "role": "账号角色", "is_active": "启用状态", "date": "预约日期", "start_time": "预约时间",
    "request_id": "预约请求编号", "service_id": "项目编号", "user_id": "账号编号",
    "offset": "起始位置", "limit": "每页数量", "grant_type": "授权方式",
    "booking_id": "预约编号", "status": "预约状态",
    "cancellation_reason": "取消原因", "customer_notification_status": "告知状态",
    "expected_start_at": "查码时的预约开始时间", "check_in_code": "签到码", "completion_note": "完成备注", "confirm": "注销确认",
}


# 判断业务API范围：运行检查、Swagger等继续使用原有协议。
def is_business_api(request: Request) -> bool:
    return request.url.path == "/api" or request.url.path.startswith("/api/")


# 生成统一失败JSON：不接收原请求体或原始异常内容，data仅用于安全字段错误列表。
def error_response(code: ErrorCode, *, message=None, data=None, status_code=None, headers=None):
    if status_code is None:
        status_code = ERROR_DEFINITIONS[code][0]
    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content={"code": int(code), "message": message or error_message(code), "data": data},
    )


# 确定字段的页面名称：同名name按实际接口区分门店、项目和分类。
def field_label(request: Request, field) -> str:
    if field == "name":
        if "/categories" in request.url.path:
            return "分类名称"
        if request.url.path.endswith("/store"):
            return "门店名称"
        return "项目名称"
    return FIELD_LABELS.get(field, "该项")


# 转换单条请求错误：复用框架类型、位置和安全约束；不返回input、ctx或默认英文。
def convert_validation_error(request: Request, error: dict) -> dict:
    location = list(error.get("loc", ()))
    field = location[-1] if location else None
    kind = error.get("type", "")
    constraints = error.get("ctx") or {}
    source_error = constraints.get("error")
    if isinstance(source_error, InputError):
        return {"code": int(source_error.code), "loc": location, "message": str(source_error)}

    code = VALIDATION_CODES.get(kind, ErrorCode.FIELD_INVALID)
    if kind.startswith("date_"):
        code = ErrorCode.DATE_INVALID
    elif kind.startswith("time_"):
        code = ErrorCode.TIME_INVALID
    elif kind.startswith("uuid_"):
        code = ErrorCode.UUID_INVALID
    if field in {"password", "old_password", "new_password", "temporary_password", "admin_password"} and kind in {"string_too_long", "too_long"}:
        code = ErrorCode.PASSWORD_LENGTH_INVALID

    values = {"field": field_label(request, field)}
    if code == ErrorCode.FIELD_REQUIRED:
        values["action"] = "选择" if field in {"category_id", "business_type", "role", "date", "start_time"} else "填写"
    elif code == ErrorCode.STRING_TOO_LONG:
        values["max_length"] = constraints.get("max_length", "")
    elif code == ErrorCode.NUMBER_TOO_SMALL:
        values["comparison"] = "必须大于" if kind == "greater_than" else "不能小于"
        values["minimum"] = constraints.get("gt", constraints.get("ge", ""))
    elif code == ErrorCode.NUMBER_TOO_LARGE:
        values["comparison"] = "必须小于" if kind == "less_than" else "不能超过"
        values["maximum"] = constraints.get("lt", constraints.get("le", ""))
    elif code == ErrorCode.MULTIPLE_INVALID:
        values["multiple_of"] = constraints.get("multiple_of", 15)
    elif code == ErrorCode.OPTION_INVALID:
        options = {"business_type": "养生服务或生活服务", "role": "普通用户或运营"}
        values["options"] = options.get(field, "允许的选项")
    elif code == ErrorCode.STRING_FORMAT_INVALID:
        values["format_hint"] = "不能包含换行或控制字符" if field == "name" and "/categories" in request.url.path else "格式不正确，请检查"
        if field == "grant_type":
            values["format_hint"] = "只支持password"
    if code == ErrorCode.FIELD_INVALID:
        logger.warning("未识别的请求校验类型：%s", kind)
    return {"code": int(code), "loc": location, "message": error_message(code, **values)}


# 处理输入校验失败：业务API统一422，协议例外继续使用框架原处理器。
async def handle_validation_error(request: Request, exc: RequestValidationError):
    if not is_business_api(request):
        return await request_validation_exception_handler(request, exc)
    errors = []
    for error in exc.errors():
        errors.append(convert_validation_error(request, error))
    return error_response(ErrorCode.VALIDATION_FAILED, data={"errors": errors})


# 处理已明确原因的业务拒绝：保留原响应头，不重新执行事务或更改HTTP状态。
async def handle_business_error(request: Request, exc: BusinessError):
    if not is_business_api(request):
        return await http_exception_handler(request, exc)
    return error_response(exc.code, message=exc.detail, headers=exc.headers)


# 处理框架HTTP错误：识别404/405/400，其余使用批准兜底，不能直接回显未知detail。
async def handle_http_error(request: Request, exc: StarletteHTTPException):
    if not is_business_api(request):
        return await http_exception_handler(request, exc)
    code = {
        404: ErrorCode.ROUTE_NOT_FOUND,
        405: ErrorCode.METHOD_NOT_ALLOWED,
        400: ErrorCode.BODY_UNREADABLE,
    }.get(exc.status_code, ErrorCode.HTTP_ERROR)
    return error_response(code, status_code=exc.status_code, headers=exc.headers)


# 处理数据库异常：已识别约束在原业务位置标码，其余冲突409、连接或结构问题503。
async def handle_database_error(request: Request, exc: SQLAlchemyError):
    logger.warning("数据库操作失败：%s", type(exc).__name__)
    if not is_business_api(request):
        status = 409 if isinstance(exc, IntegrityError) else 503
        detail = "数据约束冲突，请刷新后检查输入。" if status == 409 else "数据库暂不可用，请检查连接配置及初始化或升级SQL是否已执行。"
        return JSONResponse(status_code=status, content={"detail": detail})
    code = ErrorCode.DATA_CONFLICT if isinstance(exc, IntegrityError) else ErrorCode.DATABASE_UNAVAILABLE
    return error_response(code)


# 记录安全故障位置：只写异常类型和文件/函数/行号，不格式化异常正文、SQL或局部变量。
def log_failure(exc: Exception):
    frames = []
    traceback = exc.__traceback__
    while traceback is not None:
        frame = traceback.tb_frame
        frames.append(f"{frame.f_code.co_filename}:{traceback.tb_lineno}:{frame.f_code.co_name}")
        traceback = traceback.tb_next
    logger.error("服务异常 type=%s frames=%s", type(exc).__name__, " => ".join(frames))


# 补充最外层500响应的跨域头：ServerErrorMiddleware在CORS外层，必须仅允许已有来源。
def add_error_cors(request: Request, response):
    origin = request.headers.get("origin")
    if origin:
        response.headers.add_vary_header("Origin")
    if origin in CORS_ORIGINS:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Expose-Headers"] = "Retry-After"
    return response


# 处理服务端响应模型错误：属于程序问题，不能伪装为用户参数422。
async def handle_response_error(request: Request, exc: ResponseValidationError):
    log_failure(exc)
    if not is_business_api(request):
        return PlainTextResponse("Internal Server Error", status_code=500)
    return error_response(ErrorCode.RESPONSE_INVALID)


# 处理未知程序错误：安全兜底500；不承诺事务未提交，不自动重试写操作。
async def handle_unexpected_error(request: Request, exc: Exception):
    log_failure(exc)
    if is_business_api(request):
        response = error_response(ErrorCode.INTERNAL_ERROR)
    else:
        response = PlainTextResponse("Internal Server Error", status_code=500)
    return add_error_cors(request, response)


# 登记应用级异常处理：每种异常由对应函数处理，业务规则和事务仍由原模块负责。
def register_exception_handlers(app: FastAPI):
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(BusinessError, handle_business_error)
    app.add_exception_handler(StarletteHTTPException, handle_http_error)
    app.add_exception_handler(SQLAlchemyError, handle_database_error)
    app.add_exception_handler(ResponseValidationError, handle_response_error)
    app.add_exception_handler(Exception, handle_unexpected_error)

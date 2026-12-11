"""响应模板：定义成功、分页和失败协议，具体业务字段继续使用原Read模型。"""

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field


# T是具体数据类型的占位符；例如ApiResponse[StoreRead]要求data符合门店响应模型。
T = TypeVar("T")


# 普通成功响应：code固定整数0，message供页面提示，data保存业务对象或None。
class ApiResponse(BaseModel, Generic[T]):
    code: Literal[0] = 0
    message: str
    data: T


# 不分页的列表数据：分类等少量记录只返回items，不增加没有用途的分页参数。
class ListData(BaseModel, Generic[T]):
    items: list[T]


# 分页数据：total是当前筛选和权限范围内的总数，offset/limit是本次查询参数。
class PageData(BaseModel, Generic[T]):
    total: int
    offset: int
    limit: int
    items: list[T]


# 单个字段错误：code表达原因，loc保留字段位置，不接收原始输入。
class FieldError(BaseModel):
    code: int = Field(ge=100000, le=999999)
    loc: list[str | int]
    message: str


# 校验错误明细：一份请求可以包含多个字段错误。
class ValidationErrorData(BaseModel):
    errors: list[FieldError]


# 普通失败外层：业务拒绝data为None，请求校验失败包含字段明细。
class ErrorResponse(BaseModel):
    code: int = Field(ge=100000, le=999999)
    message: str
    data: ValidationErrorData | None = None


# Swagger共用失败模型：真实HTTP状态不变，422不再描述旧detail格式。
ERROR_RESPONSES = {
    status: {"model": ErrorResponse, "description": description}
    for status, description in {
        400: "请求解析失败", 401: "登录凭据无效", 403: "操作未获授权",
        404: "资源或接口不存在", 405: "请求方式不支持", 409: "业务或数据冲突",
        413: "图片超过大小限制", 422: "参数或业务规则校验失败", 429: "尝试次数过多",
        500: "服务端异常", 503: "依赖服务不可用",
    }.items()
}

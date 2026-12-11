# FastAPI 契约的最小可运行样例

这个例子用一条回显请求测试新项目的 HTTP 底座。客户端提供 `name`，Pydantic 先校验。合法输入由路由返回统一成功结构，输入错误由 FastAPI 交给全局异常处理器转换。示例使用 `name` 的字符串约束与 `RequestValidationError` 的字段位置，包含完整的请求、响应和失败示例。

在临时目录把下面代码保存为 `example_app.py`。运行使用已安装的 FastAPI、Pydantic v2 和 Uvicorn，例子不需要数据库、项目源码、凭据或第三方服务。

```python
# FastAPI 示例：用真实 HTTP 入口验证成功协议、错误码和字段位置。
from enum import IntEnum
from typing import Annotated, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field


class ErrorCode(IntEnum):
    REQUEST_INVALID = 100001
    FIELD_REQUIRED = 100101
    FIELD_INVALID = 100199


class EchoInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Annotated[str, Field(min_length=1, max_length=40)]


class EchoResult(BaseModel):
    code: Literal[0] = 0
    message: str = "处理成功。"
    data: EchoInput


class FieldError(BaseModel):
    code: ErrorCode
    loc: list[str | int]
    message: str


class ValidationDetails(BaseModel):
    errors: list[FieldError]


class ErrorResponse(BaseModel):
    code: ErrorCode
    message: str
    data: ValidationDetails


app = FastAPI()


# 请求字段无效时，由 FastAPI 传入当前请求和框架异常。
@app.exception_handler(RequestValidationError)
async def handle_input_error(_request: Request, error: RequestValidationError) -> JSONResponse:
    details = []
    for item in error.errors():
        if item["type"] == "missing":
            code, message = ErrorCode.FIELD_REQUIRED, "请填写此项。"
        else:
            code, message = ErrorCode.FIELD_INVALID, "此项填写不正确。"
        details.append(FieldError(code=code, loc=list(item["loc"]), message=message))
    response = ErrorResponse(
        code=ErrorCode.REQUEST_INVALID,
        message="请检查填写内容。",
        data=ValidationDetails(errors=details),
    )
    return JSONResponse(status_code=422, content=response.model_dump(mode="json"))


# 验证输入输出契约的演示入口，data 来自调用方提交的 JSON。
@app.post("/api/echo", response_model=EchoResult, responses={422: {"model": ErrorResponse}})
async def echo(data: EchoInput) -> EchoResult:
    return EchoResult(data=data)
```

在临时目录运行以下命令，然后在浏览器打开本机端口 8000 的 `/docs`，展开 `POST /api/echo`，点击「Try it out」。

```bash
python -m uvicorn example_app:app --host 127.0.0.1 --port 8000
```

**合法入参**，预期 HTTP 200。

```json
{
  "name": "  示例  "
}
```

```json
{
  "code": 0,
  "message": "处理成功。",
  "data": {
    "name": "示例"
  }
}
```

**缺少字段**，请求体是 `{}`。预期 HTTP 422。用以下命令直接验证服务端的校验响应。

```bash
curl -i -X POST http://127.0.0.1:8000/api/echo -H "Content-Type: application/json" -d "{}"
```

```json
{
  "code": 100001,
  "message": "请检查填写内容。",
  "data": {
    "errors": [
      {
        "code": 100101,
        "loc": ["body", "name"],
        "message": "请填写此项。"
      }
    ]
  }
}
```

**非法字段值**，提交 `{"name": " "}`。预期仍是 HTTP 422，明细 `100199`、位置 `["body", "name"]`。前端可以按外层码识别校验失败，再把每条明细对到输入框。

这个样例覆盖输入、正常输出和异常映射。真实功能的业务权限、数据库、其它异常类型和生产部署通过自己的迭代验收。通用启动审核见[起步顺序与共用契约](foundation.md)。

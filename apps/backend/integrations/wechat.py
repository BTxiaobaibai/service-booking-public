"""微信服务端对接：使用后端凭据兑换临时code，只返回核验后的身份，不泄漏原始响应。"""

import logging
import re

import httpx

from config import app_config
from error_codes import BusinessError, ErrorCode


# HTTPX的INFO日志可能包含查询串中的AppSecret和code，关闭底层请求详情。
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
SESSION_URL = "https://api.weixin.qq.com/sns/jscode2session"


# 校验微信返回的身份格式：不修改大小写或内容，异常身份不能写入账号表。
def valid_identity(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value) is not None


# 用一次性code兑换微信身份：供微信登录服务调用，网络请求不持有账号事务锁。
async def exchange_code(code: str) -> tuple[str, str, str | None]:
    appid = app_config.WECHAT_APP_ID
    secret = app_config.WECHAT_APP_SECRET
    if not valid_identity(appid) or not secret or secret != secret.strip():
        raise BusinessError(ErrorCode.WECHAT_NOT_CONFIGURED)
    try:
        # 每次登录只请求微信一次；超时5秒，不自动重试可能已被消费的code。
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(SESSION_URL, params={
                "appid": appid, "secret": secret, "js_code": code,
                "grant_type": "authorization_code",
            })
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError):
        # 不回显原始异常：其中可能含请求URL、AppSecret或临时code。
        raise BusinessError(ErrorCode.WECHAT_UNAVAILABLE) from None
    if not isinstance(payload, dict):
        raise BusinessError(ErrorCode.WECHAT_UNAVAILABLE)
    error = payload.get("errcode", 0)
    if type(error) is not int:
        raise BusinessError(ErrorCode.WECHAT_UNAVAILABLE)
    if error in {40029, 40163}:
        raise BusinessError(ErrorCode.WECHAT_CODE_INVALID)
    if error in {40013, 40125, 40001, 40164}:
        raise BusinessError(ErrorCode.WECHAT_NOT_CONFIGURED)
    if error != 0:
        raise BusinessError(ErrorCode.WECHAT_UNAVAILABLE)
    openid = payload.get("openid")
    unionid = payload.get("unionid")
    if not valid_identity(openid) or (unionid is not None and not valid_identity(unionid)):
        raise BusinessError(ErrorCode.WECHAT_UNAVAILABLE)
    # session_key不持久化、不返回前端；appid由本次后端配置确定，不接受客户端指定。
    return appid, openid, unionid

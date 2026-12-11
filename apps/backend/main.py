"""后端入口：配置跨域和错误响应，注册健康、门店、项目、后台/微信认证及预约路由。"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config.app_config import CORS_ORIGINS
from db import connection
from exception_handlers import register_exception_handlers
from routers import appointment, audit_log, auth, booking_operations, category, health, media, profile, service, store, user, wechat_auth, wechat_profile
import audit


# 管理启动与关闭：启动时准备日志，关闭时释放日志和数据库连接池。
@asynccontextmanager
async def lifespan(app: FastAPI):
    # yield之前是启动阶段；这里只准备日志，不建表、不查询数据库。
    audit.configure_logging()
    try:
        # 把控制权交给FastAPI，应用开始接收请求；关闭时继续执行finally。
        yield
    finally:
        # finally保证关闭时执行清理，即使应用运行过程中出现异常。
        audit.close_logging()
        if connection.engine is not None:
            await connection.engine.dispose()


# 创建应用：Uvicorn的main:app就是加载本文件中的这个app对象。
# Swagger按使用场景显示分组，后台分组连续排列；路由匹配仍按下方注册顺序。
app = FastAPI(
    title="Service Booking API",
    version="0.1.2",
    openapi_tags=[
        {"name": "门店"},
        {"name": "服务项目"},
        {"name": "微信认证"},
        {"name": "微信个人资料"},
        {"name": "本人预约（微信顾客）"},
        {"name": "预约管理（管理员、运营可用）"},
        {"name": "后台登录"},
        {"name": "后台个人资料"},
        {"name": "门店管理"},
        {"name": "项目管理"},
        {"name": "账号管理"},
        {"name": "操作日志"},
        {"name": "基础图片"},
        {"name": "运行检查"},
    ],
    lifespan=lifespan,
)
# 注册统一异常处理器：格式化错误，不接管业务校验和事务。
register_exception_handlers(app)

# 允许已配置的网页前端跨域调用接口。
# CORS只控制浏览器的跨域访问行为，不能替代管理接口的权限检查。
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Accept", "Content-Type", "Authorization"],
    expose_headers=["Retry-After"],
)

# 注册路由：让app知道请求应该交给routers中哪个接口处理。
# router是公开查询，admin_router是受权限保护的管理接口。
app.include_router(health.router)
app.include_router(store.router)
app.include_router(store.admin_router)
# 分类固定路径先于项目动态ID路径注册。
app.include_router(category.router)
app.include_router(category.admin_router)
app.include_router(service.router)
app.include_router(service.admin_router)
# 认证和账号管理模块各自把接口集中在一个router中。
app.include_router(auth.router)
app.include_router(wechat_auth.router)
app.include_router(wechat_profile.router)
app.include_router(user.router)
app.include_router(audit_log.router)
app.include_router(appointment.router)
app.include_router(appointment.customer_router)
app.include_router(appointment.admin_router)
app.include_router(booking_operations.router)

# 基础图片和后台本人资料，微信本人入口仍在wechat_profile模块。
app.include_router(media.router)
app.include_router(profile.router)

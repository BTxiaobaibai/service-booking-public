# FastAPI 后端

负责门店、项目、预约和账号相关 API。小程序用它查询可约时段和管理本人预约，PC 后台用它维护门店资料、处理预约与管理账号。预约容量、状态流转和操作权限由后端判定。

## 技术栈

| 用途 | 技术 |
| --- | --- |
| API 服务 | Python 3.13、FastAPI、Pydantic、Uvicorn |
| 数据访问 | MySQL、SQLAlchemy 2 异步会话、aiomysql |
| 登录与鉴权 | PyJWT 签发和验证令牌，pwdlib 与 Argon2id 处理后台密码 |
| 外部服务 | HTTPX 调用微信接口，阿里云 OSS SDK 管理图片，Pillow 校验和规范化图片 |
| 开发环境 | Conda 管理 Python 和 pip，`requirements.txt` 管理应用依赖 |

## 目录结构

```text
.
├── main.py           # 创建 FastAPI 应用并注册路由
├── routers/          # 对外接口及鉴权依赖
├── schemas/          # 请求参数和响应模型
├── services/         # 预约、认证、图片等业务流程与事务
├── crud/             # 业务查询和写入操作
├── models/           # 数据库表映射
├── db/               # 数据库连接与会话
├── config/           # 环境、应用和业务配置
├── integrations/     # 微信与 OSS 对接
├── tasks/            # 注销数据与失效图片清理入口
├── sql/              # 建表与历史库升级脚本
├── tests/            # 后端回归测试与数据库专项
├── init_admin.py     # 初始化开发管理员
└── init_store.py     # 初始化门店资料
```

## 关键设计

- **创建预约**　顾客提交 `POST /api/bookings` 后，[路由](routers/appointment.py)校验身份和请求，再交给[预约服务](services/booking.py)。服务在同一事务内加锁、检查余量和保存预约，避免并发超约。同一顾客以相同请求编号和参数重试时，返回原预约。
- **检查服务状态**　`/health` 检查 API 是否存活，`/ready` 进一步检查数据库连接和当前所需的表结构。首次启动和部署更新后用 `/ready` 核对后端是否就绪。

[接口契约](../../docs/reference/api-contract-v1.md) · [数据库设计](../../docs/reference/database-design-v1.md)

## 拉取代码后本地启动

以下命令从仓库根目录开始。首次开发需准备 Conda、MySQL 和一个独立开发库。

```powershell
Set-Location apps/backend
conda env create --file environment.yml  # 首次创建环境
conda activate service-booking-dev
python -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env'
}
```

用 MySQL 客户端创建开发库，选中它并执行 [init.sql](sql/init.sql)。将 `.env` 中的数据库配置填成该开发库，微信和 OSS 配置在联调对应功能时填写。具体 MySQL 命令和参数见[Windows 本地开发](../../启动教程.md#32-windows-本地开发)。

```powershell
python init_admin.py  # 空开发库首次创建管理员
python init_store.py  # 首次准备门店数据
python -m uvicorn main:app --reload
```

打开 [Swagger](http://127.0.0.1:8000/docs)，访问 [健康检查](http://127.0.0.1:8000/health) 和 [就绪检查](http://127.0.0.1:8000/ready)。`/ready` 返回 HTTP 200 后再启动前端。

[完整启动教程](../../启动教程.md)

# FastAPI 后端

为顾客小程序与 PC 管理后台提供 API。FastAPI 负责路由和请求校验，业务规则在服务层执行，SQLAlchemy 通过异步会话读写 MySQL。

## 代码入口

| 位置 | 职责 |
| --- | --- |
| [main.py](main.py)、`routers/` | 注册路由、依赖鉴权及 HTTP 入口 |
| `schemas/`、[error_codes.py](error_codes.py) | 定义请求、响应、校验和业务错误码 |
| `services/` | 组织预约、认证、门店维护和图片流程及事务 |
| `crud/`、`models/`、`db/` | 数据访问、表映射和数据库会话 |
| `config/`、`integrations/`、`tasks/` | 运行配置、微信及 OSS 对接、维护命令 |
| [sql/init.sql](sql/init.sql)、`tests/` | 初始化及升级入口、隔离回归测试 |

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

[接口契约](../../docs/reference/api-contract-v1.md) · [数据库设计](../../docs/reference/database-design-v1.md) · [完整启动教程](../../启动教程.md)

# 应用总览

仓库内有三个独立启动的应用。小程序和 PC 后台调用同一套 FastAPI 接口，后端用 MySQL 保存业务数据，并对接微信登录和 OSS 图片。

| 应用 | 技术栈 | 职责 |
| --- | --- | --- |
| [后端](backend/README.md) | FastAPI、SQLAlchemy、MySQL | 认证授权、预约规则与状态、门店和项目管理、图片存储 |
| [微信小程序](client/README.md) | uni-app、Vue 3、Pinia | 门店与项目浏览、顾客预约、门店移动运营 |
| [PC 管理后台](admin/README.md) | Vue 3、Element Plus、Pinia | 预约处理、项目和门店维护、账号与权限管理 |

## 本地启动顺序

1. 按[后端说明](backend/README.md)准备开发库并启动 API，确认 `/ready` 返回 HTTP 200。
2. 需要测哪一端，就在该应用目录安装依赖并启动。默认本机 API 为 `http://127.0.0.1:8000`，手机真机须使用电脑的局域网地址。
3. 三端各自用应用内的 `tests/` 做回归检查。跨端联调、部署和维护按[启动教程](../启动教程.md)执行。

后端依赖以 [requirements.txt](backend/requirements.txt) 和 [environment.yml](backend/environment.yml) 为准。前端命令和依赖见[小程序 package.json](client/package.json)和[后台 package.json](admin/package.json)，版本由各自锁文件固定。业务模型见[架构设计](../docs/reference/system-architecture-design.md)，实际验收见[项目状态](../docs/status.md)。

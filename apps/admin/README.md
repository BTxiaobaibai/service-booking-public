# PC 管理后台

Vue 3、Element Plus 和 Pinia 构成的管理后台。运营人员通过工作台和预约详情处理业务，管理员还可维护门店、项目分类、账号权限和查看操作日志。

## 代码入口

| 目录或文件 | 职责 |
| --- | --- |
| `src/router/`、`src/layouts/`、`src/views/` | 管理路由、页面布局和功能页 |
| `src/api/`、`src/stores/` | HTTP 请求、登录会话和页面状态 |
| `src/components/`、[Element Plus 组件入口](src/plugins/element-plus.js) | 通用交互组件、组件注册与样式 |

## 拉取代码后本地启动

先按[后端说明](../backend/README.md)启动 API，并用开发库初始化管理员。使用 Node.js 22.13+（22.x）或 24+，从仓库根目录运行：

```powershell
Set-Location apps/admin
npm ci
npm run dev
```

打开 [PC 管理后台](http://127.0.0.1:5174)，用本机开发管理员登录。默认 API 为 `http://127.0.0.1:8000`。要连接另一套开发环境，在本应用的 `.env.development.local` 设置 `VITE_API_BASE_URL` 并重启。`npm run dev` 默认自动构建并启动游客版。发布构建和本地预览见[PC 管理后台部署](../../启动教程.md#18-pc-管理后台)和[游客演示说明](../../启动教程.md#19-pc-后台游客演示)。

## CI 与发布产物

后台 CI 对两个入口分别运行测试和构建。`npm run build` 输出 `dist`，`npm run build:tourist` 输出 `dist-tourist`。游客版独立发布并提供 `/tourist/` 路由。路由配置按[游客演示部署](../../启动教程.md#19-pc-后台游客演示)核对。测试 ECS 的两份产物由同一次 [PC 发布](../../启动教程.md#43-日常发布更新与故障定位)更新。

## 页面效果

### 预约管理

[![后台预约管理列表，展示日期筛选和预约状态](../../design/screenshots/admin-bookings.webp)](../../design/screenshots/admin-bookings.webp)

### 项目管理

[![后台项目管理列表，展示项目分类、时长与上下架入口](../../design/screenshots/admin-services.webp)](../../design/screenshots/admin-services.webp)

### 账号与权限

[![后台账号管理列表，展示登录方式、角色和启停状态](../../design/screenshots/admin-accounts.webp)](../../design/screenshots/admin-accounts.webp)

[后台前端说明](../../docs/reference/admin-frontend-notes.md) · [设计留档](../../design/README.md)

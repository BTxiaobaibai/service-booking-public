# PC 管理后台

面向门店运营和管理员。日常从工作台查看预约、签到和处理异常，也可维护门店资料、服务项目和分类。账号权限、顾客档案和操作日志由管理员负责。登录页还可进入独立的游客演示。

[预约管理截图](../../design/screenshots/admin-bookings.webp) · [项目管理截图](../../design/screenshots/admin-services.webp) · [账号与权限截图](../../design/screenshots/admin-accounts.webp)

## 技术栈

| 用途 | 技术 |
| --- | --- |
| 界面 | Vue 3、Element Plus、Sass |
| 导航与状态 | Vue Router 管理路由和访问条件，Pinia 保存会话、工作区标签和列表状态 |
| 接口请求 | Axios 统一处理鉴权和响应 |
| 开发与构建 | npm、Vite |

## 目录结构

```text
.
├── src/
│   ├── main.js        # Vue 应用入口
│   ├── router/        # 正式后台路由、角色与工作区定义
│   ├── layouts/       # 后台导航与工作区布局
│   ├── views/         # 工作台、预约、项目和账号等业务页
│   ├── components/    # 通用表单、弹框和导航组件
│   ├── plugins/       # Element Plus 组件注册
│   ├── api/           # 业务接口与 Axios 封装
│   ├── stores/        # 登录、页签和列表状态
│   └── styles/        # 主题和公共样式
├── tourist/
│   ├── main.js        # 独立的游客入口
│   ├── router.js      # 游客路由
│   ├── api/           # 基于演示数据的模拟接口
│   ├── fixtures/      # 演示数据
│   ├── tests/         # 游客版测试
│   └── vite.config.js # 游客版独立构建配置
├── tests/            # 正式后台测试
└── vite.config.js    # 正式后台构建与本地联调配置
```

## 关键设计

- **工作区和权限**　[工作区路由](src/router/workspace.js)描述每个页面的角色、侧栏入口和页签行为。路由守卫根据 Pinia 会话决定页面能否打开，后端继续校验每个业务请求的权限。
- **游客演示**　游客版复用可演示的页面组件，通过独立入口加载[演示数据与模拟接口](tourist/api/)。正式版使用[真实 API](src/api/)。两套入口各自构建和测试，游客操作只影响演示会话。

[后台前端说明](../../docs/reference/admin-frontend-notes.md) · [设计留档](../../design/README.md)

## 拉取代码后本地启动

先按[后端说明](../backend/README.md)启动 API，并用开发库初始化管理员。使用 Node.js 22.13+（22.x）或 24+，从仓库根目录运行：

```powershell
Set-Location apps/admin
npm ci
npm run dev
```

打开 [PC 管理后台](http://127.0.0.1:5174)，用本机开发管理员登录。默认 API 为 `http://127.0.0.1:8000`。要连接另一套开发环境，在本应用的 `.env.development.local` 设置 `VITE_API_BASE_URL` 并重启。`npm run dev` 默认构建并提供游客版，可从登录页进入。

### 构建与预览

正式包构建前在 `.env.production.local` 设置 `VITE_API_BASE_URL`。本地预览正式包和游客版时，先完成两项构建。

| 命令 | 用途 |
| --- | --- |
| `npm run build` | 构建正式后台，输出到 `dist/` |
| `npm run build:tourist` | 构建游客版，输出到 `dist-tourist/` |
| `npm run preview` | 在 `http://127.0.0.1:5174` 预览构建产物，游客入口位于 `/tourist/` |
| `npm run preview:tourist` | 仅预览游客版，构建后打开 `http://127.0.0.1:5176/tourist/`，无需启动后端 |

线上构建和 Nginx 配置见[PC 管理后台部署](../../启动教程.md#18-pc-管理后台)和[游客演示部署](../../启动教程.md#19-pc-后台游客演示)。测试 ECS 的两份产物由同一次 [PC 发布](../../启动教程.md#43-日常发布更新与故障定位)更新。

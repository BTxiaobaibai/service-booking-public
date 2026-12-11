# 微信小程序

uni-app、Vue 3 和 Pinia 构成的小程序端。顾客浏览项目、预约和管理本人订单，具备权限的店员可在同一个小程序进入运营工作台。

## 代码入口

| 目录或文件 | 职责 |
| --- | --- |
| [src/pages.json](src/pages.json)、`src/pages/` | 页面路由，顾客页面和运营页面 |
| `src/components/`、`src/composables/` | 页面组件、预约交互和复用逻辑 |
| `src/api/`、`src/stores/` | 请求封装、微信会话和页面状态 |
| [src/manifest.json](src/manifest.json)、`src/custom-tab-bar/` | 平台配置和微信底部导航 |

## 拉取代码后本地启动

先按[后端说明](../backend/README.md)启动 API。使用 Node.js 22.13+（22.x）或 24+，从仓库根目录运行：

```powershell
Set-Location apps/client
npm ci
npm run dev:mp-weixin
```

微信开发者工具导入当前应用的 `dist/dev/mp-weixin`。仓库默认以 `touristappid` 编译。真机登录或上传前，先编译一次，将生成的 `project.config.json` 复制到 `src/project.wx.json`，只把其中的 `appid` 改为自己的小程序 AppID，再重新编译。uni-app 会读取这个本地文件生成产物配置，AppID 与后端 `WECHAT_APP_ID` 保持一致。该文件由 Git 忽略。本机模拟器默认访问 `http://127.0.0.1:8000`。用手机连本机后端时，在本应用的 `.env.development.local` 设置 `VITE_API_BASE_URL` 为电脑的局域网地址，然后重启开发编译并重新发起真机调试。

| 命令 | 用途 |
| --- | --- |
| `npm run dev:mp-weixin` | 监听开发编译，产物位于 `dist/dev/mp-weixin` |
| `npm run dev:h5` | 在浏览器预览 H5 |
| `npm run build:mp-weixin` | 使用生产模式配置构建发布包，产物位于 `dist/build/mp-weixin` |

开发者工具打开首页和项目列表后，核对页面能读取本地后端。微信登录、真实账号和手机网络按[本机和局域网联调](../../启动教程.md#33-本机和局域网联调)验证。发布按[完整启动教程](../../启动教程.md#17-oss-与微信小程序验收)执行。

[首页截图](../../design/screenshots/miniapp-home.webp) · [预约选时](../../design/screenshots/miniapp-booking-slots.webp) · [运营工作台](../../design/screenshots/miniapp-staff-workbench.webp)

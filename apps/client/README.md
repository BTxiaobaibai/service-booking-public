# 微信小程序

顾客可浏览门店和项目、选时预约、管理个人资料和本人预约。获得运营权限的账号可以从「我的」进入工作台，查看门店预约并处理到店签到。相同源码也能运行 H5，用于本地浏览和页面联调。

[首页截图](../../design/screenshots/miniapp-home.webp) · [预约选时](../../design/screenshots/miniapp-booking-slots.webp) · [运营工作台](../../design/screenshots/miniapp-staff-workbench.webp)

## 技术栈

| 用途 | 技术 |
| --- | --- |
| 页面与跨端编译 | Vue 3、uni-app、Vite |
| 会话状态 | Pinia 管理微信登录及凭证 |
| 接口与平台能力 | `uni.request` 请求后端，微信端调用平台登录、隐私授权等能力 |
| 开发与调试 | npm、微信开发者工具、H5 浏览器 |

## 目录结构

```text
.
├── src/
│   ├── main.js         # Vue 应用入口
│   ├── App.vue         # 应用生命周期和全局样式入口
│   ├── pages.json      # 页面路由与 Tab 配置
│   ├── manifest.json   # 微信和 H5 平台配置
│   ├── pages/
│   │   ├── index/      # 首页
│   │   ├── services/   # 项目目录和详情
│   │   ├── booking/    # 确认预约和预约详情
│   │   ├── profile/    # 我的、个人资料与本人预约
│   │   ├── staff/      # 运营工作台、预约详情和限制管理
│   │   ├── store/      # 门店详情
│   │   └── legal/      # 协议页面
│   ├── custom-tab-bar/ # 微信端底部导航
│   ├── components/     # 选时卡、服务卡片和页面状态等组件
│   ├── composables/    # 页面查询、导航与图片预览
│   ├── api/            # 请求封装与业务接口
│   ├── stores/         # 微信会话
│   ├── static/         # 图标等静态资源
│   └── styles/         # 共享样式
├── tests/             # 交互与工具函数测试
└── vite.config.js     # 编译配置与 API 地址
```

## 关键设计

- **页面导航**　首页、服务和「我的」是 Tab 入口，项目详情、确认预约等页面按需进入页面栈。新增页面时在 [pages.json](src/pages.json) 注册路径。
- **公开浏览与登录**　门店和项目可直接浏览。需要账号身份的操作统一通过[微信会话](src/stores/wechat-session.js)处理登录和隐私授权，业务页面用 [API 封装](src/api/) 发送请求。
- **加载反馈**　[首页](src/pages/index/index.vue)分别加载门店和推荐项目。已有缓存时可以先显示内容，首次等待门店或推荐项目数据时显示对应区块的骨架。

## 拉取代码后本地启动

先按[后端说明](../backend/README.md)启动 API。使用 Node.js 22.13+（22.x）或 24+，从仓库根目录运行：

```powershell
Set-Location apps/client
npm ci
npm run dev:mp-weixin
```

微信开发者工具导入当前应用的 `dist/dev/mp-weixin`。本机模拟器和 H5 默认连接 `http://127.0.0.1:8000`。

- **真机登录或上传**　仓库默认以 `touristappid` 编译。先编译一次，把产物内的 `project.config.json` 复制到 `src/project.wx.json`，把其中的 `appid` 改成自己的小程序 AppID，并与后端 `WECHAT_APP_ID` 保持一致。重新编译后，本地覆盖内容会进入构建产物。`src/project.wx.json` 由 Git 忽略。
- **手机连接本机 API**　在本应用的 `.env.development.local` 中将 `VITE_API_BASE_URL` 设为电脑可达的局域网 API 地址，重启开发编译后重新开启真机调试。
- **构建发布包**　先在本应用的 `.env.production.local` 设置 `VITE_API_BASE_URL` 为已部署的 HTTPS API 地址，再运行发布构建命令。

| 命令 | 用途 |
| --- | --- |
| `npm run dev:mp-weixin` | 监听开发编译，产物位于 `dist/dev/mp-weixin` |
| `npm run dev:h5` | 在浏览器预览 H5 |
| `npm run build:mp-weixin` | 使用生产模式配置构建发布包，产物位于 `dist/build/mp-weixin` |

开发者工具打开首页和项目列表后，核对页面能读取本地后端。微信登录、真实账号和手机网络按[本机和局域网联调](../../启动教程.md#33-本机和局域网联调)验证。发布按[完整启动教程](../../启动教程.md#17-oss-与微信小程序验收)执行。

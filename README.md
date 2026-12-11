# service-booking · 单门店服务预约

面向单门店的预约系统。顾客在微信小程序浏览项目、选择时间和管理预约，店员用小程序工作台或 PC 后台处理到店签到、服务完成、取消等事项。门店管理员在 PC 后台维护项目、预约规则和账号权限。

## 项目效果

<table>
  <tr>
    <th>小程序首页</th>
    <th>预约选时</th>
    <th>运营工作台</th>
  </tr>
  <tr>
    <td><a href="design/screenshots/miniapp-home.webp"><img src="design/screenshots/miniapp-home.webp" width="230" alt="小程序首页，展示门店与推荐项目"></a></td>
    <td><a href="design/screenshots/miniapp-booking-slots.webp"><img src="design/screenshots/miniapp-booking-slots.webp" width="230" alt="小程序预约选时，展示可预约和已约满时段"></a></td>
    <td><a href="design/screenshots/miniapp-staff-workbench.webp"><img src="design/screenshots/miniapp-staff-workbench.webp" width="230" alt="小程序运营工作台，展示接单状态和今日预约"></a></td>
  </tr>
</table>

[![PC 后台预约管理，可按日期和状态筛选预约](design/screenshots/admin-bookings.webp)](design/screenshots/admin-bookings.webp)

[查看完整截图和 UI 留档](design/README.md)

## 开发入口

| 入口 | 内容 |
| --- | --- |
| [三端应用总览](apps/README.md) | 应用关系、目录职责和本地启动顺序 |
| [FastAPI 后端](apps/backend/README.md) | 后端分层、MySQL 初始化和 API 启动 |
| [微信小程序](apps/client/README.md) | uni-app 页面结构、本地编译和真机联调 |
| [PC 管理后台](apps/admin/README.md) | Vue 3 管理端、本地启动和后台页面截图 |
| [启动教程](启动教程.md) | 首次部署、日常维护和[可选 CI/CD](启动教程.md#4-可选搭建-cicd) |
| [产品需求](docs/product/prd.md) · [接口契约](docs/reference/api-contract-v1.md) | 业务规则、请求和响应示例 |
| [项目状态](docs/status.md) · [协作约定](AGENTS.md) | 实施进度、验收记录和开发约定 |
| [版本路线](docs/roadmap.md) · [维护待办](docs/backlog.md) | 各阶段的范围、验收门槛和下一步 |

## 仓库目录

```text
.
├─ .github/              # GitHub Actions 流水线与调用脚本
├─ apps/                 # 三端应用与各端的本地启动说明
│  ├─ backend/           # FastAPI、SQLAlchemy、MySQL 和外部服务对接
│  ├─ client/            # uni-app 与 Vue 3 微信小程序
│  └─ admin/             # Vue 3、Element Plus PC 管理后台
├─ design/               # 项目截图和 HTML 视觉留档
│  ├─ screenshots/       # README 共用的实际页面截图
│  └─ ui-baseline/       # 设计参考和交互对照
├─ docs/                 # 产品、技术参考、进度和待办
├─ ops/                  # ECS 发布工具和 systemd 定时维护
├─ skill/                # 可复用的 FastAPI 后端开发技能
├─ tests/                # 文档与跨端检查，各应用的测试在各端目录
├─ AGENTS.md             # 项目协作约定
└─ 启动教程.md            # 项目部署与日常运维入口
```

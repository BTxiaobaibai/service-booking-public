# 接口契约与首发路由清单

当前文档覆盖 **66 个已实现操作**和 **107 个已定义错误码**。后续候选路由单列。示例中的 ID、令牌、密码、号码、日期和文件地址均为演示值，实际请求须换成当前测试数据。带注释的请求或响应用 `jsonc` 标记，粘贴到 Swagger 前去掉注释。

业务边界见[产品需求](../product/prd.md)和[首发范围](../product/mvp.md)。测试及上线状态见[项目交接](../status.md)，数据和内部流程分别见[数据库设计](database-design-v1.md)与[架构设计](system-architecture-design.md)。

## 接口目录

| 模块 | 按场景查接口 |
| --- | --- |
| 运行检查 | [检查 API 进程](#health) · [检查数据库就绪](#ready) |
| 门店资料 | [读取公开门店](#store-public) · [读取后台门店配置](#store-get) · [保存门店配置](#store-save) |
| 服务项目与分类 | [查询公开分类](#category-public-list) · [查询后台分类](#category-admin-list) · [新增分类](#category-create) · [编辑分类](#category-update) · [删除空分类](#category-delete) · [查询公开项目列表](#service-public-list) · [读取首页养生预览](#service-home-preview) · [读取公开项目详情](#service-public-get) · [查询后台项目列表](#service-admin-list) · [创建服务项目](#service-create) · [读取后台项目详情](#service-admin-get) · [保存服务项目](#service-update) · [删除无预约的项目](#service-delete) |
| 微信登录与本人资料 | [微信登录](#wechat-login) · [续期微信登录](#wechat-renew) · [读取微信本人资料](#wechat-me) · [退出微信登录](#wechat-logout) · [检查微信顾客注销条件](#wechat-account-closure-check) · [注销微信顾客账号](#wechat-account-closure) · [保存本人预约联系电话](#wechat-phone) · [保存微信显示名称](#wechat-profile) · [上传或更换微信头像](#wechat-avatar) |
| 后台登录与本人资料 | [后台账号密码登录](#admin-login) · [读取后台本人资料](#admin-me) · [修改本人后台密码](#admin-change-password) · [退出后台登录](#admin-logout) · [保存后台显示名称](#admin-profile) · [上传或更换后台头像](#admin-avatar) |
| 账号管理 | [查询账号列表](#admin-users) · [创建后台账号](#admin-user-create) · [更新账号权限及启停](#admin-user-access) · [重置账号临时密码](#admin-user-reset) |
| 可约时间与本人预约 | [查询可预约时间](#booking-slots) · [提交本人预约](#booking-create) · [查询本人预约列表](#booking-list) · [读取本人预约详情](#booking-get) · [取消预览](#booking-cancel-preview) · [顾客取消](#booking-cancel) · [查询改约时间](#booking-reschedule-slots) · [提交改约](#booking-reschedule) |
| 门店预约管理 | [预约列表](#booking-admin-list) · [预约详情](#booking-admin-get) · [取消及补记](#booking-admin-cancel) · [快捷查码](#booking-admin-check-in-lookup) · [到店签到](#booking-admin-check-in) · [完成服务](#booking-admin-complete) · [标记爽约](#booking-admin-no-show) · [更正已标爽约](#booking-no-show-correction) |
| 今日工作台与营业控制 | [工作台](#booking-workbench) · [暂停](#booking-closure-create) · [撤销暂停](#booking-closure-revoke) |
| 顾客预约限制 | [当前有效限制](#booking-restriction-active) · [顾客限制与计次](#booking-restriction-list) · [提前解除](#booking-restriction-release) · [重置计次](#booking-violations-reset) |
| PC 顾客档案与操作日志 | [查询顾客预约历史](#customer-booking-history) · [查询顾客限制历史](#customer-restriction-history) · [查询操作日志](#admin-audit-logs) |
| 首发图片与显示名称协议 | [查询图片及关联](#media-list) · [上传门店或项目图片](#media-upload) · [删除未使用图片](#media-delete) |

[共用响应结构](#共用响应结构) · [后续候选路由](#后续候选路由) · [错误响应](#错误响应结构) · [HTTP 状态码](#http-状态码) · [错误码索引](#错误码索引)

## 使用约定

- 后台和微信令牌均放在 `Authorization: Bearer <token>`。后台密码登录的令牌在顶层，微信登录的令牌在 `data` 中。Swagger 中后台用原 OAuth 授权框，微信用 `WeChatBearer`，在微信框粘贴令牌无需加 `Bearer` 前缀。本人预约使用微信令牌。门店预约管理任选一种运营身份，使用单个请求头。
- 本机、局域网及经反向代理的请求使用同一套身份和权限规则。网页跨域来源由后端 CORS 配置控制，公网入口由部署配置管理。
- 默认值指真正省略时使用的值。表中的 `—` 表示无适用默认值。编辑省略是否保留见各字段。Query 中的 `null` 是字符串。JSON 的省略、`null`、`[]`、`""` 含义按字段填写。
- 响应按基础短字段、业务规则、长文本和图片/列表明细排列；分页为 `total → offset → limit → items`。JSON仍按字段名读取，顺序仅用于阅读。
- 前端分别读取 HTTP 状态和 JSON 内的 `code`。`code=0` 表示普通业务成功。后台登录和运行探针各用自己的成功结构。

## 1. 运行检查

<a id="health"></a>
### 检查 API 进程

`GET /health`

供启动页和进程存活探针使用。 公开，可直接调用。

**请求**

无请求体。

请求示例

```http
GET /health
```

只检查进程是否可回应。

**成功响应（HTTP 200）**

```json
{
  "status": "ok",
  "service": "service-booking-api",
  "version": "0.1.2",
  "environment": "development"
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `status` | 字符串 | 进程存活时为 `ok`。 |
| `service` | 字符串 | API 服务标识。 |
| `version` | 字符串 | 后端版本。 |
| `environment` | 枚举 | 启动环境，`development`、`test` 或 `production`。 |

常见失败

失败按 HTTP 状态判断，未预期异常可能返回 `500` 与纯文本。

<a id="ready"></a>
### 检查数据库就绪

`GET /ready`

供本机启动后或部署就绪检查使用。 公开，可直接调用。

**请求**

无请求体。

请求示例

```http
GET /ready
```

成功表示数据库连接和必要表、字段可读。空表也可以就绪。

**成功响应（HTTP 200）**

```jsonc
{
  "status": "ok",
  // 数据库连接和必要结构均通过才返回 ok。
  "database": "ok"
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `status` | 字符串 | 就绪时为 `ok`。 |
| `database` | 字符串 | 数据库连接和必要结构检查通过时为 `ok`。 |

常见失败

常见失败为 `503`，如数据库未配置、无法连接或表结构缺失。数据库约束异常映射为 `409`。这些错误可返回 `detail`，未预期的 `500` 也可能是纯文本。

## 2. 门店资料

<a id="store-public"></a>
### 读取公开门店

`GET /api/store`

供首页、门店详情及联系与导航读取公开资料。首页和门店详情共用公开外观图，预约确认页接入时也复用此接口。无需登录。

**请求**

无请求体。

请求示例

```http
GET /api/store
```

公开读取只返回允许展示的图片。首页与门店详情从 `images` 中取 `usage_location` 为 `exterior` 的图片。微信联系方式为空时禁用复制入口，坐标缺失时禁用地图入口。初始连续营业时间为07:30—21:30，以当前配置为准。`online_booking_state` 表示当前时刻的接单状态，未来时段是否可预约仍查[可预约时间](#booking-slots)。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "id": 1,
    "name": "示例门店",
    "address": "示例路 8 号",
    "phone": "000-00000000",
    "wechat_contact": "store_demo",
    "latitude": 28.1234567,
    "longitude": 112.1234567,
    "open_time": "07:30:00",
    "close_time": "21:30:00",
    "online_booking_state": "open",
    "booking_min_advance_minutes": 120,
    "booking_capacity": 2,
    "booking_days_ahead": 3,
    "booking_slot_minutes": 15,
    "booking_buffer_minutes": 15,
    "introduction": "预约到店体验",
    "images": [
      {
        "media_id": 21,
        "url": "https://media.example.com/demo/21.jpg?signature=example",
        "expires_at": "2030-01-01T02:10:00Z",
        "mime_type": "image/jpeg",
        "byte_size": 184320,
        "width_px": 960,
        "height_px": 640,
        "usage_location": "logo",
        "group_sort_order": 0,
        "caption": "门店标志",
        "is_visible": true,
        "display_image": {
          "url": "https://media.example.com/demo/21.jpg?x-oss-process=image%2Fresize%2Cl_512%2Climit_1%2Fquality%2CQ_85&signature=display-example",
          "expires_at": "2030-01-01T02:10:00Z"
        }
      },
      {
        "media_id": 22,
        "url": "https://media.example.com/demo/22.jpg?signature=example",
        "expires_at": "2030-01-01T02:10:00Z",
        "mime_type": "image/jpeg",
        "byte_size": 184320,
        "width_px": 960,
        "height_px": 640,
        "usage_location": "environment",
        "group_sort_order": 0,
        "caption": "预约等候区",
        "is_visible": true,
        "display_image": {
          "url": "https://media.example.com/demo/22.jpg?x-oss-process=image%2Fresize%2Cl_1024%2Climit_1%2Fquality%2CQ_85&signature=display-example",
          "expires_at": "2030-01-01T02:10:00Z"
        }
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `data.id` | 整数 | 门店 ID，单门店固定 `1`。 |
| `data.name` | 字符串 | 门店名称。 |
| `data.address` | 字符串 | 门店地址，未填写为 `""`。 |
| `data.phone` | 字符串 | 公开门店电话，未填写为 `""`。 |
| `data.wechat_contact` | 字符串 | 公开门店微信联系方式，未填写为 `""`。 |
| `data.latitude` | 数字或 `null` | 门店纬度，单位为度。 |
| `data.longitude` | 数字或 `null` | 门店经度，单位为度。和纬度均有值才可导航。 |
| `data.open_time` | 时间字符串 | 本地开门时间，例如 `07:30:00`。 |
| `data.close_time` | 时间字符串 | 本地关门时间，例如 `21:30:00`。 |
| `data.online_booking_state` | 枚举 | `open` 正常接单、`paused` 当前暂停、`outside_business_hours` 当前非营业时间。 |
| `data.booking_min_advance_minutes` | 整数，分钟 | 最少提前预约时长。 |
| `data.booking_capacity` | 整数 | 同时可承接的线上预约数量。 |
| `data.booking_days_ahead` | 整数，自然日 | 从当天起往后开放的天数，`0` 表示只开放当天。 |
| `data.booking_slot_minutes` | 整数，分钟 | 相邻可预约开始时刻的间隔。 |
| `data.booking_buffer_minutes` | 整数，分钟 | 服务后的占用缓冲。 |
| `data.introduction` | 字符串 | 门店介绍，未填写为 `""`。 |
| `data.images` | 图片对象数组 | 当前图片，可能为 `[]`。元素见[图片对象](#图片对象)。 |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 门店资料。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`300001`](#err-300001) | 门店尚未创建配置。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="store-get"></a>
### 读取后台门店配置

`GET /api/admin/store`

供 PC「门店管理」的门店资料、预约规则预览和表单读取当前配置及完整图片。 **已改密的管理员、运营**。使用后台 Bearer Token。

**请求**

无请求体。

请求示例

```http
GET /api/admin/store
Authorization: Bearer <后台令牌>
```

后台可读到隐藏但仍关联的图片。表单回填时，当前接单状态为只读。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "id": 1,
    "name": "示例门店",
    "address": "示例路 8 号",
    "phone": "000-00000000",
    "wechat_contact": "store_demo",
    "latitude": 28.1234567,
    "longitude": 112.1234567,
    "open_time": "07:30:00",
    "close_time": "21:30:00",
    "online_booking_state": "open",
    "booking_min_advance_minutes": 120,
    "booking_capacity": 2,
    "booking_days_ahead": 3,
    "booking_slot_minutes": 15,
    "booking_buffer_minutes": 15,
    "late_cancel_threshold_minutes": 120,
    "booking_violation_window_days": 30,
    "booking_violation_count_threshold": 2,
    "booking_restriction_days": 7,
    "max_reschedules": 1,
    "introduction": "预约到店体验",
    "images": [
      {
        "media_id": 23,
        "url": "https://media.example.com/demo/23.jpg?signature=example",
        "expires_at": "2030-01-01T02:10:00Z",
        "mime_type": "image/jpeg",
        "byte_size": 184320,
        "width_px": 960,
        "height_px": 640,
        "usage_location": "certificate",
        "group_sort_order": 0,
        "caption": "仅后台可见",
        "is_visible": false,
        "display_image": {
          "url": "https://media.example.com/demo/23.jpg?x-oss-process=image%2Fresize%2Cl_1200%2Climit_1%2Fquality%2CQ_85&signature=display-example",
          "expires_at": "2030-01-01T02:10:00Z"
        }
      },
      {
        "media_id": 22,
        "url": "https://media.example.com/demo/22.jpg?signature=example",
        "expires_at": "2030-01-01T02:10:00Z",
        "mime_type": "image/jpeg",
        "byte_size": 184320,
        "width_px": 960,
        "height_px": 640,
        "usage_location": "environment",
        "group_sort_order": 0,
        "caption": "预约等候区",
        "is_visible": true,
        "display_image": {
          "url": "https://media.example.com/demo/22.jpg?x-oss-process=image%2Fresize%2Cl_1024%2Climit_1%2Fquality%2CQ_85&signature=display-example",
          "expires_at": "2030-01-01T02:10:00Z"
        }
      },
      {
        "media_id": 21,
        "url": "https://media.example.com/demo/21.jpg?signature=example",
        "expires_at": "2030-01-01T02:10:00Z",
        "mime_type": "image/jpeg",
        "byte_size": 184320,
        "width_px": 960,
        "height_px": 640,
        "usage_location": "logo",
        "group_sort_order": 0,
        "caption": "门店标志",
        "is_visible": true,
        "display_image": {
          "url": "https://media.example.com/demo/21.jpg?x-oss-process=image%2Fresize%2Cl_512%2Climit_1%2Fquality%2CQ_85&signature=display-example",
          "expires_at": "2030-01-01T02:10:00Z"
        }
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `data.id` | 整数 | 门店 ID，单门店固定 `1`。 |
| `data.name` | 字符串 | 门店名称。 |
| `data.address` | 字符串 | 门店地址，未填写为 `""`。 |
| `data.phone` | 字符串 | 公开门店电话，未填写为 `""`。 |
| `data.wechat_contact` | 字符串 | 公开门店微信联系方式，未填写为 `""`。 |
| `data.latitude` | 数字或 `null` | 门店纬度，单位为度。 |
| `data.longitude` | 数字或 `null` | 门店经度，单位为度。和纬度均有值才可导航。 |
| `data.open_time` | 时间字符串 | 本地开门时间，例如 `07:30:00`。 |
| `data.close_time` | 时间字符串 | 本地关门时间，例如 `21:30:00`。 |
| `data.online_booking_state` | 枚举 | `open` 正常接单、`paused` 当前暂停、`outside_business_hours` 当前非营业时间。 |
| `data.booking_min_advance_minutes` | 整数，分钟 | 最少提前预约时长。 |
| `data.booking_capacity` | 整数 | 同时可承接的线上预约数量。 |
| `data.booking_days_ahead` | 整数，自然日 | 从当天起往后开放的天数，`0` 表示只开放当天。 |
| `data.booking_slot_minutes` | 整数，分钟 | 相邻可预约开始时刻的间隔。 |
| `data.booking_buffer_minutes` | 整数，分钟 | 服务后的占用缓冲。 |
| `data.late_cancel_threshold_minutes` | 整数 | 临期取消的提前量，分钟。0表示开始前均为正常取消。 |
| `data.booking_violation_window_days` | 整数 | 预约违规滚动统计窗口，天。 |
| `data.booking_violation_count_threshold` | 整数 | 预约违规触发限制的次数。 |
| `data.booking_restriction_days` | 整数 | 预约限制持续时间，天。 |
| `data.max_reschedules` | 整数 | 每笔预约可成功改约的次数，0关闭。 |
| `data.introduction` | 字符串 | 门店介绍，未填写为 `""`。 |
| `data.images` | 图片对象数组 | 当前图片，可能为 `[]`。元素见[图片对象](#图片对象)。 |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 门店资料。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`300001`](#err-300001) | 门店尚未创建配置。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="store-save"></a>
### 保存门店配置

`PUT /api/admin/store`

PC「保存资料」和「保存规则」均调用此接口。 **仅已改密的管理员**。使用后台 Bearer Token。

门店资料只提交修改过的资料字段。图片关联或顺序变化时，需提交所有保留图片的编号、分组、说明和可见状态。预约规则只提交修改过的规则字段。保存成功的响应提供完整配置，供对应页签更新预览。

**请求**

JSON 请求体。**已有门店全部字段可省略，省略保留原值；`{}` 返回当前完整资料，不执行更新。首次创建仍须名称、开门和关门时间。** 单项营业时间先与原值合并，再检查起止顺序。

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `name` | 字符串 | 编辑保留原值 | 首次必填 | 去首尾空格后 1–100 字符；编辑可省略，`""`、`null` 无效。 |
| `introduction` | 字符串 | 首次 `""` | 否 | 门店介绍，最多 10000 字符。编辑省略保留，`""` 清空，`null` 校验失败。 |
| `address` | 字符串 | 首次 `""` | 否 | 门店地址，最多 255 字符。编辑省略保留，`""` 清空，`null` 校验失败。 |
| `phone` | 字符串 | 首次 `""` | 否 | 公开门店电话，最多 32 字符。编辑省略保留，`""` 清空，`null` 校验失败。 |
| `wechat_contact` | 字符串 | 首次 `""` | 否 | 公开门店微信联系方式，去首尾空格后最多 100 字符。编辑省略保留，`""` 清空，`null` 校验失败。 |
| `latitude` | 数字或 `null` | 首次 `null` | 成对传入 | 门店纬度，单位为度，范围 −90 至 90。 |
| `longitude` | 数字或 `null` | 首次 `null` | 成对传入 | 门店经度，单位为度，范围 −180 至 180。两项都省略保留，两个数值一起保存，两项均传 `null` 清空。 |
| `open_time` | 时间字符串 | 编辑保留原值 | 首次必填 | 编辑可省略，`null` 无效。 开门时刻，例 `07:30`。对齐每 15 分钟，省略秒或秒为零，不带时区。关门须晚于开门。 |
| `close_time` | 时间字符串 | 编辑保留原值 | 首次必填 | 编辑可省略，`null` 无效。 关门时刻，例 `07:30`。对齐每 15 分钟，省略秒或秒为零，不带时区。关门须晚于开门。 |
| `booking_min_advance_minutes` | 严格整数，分钟 | 首次 `120` | 否 | 允许 `0–2147483647`。`0` 表示不加提前量，仍须预约未来时间。编辑省略保留。 |
| `booking_capacity` | 严格整数 | 首次 `2` | 否 | 同时线上容量 `1–100`。编辑省略保留。 |
| `booking_days_ahead` | 严格整数，自然日 | 首次 `3` | 否 | 允许 `0–30`。`0` 只开放当天，编辑省略保留。 |
| `booking_slot_minutes` | 严格整数，分钟 | 首次 `15` | 否 | 开始时间间隔，允许 `15/30/45/60`。编辑省略保留。 |
| `booking_buffer_minutes` | 严格整数，分钟 | 首次 `15` | 否 | 服务后缓冲，`0–120` 且为 15 的倍数。编辑省略保留。 |
| `late_cancel_threshold_minutes` | 严格整数 | 首次 `120` | 否 | 临期取消的提前量，分钟。0表示开始前均为正常取消。允许 `0–2147483647`；编辑省略保留，`null` 无效。 |
| `booking_violation_window_days` | 严格整数 | 首次 `30` | 否 | 预约违规滚动统计窗口，天。允许 `1–36500`；编辑省略保留，`null` 无效。 |
| `booking_violation_count_threshold` | 严格整数 | 首次 `2` | 否 | 预约违规触发限制的次数。允许 `1–2147483647`；编辑省略保留，`null` 无效。 |
| `booking_restriction_days` | 严格整数 | 首次 `7` | 否 | 预约限制持续时间，天。允许 `1–36500`；编辑省略保留，`null` 无效。 |
| `max_reschedules` | 严格整数 | 首次 `1` | 否 | 每笔预约可成功改约的次数，0关闭。允许 `0–1`；编辑省略保留，`null` 无效。 |
| `images` | 对象数组 | 首次 `[]` | 否 | 编辑省略保留，**`[]` 清空门店图组**，非空数组整组替换，`null` 校验失败。 |
| `images[].media_id` | 正整数 | — | 每项必填 | 已上传的图片 ID。Logo 用 `store_logo`，其他位置用 `store_gallery`。 |
| `images[].usage_location` | 枚举 | — | 每项必填 | `logo` 标志、`exterior` 门头、`environment` 环境、`certificate` 资质、`poster` 宣传图。Logo 至多一张，其他位置分别按数组出现顺序排序。 |
| `images[].caption` | 字符串 | `""` | 否 | 图片说明，最多 255 字符。显式 `null` 校验失败。 |
| `images[].is_visible` | 布尔值 | `true` | 否 | 实际公开展示开关。即使隐藏也仍是有效关联。 |

请求示例

```http
PUT /api/admin/store
Authorization: Bearer <后台令牌>
Content-Type: application/json
```

```jsonc
{
  "name": "示例门店",
  "introduction": "预约到店体验",
  "address": "示例路 8 号",
  // 已有门店省略保留，传空字符串清空电话或微信联系方式。
  "phone": "000-00000000",
  "wechat_contact": "store_demo",
  // 两项都省略保留，两个数字一起保存，同时传 null 清空。
  "latitude": 28.1234567,
  "longitude": 112.1234567,
  "open_time": "07:30",
  "close_time": "21:30",
  "booking_min_advance_minutes": 120,
  // 以下预约配置是示例值。省略时，首次使用初值，已有门店保留。
  "booking_capacity": 2,
  "booking_days_ahead": 3,
  "booking_slot_minutes": 15,
  "booking_buffer_minutes": 15,
  "late_cancel_threshold_minutes": 120,
  "booking_violation_window_days": 30,
  "booking_violation_count_threshold": 2,
  "booking_restriction_days": 7,
  "max_reschedules": 1,
  // 非空数组整组替换，省略保留旧图组，[] 清空。
  "images": [
    {
      "media_id": 21,
      "usage_location": "logo",
      "caption": "门店标志",
      "is_visible": true
    },
    {
      "media_id": 22,
      "usage_location": "environment",
      "caption": "预约等候区",
      "is_visible": true
    }
  ]
}
```

首次保存创建单门店 `id=1`。容量、时间规则改动用于新查询和新预约，已有预约保留当时的时间与占用。`booking_capacity`、`booking_days_ahead`、`booking_slot_minutes`、`booking_buffer_minutes` 的首次初值可由后端配置覆盖。`online_booking_state` 只在响应中返回。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "门店信息已保存。",
  "data": {
    "id": 1,
    "name": "示例门店",
    "address": "示例路 8 号",
    "phone": "000-00000000",
    "wechat_contact": "store_demo",
    "latitude": 28.1234567,
    "longitude": 112.1234567,
    "open_time": "07:30:00",
    "close_time": "21:30:00",
    "online_booking_state": "open",
    "booking_min_advance_minutes": 120,
    "booking_capacity": 2,
    "booking_days_ahead": 3,
    "booking_slot_minutes": 15,
    "booking_buffer_minutes": 15,
    "late_cancel_threshold_minutes": 120,
    "booking_violation_window_days": 30,
    "booking_violation_count_threshold": 2,
    "booking_restriction_days": 7,
    "max_reschedules": 1,
    "introduction": "预约到店体验",
    "images": [
      {
        "media_id": 22,
        "url": "https://media.example.com/demo/22.jpg?signature=example",
        "expires_at": "2030-01-01T02:10:00Z",
        "mime_type": "image/jpeg",
        "byte_size": 184320,
        "width_px": 960,
        "height_px": 640,
        "usage_location": "environment",
        "group_sort_order": 0,
        "caption": "预约等候区",
        "is_visible": true,
        "display_image": {
          "url": "https://media.example.com/demo/22.jpg?x-oss-process=image%2Fresize%2Cl_1024%2Climit_1%2Fquality%2CQ_85&signature=display-example",
          "expires_at": "2030-01-01T02:10:00Z"
        }
      },
      {
        "media_id": 21,
        "url": "https://media.example.com/demo/21.jpg?signature=example",
        "expires_at": "2030-01-01T02:10:00Z",
        "mime_type": "image/jpeg",
        "byte_size": 184320,
        "width_px": 960,
        "height_px": 640,
        "usage_location": "logo",
        "group_sort_order": 0,
        "caption": "门店标志",
        "is_visible": true,
        "display_image": {
          "url": "https://media.example.com/demo/21.jpg?x-oss-process=image%2Fresize%2Cl_512%2Climit_1%2Fquality%2CQ_85&signature=display-example",
          "expires_at": "2030-01-01T02:10:00Z"
        }
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `data.id` | 整数 | 门店 ID，单门店固定 `1`。 |
| `data.name` | 字符串 | 门店名称。 |
| `data.address` | 字符串 | 门店地址，未填写为 `""`。 |
| `data.phone` | 字符串 | 公开门店电话，未填写为 `""`。 |
| `data.wechat_contact` | 字符串 | 公开门店微信联系方式，未填写为 `""`。 |
| `data.latitude` | 数字或 `null` | 门店纬度，单位为度。 |
| `data.longitude` | 数字或 `null` | 门店经度，单位为度。和纬度均有值才可导航。 |
| `data.open_time` | 时间字符串 | 本地开门时间，例如 `07:30:00`。 |
| `data.close_time` | 时间字符串 | 本地关门时间，例如 `21:30:00`。 |
| `data.online_booking_state` | 枚举 | `open` 正常接单、`paused` 当前暂停、`outside_business_hours` 当前非营业时间。 |
| `data.booking_min_advance_minutes` | 整数，分钟 | 最少提前预约时长。 |
| `data.booking_capacity` | 整数 | 同时可承接的线上预约数量。 |
| `data.booking_days_ahead` | 整数，自然日 | 从当天起往后开放的天数，`0` 表示只开放当天。 |
| `data.booking_slot_minutes` | 整数，分钟 | 相邻可预约开始时刻的间隔。 |
| `data.booking_buffer_minutes` | 整数，分钟 | 服务后的占用缓冲。 |
| `data.late_cancel_threshold_minutes` | 整数 | 临期取消的提前量，分钟。0表示开始前均为正常取消。 |
| `data.booking_violation_window_days` | 整数 | 预约违规滚动统计窗口，天。 |
| `data.booking_violation_count_threshold` | 整数 | 预约违规触发限制的次数。 |
| `data.booking_restriction_days` | 整数 | 预约限制持续时间，天。 |
| `data.max_reschedules` | 整数 | 每笔预约可成功改约的次数，0关闭。 |
| `data.introduction` | 字符串 | 门店介绍，未填写为 `""`。 |
| `data.images` | 图片对象数组 | 当前图片，可能为 `[]`。元素见[图片对象](#图片对象)。 |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 门店资料。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`600005`](#err-600005) | 绑定的文件不存在、不处于可引用状态、路径不受管或当前操作者无权建立该新关联。<br>删除时记录不存在、仍在上传或不属于受管文件。<br>上传中遭遇并发清理而不能确认文件可用。 |
| `409` | [`600006`](#err-600006) | 保存门店或项目图片时，文件登记用途与目标使用位置不符，例如拿详情图做封面。 |
| `409` | [`900003`](#err-900003) | 数据库产生未单独映射的约束冲突。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，例如坐标只传一项、半空或超范围，或提交只读接单状态。查看 `data.errors`。 |
| `422` | [`300002`](#err-300002) | 保存门店时，开门或关门时间含时区、非零秒或没有对齐到 15 分钟。 在 `data.errors[]` 中返回。 |
| `422` | [`300003`](#err-300003) | 保存门店时，开门时间等于或晚于关门时间，含尝试跨天营业。 在 `data.errors[]` 中返回。 |
| `422` | [`600008`](#err-600008) | 单图位置超过一张，或其它同组图片数超过配置上限。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

## 3. 服务项目与分类

<a id="category-public-list"></a>
### 查询公开分类

`GET /api/services/categories`

供公开读取有上架项目的分类。小程序服务目录使用项目列表随项返回的分类信息分组。公开，可直接调用。

**请求**

Query 参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `business_type` | 枚举 | — | 否 | `wellness` 养生或 `life_service` 生活服务。 省略不限。 |

无请求体。

请求示例

```http
GET /api/services/categories?business_type=wellness
```

分类按分类 `sort_order`、`id` 升序，无需分页。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "items": [
      {
        "id": 3,
        "name": "单项",
        "business_type": "wellness",
        "sort_order": 100
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 列表数据。 |
| `data.items` | 分类对象数组 | 无匹配记录为 `[]`。元素见[分类对象字段](#type-category)。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="category-admin-list"></a>
### 查询后台分类

`GET /api/admin/services/categories`

供 PC 分类管理、项目列表筛选及项目表单选择分类。包含空分类，按分类 `sort_order`、`id` 升序。 **已改密的管理员、运营**。使用后台 Bearer Token。

**请求**

Query 参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `business_type` | 枚举 | — | 否 | `wellness` 养生或 `life_service` 生活服务。 省略不限。 |

无请求体。

请求示例

```http
GET /api/admin/services/categories?business_type=wellness
Authorization: Bearer <后台令牌>
```

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "items": [
      {
        "id": 3,
        "name": "单项",
        "business_type": "wellness",
        "sort_order": 100
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 列表数据。 |
| `data.items` | 分类对象数组 | 无匹配记录为 `[]`。元素见[分类对象字段](#type-category)。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="category-create"></a>
### 新增分类

`POST /api/admin/services/categories`

在对应业务类型下添加一个自定义分类。 **已改密的管理员、运营**。使用后台 Bearer Token。

**请求**

JSON 请求体

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `name` | 字符串 | — | 是 | 去首尾空格后 1–32 字符，禁止控制字符。同一业务类型下名称唯一。 |
| `business_type` | 枚举 | — | 是 | `wellness` 养生或 `life_service` 生活服务。 |
| `sort_order` | 严格整数 | `100` | 否 | 分类排序，范围 `0–2147483647`。数字字符串、小数、布尔值及 `null` 无效。 |

请求示例

```http
POST /api/admin/services/categories
Authorization: Bearer <后台令牌>
Content-Type: application/json
```

```json
{
  "name": "护理体验",
  "business_type": "wellness",
  "sort_order": 80
}
```

**成功响应（HTTP 201）**

```json
{
  "code": 0,
  "message": "分类已创建。",
  "data": {
    "id": 8,
    "name": "护理体验",
    "business_type": "wellness",
    "sort_order": 80
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 分类对象。 |
| `data.id` | 整数 | 分类 ID。 |
| `data.name` | 字符串 | 分类名称。 |
| `data.business_type` | 枚举 | 分类业务类型，`wellness` 或 `life_service`。 |
| `data.sort_order` | 整数 | 分类排序值。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `409` | [`410002`](#err-410002) | 新增分类或改名时，同一业务类型下有其他分类使用该名称。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="category-update"></a>
### 编辑分类

`PUT /api/admin/services/categories/{category_id}`

保存分类名称或排序值。关联项目随后按新分类资料展示。 **已改密的管理员、运营**。使用后台 Bearer Token。

**请求**

路径参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `category_id` | 正整数 | — | 是 | 分类 ID，必须填在路径中。 |

JSON 请求体

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `name` | 字符串 | — | 否 | 省略保留。去首尾空格后 1–32 字符，禁止控制字符。同一业务类型下名称唯一，`null` 无效。 |
| `sort_order` | 严格整数 | — | 否 | 省略保留。范围 `0–2147483647`。数字字符串、小数、布尔值及 `null` 无效。 |

请求示例

```http
PUT /api/admin/services/categories/3
Authorization: Bearer <后台令牌>
Content-Type: application/json
```

```json
{
  "name": "单项体验",
  "sort_order": 0
}
```

只提交需要修改的字段。请求体 `{}` 对已存在的分类不写入，返回当前数据。分类业务类型只在创建时填写。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "分类已保存。",
  "data": {
    "id": 3,
    "name": "单项体验",
    "business_type": "wellness",
    "sort_order": 0
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 分类对象。 |
| `data.id` | 整数 | 分类 ID。 |
| `data.name` | 字符串 | 分类名称。 |
| `data.business_type` | 枚举 | 分类业务类型，`wellness` 或 `life_service`。 |
| `data.sort_order` | 整数 | 分类排序值。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`410001`](#err-410001) | 目标分类不存在或在写入期间被删除。 |
| `409` | [`410002`](#err-410002) | 新增分类或改名时，同一业务类型下有其他分类使用该名称。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="category-delete"></a>
### 删除空分类

`DELETE /api/admin/services/categories/{category_id}`

删除分类下没有项目的分类。 **仅已改密的管理员**。使用后台 Bearer Token。

**请求**

路径参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `category_id` | 正整数 | — | 是 | 分类 ID，必须填在路径中。 |

无请求体。

请求示例

```http
DELETE /api/admin/services/categories/8
Authorization: Bearer <后台令牌>
```

下架项目仍计为引用。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "分类已删除。",
  // 动作成功，无额外数据。
  "data": null
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | `null` | 此操作成功后无业务数据。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`410001`](#err-410001) | 目标分类不存在。 |
| `409` | [`410003`](#err-410003) | 删除分类时仍有项目引用，包括已下架项目。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="service-public-list"></a>
### 查询公开项目列表

`GET /api/services`

供项目目录与生活服务价目使用。服务目录按当前业务类型查询一次，省略 `offset` 和 `limit`，并使用各项的分类字段分组。首页使用[首页养生预览](#service-home-preview)。公开，可直接调用。

**请求**

Query 参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `business_type` | 枚举 | — | 否 | `wellness` 养生或 `life_service` 生活服务。 省略不限。 |
| `category_id` | 正整数 | — | 否 | 按分类筛选。省略不限，和 `business_type` 同时提供时取交集。 |
| `offset` | 整数 | `0` | 否 | 跳过多少条。 允许 `0–1000000`。 |
| `limit` | 整数 | — | 否 | 提供时最多返回指定条数，允许 `1–100`。省略时从 `offset` 起返回剩余全部。 |

无请求体。

请求示例

```http
GET /api/services?business_type=wellness&category_id=3&offset=0
```

项目仍按项目 `sort_order`、`id` 升序返回。公开列表只查上架项目，每项附带所属分类的当前 `category_sort_order`。封面可为 `null`，列表的 `detail_images` 固定为 `[]`。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    // 筛选后未分页的匹配总数。
    "total": 1,
    "offset": 0,
    "limit": null,
    "items": [
      {
        "name": "肩背舒缓",
        "business_type": "wellness",
        "category_id": 3,
        "description": "日常肩背放松",
        "price_cent": 8900,
        "duration_minutes": 45,
        "published": true,
        "sort_order": 9,
        "id": 12,
        "category_name": "单项",
        "category_sort_order": 100,
        "cover": {
          "media_id": 31,
          "url": "https://media.example.com/demo/31.jpg?signature=example",
          "expires_at": "2030-01-01T02:10:00Z",
          "mime_type": "image/jpeg",
          "byte_size": 184320,
          "width_px": 960,
          "height_px": 640,
          "usage_location": "cover",
          "group_sort_order": 0,
          "caption": "",
          "is_visible": true,
          "display_image": {
            "url": "https://media.example.com/demo/31.jpg?x-oss-process=image%2Fresize%2Cm_fill%2Cw_480%2Ch_360%2Climit_1%2Fquality%2CQ_85&signature=display-example",
            "expires_at": "2030-01-01T02:10:00Z"
          }
        },
        "detail_images": []
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `data.total` | 整数 | 筛选后、分页前的匹配总数。 |
| `data.offset` | 整数 | 当前查询跳过的记录数。 |
| `data.limit` | 整数或 `null` | 提供时为每页条数。省略时为 `null`。 |
| `data.items` | 项目对象数组 | 无匹配记录为 `[]`。元素见[项目对象字段](#type-service)。 |
| `data.items[].category_sort_order` | 整数 | 所属分类当前排序值。公开列表专有响应字段。 |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 分页数据。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="service-home-preview"></a>
### 读取首页养生预览

`GET /api/services/home-preview`

供小程序首页读取养生预览。公开，可直接调用。按分类 `sort_order`、`id` 选出第一个含上架项目的养生分类。只返回该分类中按项目 `sort_order`、`id` 排序靠前的最多两项，不跨分类补齐。

**请求**

无查询参数和请求体。

```http
GET /api/services/home-preview
```

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "category": {
      "id": 3,
      "name": "单项",
      "business_type": "wellness",
      "sort_order": 100
    },
    "items": [
      {
        "name": "肩背舒缓",
        "business_type": "wellness",
        "category_id": 3,
        "description": "日常肩背放松",
        "price_cent": 8900,
        "duration_minutes": 45,
        "published": true,
        "sort_order": 9,
        "id": 12,
        "category_name": "单项",
        // 有公开封面时返回图片对象。
        "cover": null,
        "detail_images": []
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 首页养生预览数据。 |
| `data.category` | 分类对象或 `null` | 首个符合条件的养生分类。对象见[分类字段](#type-category)。 |
| `data.items` | 项目对象数组 | 最多两项，只有一项时返回一项。元素见[项目对象字段](#type-service)。无符合条件的分类时，`category` 为 `null`，`items` 为 `[]`。 |
| `data.items[].cover` | 图片对象或 `null` | 公开封面。图片元信息见[图片对象](#图片对象)。 |
| `data.items[].detail_images` | 图片对象数组 | 在预览中固定为 `[]`。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `503` | [`900009`](#err-900009) | 图片存储配置不可用。 |
| `503` | [`900010`](#err-900010) | 图片服务连接、超时或其他故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="service-public-get"></a>
### 读取公开项目详情

`GET /api/services/{service_id}`

供小程序养生和生活服务详情、养生预约前回显使用。两类上架项目都可读取公开详情图和海报。公开，可直接调用。

**请求**

路径参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `service_id` | 正整数 | — | 是 | 项目 ID，必须填在路径中。 |

无请求体。

请求示例

```http
GET /api/services/12
```

只读上架项目，公开详情会过滤隐藏图片。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "id": 12,
    "name": "肩背舒缓",
    "business_type": "wellness",
    "category_id": 3,
    "category_name": "单项",
    "description": "日常肩背放松",
    "price_cent": 8900,
    "duration_minutes": 45,
    "published": true,
    "sort_order": 9,
    "cover": {
      "media_id": 31,
      "url": "https://media.example.com/demo/31.jpg?signature=example",
      "expires_at": "2030-01-01T02:10:00Z",
      "mime_type": "image/jpeg",
      "byte_size": 184320,
      "width_px": 960,
      "height_px": 640,
      "usage_location": "cover",
      "group_sort_order": 0,
      "caption": "",
      "is_visible": true,
      "display_image": {
        "url": "https://media.example.com/demo/31.jpg?x-oss-process=image%2Fresize%2Cm_fill%2Cw_480%2Ch_360%2Climit_1%2Fquality%2CQ_85&signature=display-example",
        "expires_at": "2030-01-01T02:10:00Z"
      }
    },
    "detail_images": [
      {
        "media_id": 32,
        "url": "https://media.example.com/demo/32.jpg?signature=example",
        "expires_at": "2030-01-01T02:10:00Z",
        "mime_type": "image/jpeg",
        "byte_size": 184320,
        "width_px": 960,
        "height_px": 640,
        "usage_location": "detail",
        "group_sort_order": 0,
        "caption": "服务空间",
        "is_visible": true,
        "display_image": {
          "url": "https://media.example.com/demo/32.jpg?x-oss-process=image%2Fresize%2Cl_1200%2Climit_1%2Fquality%2CQ_85&signature=display-example",
          "expires_at": "2030-01-01T02:10:00Z"
        }
      }
    ],
    "poster": {
      "media_id": 44,
      "url": "https://media.example.com/demo/44.jpg?signature=example",
      "expires_at": "2030-01-01T02:10:00Z",
      "mime_type": "image/jpeg",
      "byte_size": 234120,
      "width_px": 800,
      "height_px": 1360,
      "usage_location": "service_poster",
      "group_sort_order": 0,
      "caption": "",
      "is_visible": true,
      "display_image": {
        "url": "https://media.example.com/demo/44.jpg?x-oss-process=image%2Fresize%2Cl_1200%2Climit_1%2Fquality%2CQ_85&signature=display-example",
        "expires_at": "2030-01-01T02:10:00Z"
      }
    }
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 项目对象。 |
| `data.id` | 整数 | 项目 ID。 |
| `data.name` | 字符串 | 项目名称。 |
| `data.business_type` | 枚举 | `wellness` 养生，`life_service` 生活服务。 |
| `data.category_id` | 整数 | 所属分类 ID。 |
| `data.category_name` | 字符串 | 所属分类当前名称，由后端查询。 |
| `data.description` | 字符串 | 项目描述，未填写为 `""`。 |
| `data.price_cent` | 整数，分 | 服务价格。 |
| `data.duration_minutes` | 整数分钟或 `null` | 服务时长，生活服务为 `null`。 |
| `data.published` | 布尔值 | 项目当前是否上架。 |
| `data.sort_order` | 整数 | 项目之间的排序值，数值越小越靠前。 |
| `data.cover` | 图片对象或 `null` | 封面，无封面为 `null`。见[图片对象](#图片对象)。 |
| `data.detail_images` | 图片对象数组 | 详情图，项目列表固定为 `[]`。见[图片对象](#图片对象)。 |
| `data.poster` | 图片对象或 `null` | 项目单张海报。见[图片对象](#图片对象)。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`400001`](#err-400001) | 读取公开项目详情时，项目缺失或未上架。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="service-admin-list"></a>
### 查询后台项目列表

`GET /api/admin/services`

供后台维护所有项目，包含未上架项目。 **已改密的管理员、运营**。使用后台 Bearer Token。

**请求**

Query 参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `business_type` | 枚举 | — | 否 | `wellness` 养生或 `life_service` 生活服务。 省略不限。 |
| `category_id` | 正整数 | — | 否 | 按分类筛选。省略不限，和 `business_type` 同时提供时取交集。 |
| `offset` | 整数 | `0` | 否 | 跳过多少条。 允许 `0–1000000`。 |
| `limit` | 整数 | `20` | 否 | 最多返回多少条，允许 `1–100`。 |

无请求体。

请求示例

```http
GET /api/admin/services?business_type=wellness&category_id=3&offset=0&limit=20
Authorization: Bearer <后台令牌>
```

筛选取交集，按 `sort_order`、`id` 升序。列表固定返回 `detail_images: []`。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    // 筛选后未分页的匹配总数。
    "total": 1,
    "offset": 0,
    "limit": 20,
    "items": [
      {
        "id": 12,
        "name": "肩背舒缓",
        "business_type": "wellness",
        "category_id": 3,
        "category_name": "单项",
        "description": "日常肩背放松",
        "price_cent": 8900,
        "duration_minutes": 45,
        "published": false,
        "sort_order": 9,
        "cover": {
          "media_id": 31,
          "url": "https://media.example.com/demo/31.jpg?signature=example",
          "expires_at": "2030-01-01T02:10:00Z",
          "mime_type": "image/jpeg",
          "byte_size": 184320,
          "width_px": 960,
          "height_px": 640,
          "usage_location": "cover",
          "group_sort_order": 0,
          "caption": "",
          "is_visible": true,
          "display_image": {
            "url": "https://media.example.com/demo/31.jpg?x-oss-process=image%2Fresize%2Cm_fill%2Cw_480%2Ch_360%2Climit_1%2Fquality%2CQ_85&signature=display-example",
            "expires_at": "2030-01-01T02:10:00Z"
          }
        },
        "detail_images": []
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `data.total` | 整数 | 筛选后、分页前的匹配总数。 |
| `data.offset` | 整数 | 当前查询跳过的记录数。 |
| `data.limit` | 整数 | 每页最多返回的记录数。 |
| `data.items` | 项目对象数组 | 无匹配记录为 `[]`。元素见[项目对象字段](#type-service)。 |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 分页数据。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="service-create"></a>
### 创建服务项目

`POST /api/admin/services`

新增养生项目或生活服务，可同时保存封面、详情图和海报。 **已改密的管理员、运营**。使用后台 Bearer Token。

**请求**

JSON 请求体

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `name` | 字符串 | — | 是 | 项目名称，去首尾空格后 1–100 字符。同一业务类型下唯一，含已下架项目。 |
| `business_type` | 枚举 | — | 是 | `wellness` 养生或 `life_service` 生活服务。 |
| `category_id` | 正整数 | — | 是 | 已存在的分类 ID，分类须与项目业务类型一致。 |
| `description` | 字符串 | `""` | 否 | 最多 10000 字符。省略为空字符串。 |
| `price_cent` | 整数，分 | — | 是 | 价格，允许 `0–2147483647`。`8900` 表示 89 元。 |
| `duration_minutes` | 整数分钟或 `null` | 生活服务为 `null` | 养生必填 | 养生须为 15–1440 且为 15 的倍数。生活服务只能省略或传 `null`。 |
| `published` | 布尔值 | `false` | 否 | 新增默认不上架。 `true` 上架，`false` 下架。 |
| `sort_order` | 整数 | `0` | 否 | 允许 `0–2147483647`，数值越小越靠前。PC 新建表单预填并显式提交 `100`。 |
| `cover_media_id` | 正整数或 `null` | `null` | 否 | 省略或 `null` 表示无封面。 整数绑定已上传的 `service_cover` 图片。 |
| `poster_media_id` | 正整数或 `null` | `null` | 否 | 省略或 `null` 表示无海报。 正整数绑定已上传的 `service_detail` 文件。 |
| `detail_images` | 对象数组 | `[]` | 否 | 省略或 `[]` 表示无详情图。 数组顺序决定组内排序，`null` 校验失败。 |
| `detail_images[].media_id` | 正整数 | — | 每项必填 | 已上传的详情图片 ID，上传用途应为 `service_detail`。 |
| `detail_images[].caption` | 字符串 | `""` | 否 | 图片说明，最多 255 字符。显式 `null` 校验失败。 |
| `detail_images[].is_visible` | 布尔值 | `true` | 否 | 实际公开展示开关。即使隐藏也仍是有效关联。 |

请求示例

```http
POST /api/admin/services
Authorization: Bearer <后台令牌>
Content-Type: application/json
```

```jsonc
{
  "name": "肩背舒缓",
  "business_type": "wellness",
  "category_id": 3,
  "description": "日常肩背放松",
  "price_cent": 8900,
  "duration_minutes": 45,
  // 省略时新项目默认不上架。
  "published": true,
  "sort_order": 9,
  // 填已上传的封面图 ID。省略或 null 表示无封面。
  "cover_media_id": 31,
  "poster_media_id": null,
  // 每项可填写图片 ID、说明和公开展示开关，数组顺序即组内顺序。
  "detail_images": [
    {
      "media_id": 32,
      "caption": "服务空间",
      "is_visible": true
    }
  ]
}
```

图片先调用[上传图片](#media-upload)取得文件 ID。示例中的图片和分类 ID 均换成实际值。

**成功响应（HTTP 201）**

```json
{
  "code": 0,
  "message": "项目已创建。",
  "data": {
    "id": 12,
    "name": "肩背舒缓",
    "business_type": "wellness",
    "category_id": 3,
    "category_name": "单项",
    "description": "日常肩背放松",
    "price_cent": 8900,
    "duration_minutes": 45,
    "published": true,
    "sort_order": 9,
    "cover": {
      "media_id": 31,
      "url": "https://media.example.com/demo/31.jpg?signature=example",
      "expires_at": "2030-01-01T02:10:00Z",
      "mime_type": "image/jpeg",
      "byte_size": 184320,
      "width_px": 960,
      "height_px": 640,
      "usage_location": "cover",
      "group_sort_order": 0,
      "caption": "",
      "is_visible": true,
      "display_image": {
        "url": "https://media.example.com/demo/31.jpg?x-oss-process=image%2Fresize%2Cm_fill%2Cw_480%2Ch_360%2Climit_1%2Fquality%2CQ_85&signature=display-example",
        "expires_at": "2030-01-01T02:10:00Z"
      }
    },
    "detail_images": [
      {
        "media_id": 32,
        "url": "https://media.example.com/demo/32.jpg?signature=example",
        "expires_at": "2030-01-01T02:10:00Z",
        "mime_type": "image/jpeg",
        "byte_size": 184320,
        "width_px": 960,
        "height_px": 640,
        "usage_location": "detail",
        "group_sort_order": 0,
        "caption": "服务空间",
        "is_visible": true,
        "display_image": {
          "url": "https://media.example.com/demo/32.jpg?x-oss-process=image%2Fresize%2Cl_1200%2Climit_1%2Fquality%2CQ_85&signature=display-example",
          "expires_at": "2030-01-01T02:10:00Z"
        }
      }
    ],
    "poster": null
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 项目对象。 |
| `data.id` | 整数 | 项目 ID。 |
| `data.name` | 字符串 | 项目名称。 |
| `data.business_type` | 枚举 | `wellness` 养生，`life_service` 生活服务。 |
| `data.category_id` | 整数 | 所属分类 ID。 |
| `data.category_name` | 字符串 | 所属分类当前名称，由后端查询。 |
| `data.description` | 字符串 | 项目描述，未填写为 `""`。 |
| `data.price_cent` | 整数，分 | 服务价格。 |
| `data.duration_minutes` | 整数分钟或 `null` | 服务时长，生活服务为 `null`。 |
| `data.published` | 布尔值 | 项目当前是否上架。 |
| `data.sort_order` | 整数 | 项目之间的排序值，数值越小越靠前。 |
| `data.cover` | 图片对象或 `null` | 封面，无封面为 `null`。见[图片对象](#图片对象)。 |
| `data.detail_images` | 图片对象数组 | 详情图，项目列表固定为 `[]`。见[图片对象](#图片对象)。 |
| `data.poster` | 图片对象或 `null` | 项目单张海报。见[图片对象](#图片对象)。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`410001`](#err-410001) | 项目保存时所选分类不存在。 |
| `404` | [`600005`](#err-600005) | 绑定的文件不存在、不处于可引用状态、路径不受管或当前操作者无权建立该新关联。<br>删除时记录不存在、仍在上传或不属于受管文件。<br>上传中遭遇并发清理而不能确认文件可用。 |
| `409` | [`400002`](#err-400002) | 新增项目时同一业务类型已有同名项目。 |
| `409` | [`410004`](#err-410004) | 项目新增或编辑时，分类的 business_type 与提交的项目业务类型不同。 |
| `409` | [`410005`](#err-410005) | 项目保存前的分类核验通过，但实际写入时关联已变化，例如并发删除分类导致联合外键冲突。 |
| `409` | [`600006`](#err-600006) | 保存门店或项目图片时，文件登记用途与目标使用位置不符，例如拿详情图做封面。 |
| `409` | [`900003`](#err-900003) | 数据库产生未单独映射的约束冲突。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `422` | [`400004`](#err-400004) | 新增或编辑养生项目时没有给出服务时长，显式 null 同样触发。 在 `data.errors[]` 中返回。 |
| `422` | [`400005`](#err-400005) | 新增或编辑生活服务时给出了非空的预约时长。 在 `data.errors[]` 中返回。 |
| `422` | [`600008`](#err-600008) | 单图位置超过一张，或其它同组图片数超过配置上限。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="service-admin-get"></a>
### 读取后台项目详情

`GET /api/admin/services/{service_id}`

供 PC 项目只读详情与编辑表单使用。允许读取下架项目和隐藏图片。 **已改密的管理员、运营**。使用后台 Bearer Token。

**请求**

路径参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `service_id` | 正整数 | — | 是 | 项目 ID，必须填在路径中。 |

无请求体。

请求示例

```http
GET /api/admin/services/12
Authorization: Bearer <后台令牌>
```

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "id": 12,
    "name": "肩背舒缓",
    "business_type": "wellness",
    "category_id": 3,
    "category_name": "单项",
    "description": "日常肩背放松",
    "price_cent": 8900,
    "duration_minutes": 45,
    "published": false,
    "sort_order": 9,
    "cover": {
      "media_id": 31,
      "url": "https://media.example.com/demo/31.jpg?signature=example",
      "expires_at": "2030-01-01T02:10:00Z",
      "mime_type": "image/jpeg",
      "byte_size": 184320,
      "width_px": 960,
      "height_px": 640,
      "usage_location": "cover",
      "group_sort_order": 0,
      "caption": "",
      "is_visible": true,
      "display_image": {
        "url": "https://media.example.com/demo/31.jpg?x-oss-process=image%2Fresize%2Cm_fill%2Cw_480%2Ch_360%2Climit_1%2Fquality%2CQ_85&signature=display-example",
        "expires_at": "2030-01-01T02:10:00Z"
      }
    },
    "detail_images": [
      {
        "media_id": 32,
        "url": "https://media.example.com/demo/32.jpg?signature=example",
        "expires_at": "2030-01-01T02:10:00Z",
        "mime_type": "image/jpeg",
        "byte_size": 184320,
        "width_px": 960,
        "height_px": 640,
        "usage_location": "detail",
        "group_sort_order": 0,
        "caption": "服务空间",
        "is_visible": true,
        "display_image": {
          "url": "https://media.example.com/demo/32.jpg?x-oss-process=image%2Fresize%2Cl_1200%2Climit_1%2Fquality%2CQ_85&signature=display-example",
          "expires_at": "2030-01-01T02:10:00Z"
        }
      },
      {
        "media_id": 33,
        "url": "https://media.example.com/demo/33.jpg?signature=example",
        "expires_at": "2030-01-01T02:10:00Z",
        "mime_type": "image/jpeg",
        "byte_size": 184320,
        "width_px": 960,
        "height_px": 640,
        "usage_location": "detail",
        "group_sort_order": 1,
        "caption": "后台存档图",
        "is_visible": false,
        "display_image": {
          "url": "https://media.example.com/demo/33.jpg?x-oss-process=image%2Fresize%2Cl_1200%2Climit_1%2Fquality%2CQ_85&signature=display-example",
          "expires_at": "2030-01-01T02:10:00Z"
        }
      }
    ],
    "poster": {
      "media_id": 44,
      "url": "https://media.example.com/demo/44.jpg?signature=example",
      "expires_at": "2030-01-01T02:10:00Z",
      "mime_type": "image/jpeg",
      "byte_size": 234120,
      "width_px": 800,
      "height_px": 1360,
      "usage_location": "service_poster",
      "group_sort_order": 0,
      "caption": "",
      "is_visible": true,
      "display_image": {
        "url": "https://media.example.com/demo/44.jpg?x-oss-process=image%2Fresize%2Cl_1200%2Climit_1%2Fquality%2CQ_85&signature=display-example",
        "expires_at": "2030-01-01T02:10:00Z"
      }
    }
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 项目对象。 |
| `data.id` | 整数 | 项目 ID。 |
| `data.name` | 字符串 | 项目名称。 |
| `data.business_type` | 枚举 | `wellness` 养生，`life_service` 生活服务。 |
| `data.category_id` | 整数 | 所属分类 ID。 |
| `data.category_name` | 字符串 | 所属分类当前名称，由后端查询。 |
| `data.description` | 字符串 | 项目描述，未填写为 `""`。 |
| `data.price_cent` | 整数，分 | 服务价格。 |
| `data.duration_minutes` | 整数分钟或 `null` | 服务时长，生活服务为 `null`。 |
| `data.published` | 布尔值 | 项目当前是否上架。 |
| `data.sort_order` | 整数 | 项目之间的排序值，数值越小越靠前。 |
| `data.cover` | 图片对象或 `null` | 封面，无封面为 `null`。见[图片对象](#图片对象)。 |
| `data.detail_images` | 图片对象数组 | 详情图，项目列表固定为 `[]`。见[图片对象](#图片对象)。 |
| `data.poster` | 图片对象或 `null` | 项目单张海报。见[图片对象](#图片对象)。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`400001`](#err-400001) | 项目不存在，下架项目在后台仍能读取。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="service-update"></a>
### 保存服务项目

`PUT /api/admin/services/{service_id}`

供 PC 编辑项目、保存图片和确认上下架。PC 编辑页仅允许在现有业务类型内换分类，上下架按钮单独提交 `published`。 **已改密的管理员、运营**。使用后台 Bearer Token。**只提交要修改的字段，省略保留；`{}` 返回当前完整项目。**

**请求**

路径参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `service_id` | 正整数 | — | 是 | 项目 ID，必须填在路径中。 |

JSON 请求体

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `name` | 字符串 | — | 否 | 省略保留。提交时去首尾空格后 1–100 字符，同类型下唯一，含已下架项目；空串和 `null` 无效。 |
| `business_type` | 枚举 | — | 否 | 省略保留。`wellness` 养生或 `life_service` 生活服务；`null` 无效。 |
| `category_id` | 正整数 | — | 否 | 省略保留。分类须存在并匹配合并后的业务类型；`null` 无效。 |
| `description` | 字符串 | — | 否 | 最多 10000 字符。省略保留，`""` 清空，`null` 无效。 |
| `price_cent` | 整数，分 | — | 否 | 省略保留，提交时允许 `0–2147483647`，`0` 有效，`null` 无效。 |
| `duration_minutes` | 整数分钟或 `null` | — | 否 | 省略保留。合并后养生项目须为 15–1440 且为 15 的倍数，生活服务须为 `null`。跨类型修改时需一并满足时长及分类规则。 |
| `published` | 布尔值 | — | 否 | 省略保留。 `true` 上架，`false` 下架。 |
| `sort_order` | 整数 | — | 否 | 允许 `0–2147483647`，数值越小越靠前。 省略保留，`0` 为有效值。 |
| `cover_media_id` | 正整数或 `null` | — | 否 | 省略保留，**`null` 清除封面**。 整数绑定已上传的 `service_cover` 图片。 |
| `poster_media_id` | 正整数或 `null` | — | 否 | 省略保留，`null` 清空海报。 正整数绑定已上传的 `service_detail` 文件。 |
| `detail_images` | 对象数组 | — | 否 | 省略保留，**`[]` 清空详情图**，非空数组整组替换。 数组顺序决定组内排序，`null` 校验失败。 |
| `detail_images[].media_id` | 正整数 | — | 每项必填 | 已上传的详情图片 ID，上传用途应为 `service_detail`。 |
| `detail_images[].caption` | 字符串 | `""` | 否 | 图片说明，最多 255 字符。显式 `null` 校验失败。 |
| `detail_images[].is_visible` | 布尔值 | `true` | 否 | 实际公开展示开关。即使隐藏也仍是有效关联。 |

请求示例

```http
PUT /api/admin/services/12
Authorization: Bearer <后台令牌>
Content-Type: application/json
```

```jsonc
{
  "name": "肩背舒缓",
  "business_type": "wellness",
  "category_id": 3,
  // 省略保留，空字符串清空。
  "description": "日常肩背放松",
  "price_cent": 8900,
  "duration_minutes": 45,
  // 省略保留。false 下架。
  "published": true,
  "sort_order": 9,
  // 省略保留，null 清除。这里填写 ID 用于绑定封面。
  "cover_media_id": 31,
  "poster_media_id": null,
  // 省略保留，[] 清空。传入非空数组会替换整个详情图组。
  "detail_images": [
    {
      "media_id": 32,
      "caption": "服务空间",
      "is_visible": true
    }
  ]
}
```

所有编辑字段省略时保留库内值，输入默认值不回写。只改价格可提交 `{"price_cent": 9900}`，只下架可提交 `{"published": false}`。只换海报可提交 `{"poster_media_id": 44}`。传入图组会替换整组。只改业务类型仍会按合并后的分类和时长校验，失败时整笔回滚。已提交后的响应异常可先 GET 详情确认，历史预约快照保留。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "项目已保存。",
  "data": {
    "id": 12,
    "name": "肩背舒缓",
    "business_type": "wellness",
    "category_id": 3,
    "category_name": "单项",
    "description": "日常肩背放松",
    "price_cent": 8900,
    "duration_minutes": 45,
    "published": true,
    "sort_order": 9,
    "cover": {
      "media_id": 31,
      "url": "https://media.example.com/demo/31.jpg?signature=example",
      "expires_at": "2030-01-01T02:10:00Z",
      "mime_type": "image/jpeg",
      "byte_size": 184320,
      "width_px": 960,
      "height_px": 640,
      "usage_location": "cover",
      "group_sort_order": 0,
      "caption": "",
      "is_visible": true,
      "display_image": {
        "url": "https://media.example.com/demo/31.jpg?x-oss-process=image%2Fresize%2Cm_fill%2Cw_480%2Ch_360%2Climit_1%2Fquality%2CQ_85&signature=display-example",
        "expires_at": "2030-01-01T02:10:00Z"
      }
    },
    // 响应是已关联的图片对象，字段比提交的关联项更多。
    "detail_images": [
      {
        "media_id": 32,
        "url": "https://media.example.com/demo/32.jpg?signature=example",
        "expires_at": "2030-01-01T02:10:00Z",
        "mime_type": "image/jpeg",
        "byte_size": 184320,
        "width_px": 960,
        "height_px": 640,
        "usage_location": "detail",
        "group_sort_order": 0,
        "caption": "服务空间",
        "is_visible": true,
        "display_image": {
          "url": "https://media.example.com/demo/32.jpg?x-oss-process=image%2Fresize%2Cl_1200%2Climit_1%2Fquality%2CQ_85&signature=display-example",
          "expires_at": "2030-01-01T02:10:00Z"
        }
      }
    ],
    "poster": null
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 项目对象。 |
| `data.id` | 整数 | 项目 ID。 |
| `data.name` | 字符串 | 项目名称。 |
| `data.business_type` | 枚举 | `wellness` 养生，`life_service` 生活服务。 |
| `data.category_id` | 整数 | 所属分类 ID。 |
| `data.category_name` | 字符串 | 所属分类当前名称，由后端查询。 |
| `data.description` | 字符串 | 项目描述，未填写为 `""`。 |
| `data.price_cent` | 整数，分 | 服务价格。 |
| `data.duration_minutes` | 整数分钟或 `null` | 服务时长，生活服务为 `null`。 |
| `data.published` | 布尔值 | 项目当前是否上架。 |
| `data.sort_order` | 整数 | 项目之间的排序值，数值越小越靠前。 |
| `data.cover` | 图片对象或 `null` | 封面，无封面为 `null`。见[图片对象](#图片对象)。 |
| `data.detail_images` | 图片对象数组 | 详情图，项目列表固定为 `[]`。见[图片对象](#图片对象)。 |
| `data.poster` | 图片对象或 `null` | 项目单张海报。见[图片对象](#图片对象)。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`400001`](#err-400001) | 目标项目不存在，或等待写入期间已被删除。 |
| `404` | [`410001`](#err-410001) | 项目保存时所选分类不存在。 |
| `404` | [`600005`](#err-600005) | 绑定的文件不存在、不处于可引用状态、路径不受管或当前操作者无权建立该新关联。<br>删除时记录不存在、仍在上传或不属于受管文件。<br>上传中遭遇并发清理而不能确认文件可用。 |
| `409` | [`400002`](#err-400002) | 与同类型下另一项目重名，已下架项目也计算。 |
| `409` | [`410004`](#err-410004) | 项目新增或编辑时，分类的 business_type 与提交的项目业务类型不同。 |
| `409` | [`410005`](#err-410005) | 项目保存前的分类核验通过，但实际写入时关联已变化，例如并发删除分类导致联合外键冲突。 |
| `409` | [`600006`](#err-600006) | 保存门店或项目图片时，文件登记用途与目标使用位置不符，例如拿详情图做封面。 |
| `409` | [`900003`](#err-900003) | 数据库产生未单独映射的约束冲突。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `422` | [`400004`](#err-400004) | 新增或编辑养生项目时没有给出服务时长，显式 null 同样触发。 在 `data.errors[]` 中返回。 |
| `422` | [`400005`](#err-400005) | 新增或编辑生活服务时给出了非空的预约时长。 在 `data.errors[]` 中返回。 |
| `422` | [`600008`](#err-600008) | 单图位置超过一张，或其它同组图片数超过配置上限。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="service-delete"></a>
### 删除无预约的项目

`DELETE /api/admin/services/{service_id}`

删除没有预约引用的项目，并移除它的图片关联。 **仅已改密的管理员**。使用后台 Bearer Token。

**请求**

路径参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `service_id` | 正整数 | — | 是 | 项目 ID，必须填在路径中。 |

无请求体。

请求示例

```http
DELETE /api/admin/services/12
Authorization: Bearer <后台令牌>
```

已有预约记录时可通过[保存项目](#service-update)下架该项目。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "项目已删除。",
  // 动作成功，无额外数据。
  "data": null
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | `null` | 此操作成功后无业务数据。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`400001`](#err-400001) | 目标项目不存在或已被并发删除。 |
| `409` | [`400003`](#err-400003) | 删除项目时发现已有预约引用，包括查询后新预约先提交而被外键拦截。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

## 4. 微信登录与本人资料

<a id="wechat-login"></a>
### 微信登录

`POST /api/wechat/auth/login`

供微信小程序主动登录、失效后的快捷登录及重新打开时自动恢复会话。提交本次取得的微信临时码。主动登录省略认证头，自动恢复同时提供上次核验的微信令牌。

**请求**

| 请求头参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `Authorization` | 字符串 | 无 | 否 | 仅自动恢复使用 `Bearer <旧微信令牌>`，允许已自然过期的令牌。省略时按主动登录处理。 |

JSON 请求体

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `code` | 字符串 | — | 是 | `uni.login` 或 `wx.login` 得到的一次性临时码，1–512 字符。每次重试重新取码。 |

请求示例

```http
POST /api/wechat/auth/login
Content-Type: application/json
```

```jsonc
{
  // 换成本次从 uni.login 或 wx.login 取得的新临时码。
  "code": "wechat-temporary-code-example"
}
```

主动登录时，未注册的微信身份可创建普通顾客账号。自动恢复在同一个请求上加 `Authorization: Bearer previous_wechat_token_example`，并提供新的微信码。后端核验当前微信身份、原账号和令牌版本。已删除、停用、撤销或身份不匹配时拒绝恢复，自动恢复不创建账号。在 Swagger 测主动登录时清除该接口的微信授权。后端不接受OpenID 由客户端直接提供，UnionID 如能从微信取得才补存。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "登录成功。",
  "data": {
    "access_token": "wechat_token_example",
    "token_type": "bearer",
    "expires_in": 1800
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 微信令牌。 |
| `data.access_token` | 字符串 | 用于构造请求头 `Authorization: Bearer <token>`。 |
| `data.token_type` | 枚举 | 固定为 `bearer`。 |
| `data.expires_in` | 整数，秒 | 从签发到令牌到期的秒数，默认 `1800`。微信会话的最晚到期时间默认是此次登录后 24 小时。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `401` | [`200002`](#err-200002) | 自动恢复的旧令牌验签失败、用途不符或与当前微信身份不匹配。 |
| `401` | [`200003`](#err-200003) | 自动恢复使用了已撤销的旧令牌。 |
| `401` | [`200004`](#err-200004) | 对应账号已不存在或停用。 |
| `401` | [`200019`](#err-200019) | 微信平台拒绝一次性登录码，例如码已过期或用过。 |
| `409` | [`900003`](#err-900003) | 数据库产生未单独映射的约束冲突。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `503` | [`900004`](#err-900004) | 后台或微信签发 JWT 时没有可用的密钥。 |
| `503` | [`900007`](#err-900007) | 微信登录缺少 AppID 或 AppSecret，或微信平台不接受配置。<br>微信本人或微信预约身份核验时未配置 AppID。 |
| `503` | [`900008`](#err-900008) | 微信上游调用超时或失败。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="wechat-renew"></a>
### 续期微信登录

`POST /api/wechat/auth/renew`

供小程序临近令牌到期时后台调用。后端校验当前微信令牌和账号，以本次登录的最晚到期时间为上限续签。**旧令牌可用到原到期时间**，退出或账号版本变化时同时失效。

**请求**

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `Authorization` | 请求头，字符串 | — | 是 | 有效的微信 `Bearer` 令牌。 |

```http
POST /api/wechat/auth/renew
Authorization: Bearer wechat_token_example
```

无请求体。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "登录已续期。",
  "data": {
    "access_token": "wechat_renewed_token_example",
    "token_type": "bearer",
    // 距返回令牌到期的秒数，受本次会话截止时间限制。
    "expires_in": 1800
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功为 `0`。 |
| `message` | 字符串 | 成功续签为「登录已续期。」。已无法继续延长时为「当前登录仍有效。」。 |
| `data` | 对象 | 当前可用令牌。 |
| `data.access_token` | 字符串 | 续签后的令牌。期限无法延长时返回请求中的当前令牌。 |
| `data.token_type` | 字符串 | 固定为 `bearer`。 |
| `data.expires_in` | 整数，秒 | 当前返回令牌的剩余有效时间。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `401` | [`200001`](#err-200001) · [`200002`](#err-200002) | 缺少令牌、令牌已失效或用途不符，或旧令牌缺少会话截止声明。 |
| `401` | [`200003`](#err-200003) · [`200004`](#err-200004) | 令牌已撤销，或账号已停用或注销。 |
| `503` | [`900004`](#err-900004) · [`900007`](#err-900007) | JWT 密钥或微信 AppID 未配置。 |

<a id="wechat-me"></a>
### 读取微信本人资料

`GET /api/wechat/auth/me`

小程序登录成功后及持有有效会话进入“我的”时读取当前身份、头像和脱敏电话。预约确认页后续接入。**微信本人**。使用微信 Bearer Token。

**请求**

无请求体。

请求示例

```http
GET /api/wechat/auth/me
Authorization: Bearer <微信令牌>
```

读取本人资料时不会返回真实电话、微信身份标识或会话密钥。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "id": 9,
    "display_name": "体验顾客",
    "role": "customer",
    "is_active": true,
    "booking_phone_masked": "138****0000",
    "booking_restricted_until": null,
    "avatar": {
      "media_id": 12,
      "url": "https://media.example.com/demo/12.jpg?signature=example",
      "expires_at": "2030-01-01T02:10:00Z",
      "mime_type": "image/jpeg",
      "byte_size": 184320,
      "width_px": 960,
      "height_px": 640,
      "usage_location": "avatar",
      "group_sort_order": 0,
      "caption": "",
      "is_visible": true,
      "display_image": {
        "url": "https://media.example.com/demo/12.jpg?x-oss-process=image%2Fresize%2Cl_384%2Climit_1%2Fquality%2CQ_85&signature=display-example",
        "expires_at": "2030-01-01T02:10:00Z"
      }
    }
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `data.id` | 整数 | 本人账号 ID。 |
| `data.display_name` | 字符串或 `null` | 显示名称，未设置为 `null`。 |
| `data.role` | 枚举 | `customer` 普通顾客，`operator` 运营，`admin` 管理员。 |
| `data.is_active` | 布尔值 | 账号当前是否启用。 |
| `data.booking_phone_masked` | 字符串或 `null` | 脱敏的预约联系电话，未设置时为 `null`。 |
| `data.booking_restricted_until` | 带时区日期时间或 `null` | 当前有效限制的自然截止。未受限时为 `null`。 |
| `data.avatar` | 图片对象或 `null` | 当前头像，未关联为 `null`。对象字段见[图片对象](#图片对象)。 |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 微信本人资料。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `503` | [`900007`](#err-900007) | 微信登录缺少 AppID 或 AppSecret，或微信平台不接受配置。<br>微信本人或微信预约身份核验时未配置 AppID。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="wechat-logout"></a>
### 退出微信登录

`POST /api/wechat/auth/logout`

供小程序“我的”退出按钮使用。成功后撤销该账号旧会话，前端清理本地令牌和本人资料。**微信本人**。使用微信 Bearer Token。

**请求**

无请求体。

请求示例

```http
POST /api/wechat/auth/logout
Authorization: Bearer <微信令牌>
```

服务端令该账号此前签发的令牌失效。重新登录需获取新临时码，并替换客户端或 Swagger 中的令牌。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "已退出，此账号所有设备需要重新登录。",
  // 动作成功，无额外数据。
  "data": null
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | `null` | 此操作成功后无业务数据。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `503` | [`900005`](#err-900005) | 退登、改密、重置密码或实际权限变更时要递增令牌版本，但达到范围上限。 |
| `503` | [`900007`](#err-900007) | 微信登录缺少 AppID 或 AppSecret，或微信平台不接受配置。<br>微信本人或微信预约身份核验时未配置 AppID。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="wechat-account-closure-check"></a>
### 检查微信顾客注销条件

`GET /api/wechat/auth/account-closure`

小程序点「继续注销」后、弹出二次确认前使用。需要有效的微信 Bearer Token。无路径参数、查询参数和请求体，无需微信临时码。

```http
GET /api/wechat/auth/account-closure
Authorization: Bearer <微信令牌>
```

**成功响应（HTTP 200，Cache-Control: no-store）**

```json
{"code": 0, "message": "可以继续注销。", "data": null}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 0 表示本次检查通过。 |
| `message` | 字符串 | 检查结果提示。 |
| `data` | `null` | 无业务数据。 |

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `401` | [`200001`](#err-200001) 至 [`200004`](#err-200004) | 微信令牌缺失、无效、失效或账号不可用。 |
| `403` | [`200020`](#err-200020) | 此账号关联后台访问权限，由门店处理。 |
| `409` | [`200021`](#err-200021) | 已确认或服务中的预约尚未结束或结束未满 7 天。 |

检查无写入副作用。实际注销仍须二次确认并由提交接口在事务内重新检查。

<a id="wechat-account-closure"></a>
### 注销微信顾客账号

`POST /api/wechat/auth/account-closure`

供小程序「注销账号」页二次确认后提交。**微信顾客本人**。后台账号及运营身份由门店处理。

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `code` | 字符串 | — | 是 | 1–512 字符，二次确认后取得的一次性微信临时码。必须与当前令牌的微信身份一致。 |
| `confirm` | 布尔值 | — | 是 | 必须是 JSON 的 `true`。省略、`null`、字符串均不接受。 |

```http
POST /api/wechat/auth/account-closure
Authorization: Bearer <微信令牌>
Content-Type: application/json
```

```jsonc
{
  "code": "示例临时码",
  "confirm": true // 用户已确认清理，粘贴到 Swagger 时移除注释
}
```

**成功响应（HTTP 200）**

```json
{"code": 0, "message": "账号已注销。", "data": null}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功为 0。 |
| `message` | 字符串 | 操作结果。 |
| `data` | `null` | 无业务数据。 |

前端成功后清空令牌与个人资料缓存。未结单在原服务结束满 7 天前拦截；满 7 天则后台显示已关闭、结果未核实。有效预约限制按原截止时间保留。同一微信再次登录获得新账号，旧令牌返回 `401 / 200004`。头像解绑立即生效，OSS 原文件随后清理。

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `401` | [`200019`](#err-200019) | 微信临时码无效、过期或已使用。 |
| `403` | [`200020`](#err-200020) | 后台账号及运营、管理员身份。 |
| `403` | [`200022`](#err-200022) | 换码身份与当前微信账号不一致。 |
| `409` | [`200021`](#err-200021) | 仍有未结束或未满 7 天的未结单。 |
| `422` | [`100001`](#err-100001) | 请求字段校验失败，查看 `data.errors`。 |
| `500` | [`900099`](#err-900099) | 身份摘要配置异常且影响有效限制时，事务整体拒绝。 |

<a id="wechat-phone"></a>
### 保存本人预约联系电话

`PUT /api/wechat/profile/booking-phone`

个人资料页首次填写或修改预约联系电话。小程序预约确认页用同一接口首次补填，并读取响应中的脱敏号码回显。**微信本人**，使用微信 Bearer Token。

**请求**

JSON 请求体

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `booking_phone` | 字符串 | — | 是 | 11 位中国大陆手机号，以 `1` 开头且第二位为 `3–9`。省略、空串及 `null` 校验失败。 |

请求示例

```http
PUT /api/wechat/profile/booking-phone
Authorization: Bearer <微信令牌>
Content-Type: application/json
```

```jsonc
{
  // 字符串示例，测试时换成测试号码。
  "booking_phone": "13800000000"
}
```

只校验手机号格式。号码用于之后新建的预约，已有电话快照保留原值。号码可以和其他账号相同。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "联系电话已保存。",
  "data": {
    "booking_phone_masked": "138****0000"
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 脱敏电话。 |
| `data.booking_phone_masked` | 字符串或 `null` | 脱敏的预约联系电话，未设置时为 `null`。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `422` | [`100113`](#err-100113) | 字段值不符合所要求的格式，例如预约联系电话的号段不合规则或分类名含控制字符。 在 `data.errors[]` 中返回。 |
| `503` | [`900007`](#err-900007) | 微信登录缺少 AppID 或 AppSecret，或微信平台不接受配置。<br>微信本人或微信预约身份核验时未配置 AppID。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="wechat-profile"></a>
### 保存微信显示名称

`PUT /api/wechat/profile`

小程序个人资料页单独保存显示名称。**微信本人**，使用微信 Bearer Token。

**请求**

JSON 请求体

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `display_name` | 字符串 | — | 是 | 去首尾空格后 1–50 字符。省略、空白及 `null` 校验失败。 |

请求示例

```http
PUT /api/wechat/profile
Authorization: Bearer <微信令牌>
Content-Type: application/json
```

```json
{
  "display_name": "体验顾客"
}
```

响应中的头像为当前头像。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "个人资料已保存。",
  "data": {
    "id": 9,
    "display_name": "体验顾客",
    "avatar": {
      "media_id": 12,
      "url": "https://media.example.com/demo/12.jpg?signature=example",
      "expires_at": "2030-01-01T02:10:00Z",
      "mime_type": "image/jpeg",
      "byte_size": 184320,
      "width_px": 960,
      "height_px": 640,
      "usage_location": "avatar",
      "group_sort_order": 0,
      "caption": "",
      "is_visible": true,
      "display_image": {
        "url": "https://media.example.com/demo/12.jpg?x-oss-process=image%2Fresize%2Cl_384%2Climit_1%2Fquality%2CQ_85&signature=display-example",
        "expires_at": "2030-01-01T02:10:00Z"
      }
    }
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 本人资料。 |
| `data.id` | 整数 | 本人账号 ID。 |
| `data.display_name` | 字符串或 `null` | 显示名称，未设置为 `null`。 |
| `data.avatar` | 图片对象或 `null` | 当前头像，未关联为 `null`。对象字段见[图片对象](#图片对象)。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `503` | [`900007`](#err-900007) | 微信登录缺少 AppID 或 AppSecret，或微信平台不接受配置。<br>微信本人或微信预约身份核验时未配置 AppID。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="wechat-avatar"></a>
### 上传或更换微信头像

`POST /api/wechat/profile/avatar`

小程序个人资料页选图并确认后上传，服务端成功时替换当前微信账号的头像。**微信本人**，使用微信 Bearer Token。

**请求**

表单字段

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `image` | 文件 | — | 是 | 真实内容为 JPEG、PNG 或 WebP。默认上限 5 MiB、2000 万像素，取当前后端配置。 |

请求示例，替换令牌和本地文件名。`curl.exe -F` 会自动生成文件表单和边界。

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/wechat/profile/avatar" -H "Authorization: Bearer <微信令牌>" -F "image=@avatar.jpg"
```

成功后返回新头像签名地址。原头像解除关联后由清理流程处理。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "头像已更新。",
  "data": {
    "id": 9,
    "display_name": "体验顾客",
    "avatar": {
      "media_id": 12,
      "url": "https://media.example.com/demo/12.jpg?signature=example",
      "expires_at": "2030-01-01T02:10:00Z",
      "mime_type": "image/jpeg",
      "byte_size": 184320,
      "width_px": 960,
      "height_px": 640,
      "usage_location": "avatar",
      "group_sort_order": 0,
      "caption": "",
      "is_visible": true,
      "display_image": {
        "url": "https://media.example.com/demo/12.jpg?x-oss-process=image%2Fresize%2Cl_384%2Climit_1%2Fquality%2CQ_85&signature=display-example",
        "expires_at": "2030-01-01T02:10:00Z"
      }
    }
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 本人资料。 |
| `data.id` | 整数 | 本人账号 ID。 |
| `data.display_name` | 字符串或 `null` | 显示名称，未设置为 `null`。 |
| `data.avatar` | 图片对象或 `null` | 当前头像，未关联为 `null`。对象字段见[图片对象](#图片对象)。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`600005`](#err-600005) | 绑定的文件不存在、不处于可引用状态、路径不受管或当前操作者无权建立该新关联。<br>删除时记录不存在、仍在上传或不属于受管文件。<br>上传中遭遇并发清理而不能确认文件可用。 |
| `413` | [`600001`](#err-600001) | 上传时文件原始字节数超限。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `422` | [`600002`](#err-600002) | 图片实际内容不在支持的 JPEG、PNG、WebP 格式中，例如可识别的 GIF 或 SVG。 |
| `422` | [`600003`](#err-600003) | 上传文件为空、损坏或图片无法完整解码。 |
| `422` | [`600004`](#err-600004) | 图片解码后的像素数超过限制，或解码器触发超大图保护。 |
| `503` | [`900007`](#err-900007) | 微信登录缺少 AppID 或 AppSecret，或微信平台不接受配置。<br>微信本人或微信预约身份核验时未配置 AppID。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

## 5. 后台登录与本人资料

<a id="admin-login"></a>
### 后台账号密码登录

`POST /api/admin/auth/login`

管理员或运营凭已开通的用户名和密码登录。 登录请求无需已有令牌。

**请求**

表单字段

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `username` | 字符串 | — | 是 | 3–32 位 ASCII 字母、数字或下划线，服务端统一小写。 |
| `password` | 字符串 | — | 是 | 密码，15–128 字符，保留首尾空格和大小写。 |
| `grant_type` | 字符串 | — | 否 | 本端允许省略，填写时固定 `password`。 |
| `scope` | 字符串 | `""` | 否 | OAuth 表单预留项，业务可留空。 |
| `client_id` | 字符串 | — | 否 | OAuth 表单预留项，业务可省略。 |
| `client_secret` | 字符串 | — | 否 | OAuth 表单预留项，业务可省略。 |

请求示例

```http
POST /api/admin/auth/login
Content-Type: application/x-www-form-urlencoded

grant_type=password&username=operator_demo&password=Example-Only-Password-123&scope=&client_id=&client_secret=
```

授权框可通过此入口获取令牌。`must_change_password=true` 时先执行本人改密。锁定期响应为 `429`，`Retry-After` 给出剩余秒数。

**成功响应（HTTP 200）**

```jsonc
{
  "access_token": "admin_token_example",
  "token_type": "bearer",
  "expires_in": 1800,
  // 为 true 时先完成本人改密。
  "must_change_password": false
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `access_token` | 字符串 | 用于构造请求头 `Authorization: Bearer <token>`。 |
| `token_type` | 枚举 | 固定为 `bearer`。 |
| `expires_in` | 整数，秒 | 签发时配置的有效期，默认 `1800` 秒。 |
| `must_change_password` | 布尔值 | 是否需要先修改临时密码。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `401` | [`200005`](#err-200005) | 后台登录的账号或密码不匹配。<br>本人改密提供的原密码不匹配。<br>管理员重置别人密码时，操作者自己的密码不匹配。 |
| `403` | [`200006`](#err-200006) | 后台密码登录时没有管理员或运营角色，或账号停用。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `422` | [`200010`](#err-200010) | 后台登录或创建账号时，用户名不是 3–32 位 ASCII 字母、数字或下划线。 |
| `422` | [`200011`](#err-200011) | 后台登录或创建账号时，提供的密码长度不合规则。<br>修改或重置目标新密码时没有满足 15–128 字符。带 128 字符上限的密码字段超长时也可作为字段错误返回。 |
| `429` | [`200009`](#err-200009) | 已存在账号的后台登录、验证原密码或验证管理员密码达到失败阈值并处于冷却期，读取 Retry-After 得到剩余秒数。 |
| `503` | [`900004`](#err-900004) | 后台或微信签发 JWT 时没有可用的密钥。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="admin-me"></a>
### 读取后台本人资料

`GET /api/admin/auth/me`

用登录后的令牌读取当前角色、改密状态和本人资料。 **管理员、运营本人**。使用后台 Bearer Token，临时密码账号也可调用。

**请求**

无请求体。

请求示例

```http
GET /api/admin/auth/me
Authorization: Bearer <后台令牌>
```

使用临时密码获得的令牌也可访问。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "id": 6,
    "username": "operator_demo",
    "role": "operator",
    "is_active": true,
    "must_change_password": false,
    "display_name": "体验运营",
    "avatar": {
      "media_id": 11,
      "url": "https://media.example.com/demo/11.jpg?signature=example",
      "expires_at": "2030-01-01T02:10:00Z",
      "mime_type": "image/jpeg",
      "byte_size": 184320,
      "width_px": 960,
      "height_px": 640,
      "usage_location": "avatar",
      "group_sort_order": 0,
      "caption": "",
      "is_visible": true,
      "display_image": {
        "url": "https://media.example.com/demo/11.jpg?x-oss-process=image%2Fresize%2Cl_384%2Climit_1%2Fquality%2CQ_85&signature=display-example",
        "expires_at": "2030-01-01T02:10:00Z"
      }
    }
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 后台本人资料。 |
| `data.id` | 整数 | 账号 ID。 |
| `data.username` | 字符串或 `null` | 后台登录名。微信注册账号可为 `null`。 |
| `data.role` | 枚举 | `customer` 普通顾客，`operator` 运营，`admin` 管理员。 |
| `data.is_active` | 布尔值 | 账号当前是否启用。 |
| `data.must_change_password` | 布尔值 | 是否需要先修改临时密码。 |
| `data.display_name` | 字符串或 `null` | 显示名称，未设置为 `null`。 |
| `data.avatar` | 图片对象或 `null` | 当前头像，未关联为 `null`。对象字段见[图片对象](#图片对象)。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="admin-change-password"></a>
### 修改本人后台密码

`POST /api/admin/auth/change-password`

修改现有密码或完成临时密码的首次变更。 **管理员、运营本人**。使用后台 Bearer Token，临时密码账号也可调用。

**请求**

JSON 请求体

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `old_password` | 字符串 | — | 是 | 登录者原密码，最多 128 字符，保留原始内容。 |
| `new_password` | 字符串 | — | 是 | 新密码，15–128 字符，不能与原密码相同。 |

请求示例

```http
POST /api/admin/auth/change-password
Authorization: Bearer <后台令牌>
Content-Type: application/json
```

```jsonc
{
  "old_password": "Example-Only-Password-123",
  // 不能与原密码相同。保存成功后使用新密码登录。
  "new_password": "Example-New-Password-456"
}
```

修改后旧令牌全部失效。原密码验证失败可能返回带 `Retry-After` 的 `429`。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "密码已修改，请使用新密码重新登录。",
  // 动作成功，无额外数据。
  "data": null
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | `null` | 此操作成功后无业务数据。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `401` | [`200005`](#err-200005) | 后台登录的账号或密码不匹配。<br>本人改密提供的原密码不匹配。<br>管理员重置别人密码时，操作者自己的密码不匹配。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `422` | [`200011`](#err-200011) | 后台登录或创建账号时，提供的密码长度不合规则。<br>修改或重置目标新密码时没有满足 15–128 字符。带 128 字符上限的密码字段超长时也可作为字段错误返回。 |
| `422` | [`200012`](#err-200012) | 本人修改密码或管理员重置目标密码时，提交的新密码能通过目标账号当前密码校验。 |
| `429` | [`200009`](#err-200009) | 已存在账号的后台登录、验证原密码或验证管理员密码达到失败阈值并处于冷却期，读取 Retry-After 得到剩余秒数。 |
| `503` | [`900005`](#err-900005) | 退登、改密、重置密码或实际权限变更时要递增令牌版本，但达到范围上限。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="admin-logout"></a>
### 退出后台登录

`POST /api/admin/auth/logout`

从服务端撤销该账号此前签发的令牌。 **管理员、运营本人**。使用后台 Bearer Token，临时密码账号也可调用。

**请求**

无请求体。

请求示例

```http
POST /api/admin/auth/logout
Authorization: Bearer <后台令牌>
```

Swagger 授权框的 Logout 只清除 Swagger 本地授权。需要服务端失效时调用本接口。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "已退出，此账号所有设备需要重新登录。",
  // 动作成功，无额外数据。
  "data": null
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | `null` | 此操作成功后无业务数据。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `503` | [`900005`](#err-900005) | 退登、改密、重置密码或实际权限变更时要递增令牌版本，但达到范围上限。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="admin-profile"></a>
### 保存后台显示名称

`PUT /api/admin/profile`

后台个人资料编辑显示名称。 **已改密的管理员、运营**。使用后台 Bearer Token。

**请求**

JSON 请求体

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `display_name` | 字符串 | — | 是 | 去首尾空格后 1–50 字符。省略、空白及 `null` 校验失败。 |

请求示例

```http
PUT /api/admin/profile
Authorization: Bearer <后台令牌>
Content-Type: application/json
```

```json
{
  "display_name": "体验运营"
}
```

只改本人显示名称，登录名仍使用原值。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "个人资料已保存。",
  "data": {
    "id": 6,
    "display_name": "体验运营",
    "avatar": {
      "media_id": 11,
      "url": "https://media.example.com/demo/11.jpg?signature=example",
      "expires_at": "2030-01-01T02:10:00Z",
      "mime_type": "image/jpeg",
      "byte_size": 184320,
      "width_px": 960,
      "height_px": 640,
      "usage_location": "avatar",
      "group_sort_order": 0,
      "caption": "",
      "is_visible": true,
      "display_image": {
        "url": "https://media.example.com/demo/11.jpg?x-oss-process=image%2Fresize%2Cl_384%2Climit_1%2Fquality%2CQ_85&signature=display-example",
        "expires_at": "2030-01-01T02:10:00Z"
      }
    }
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 本人资料。 |
| `data.id` | 整数 | 本人账号 ID。 |
| `data.display_name` | 字符串或 `null` | 显示名称，未设置为 `null`。 |
| `data.avatar` | 图片对象或 `null` | 当前头像，未关联为 `null`。对象字段见[图片对象](#图片对象)。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="admin-avatar"></a>
### 上传或更换后台头像

`POST /api/admin/profile/avatar`

上传文件并立即关联为当前后台账号头像。 **已改密的管理员、运营**。使用后台 Bearer Token。

**请求**

表单字段

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `image` | 文件 | — | 是 | 真实内容为 JPEG、PNG 或 WebP。默认上限 5 MiB、2000 万像素，取当前后端配置。 |

请求示例，替换令牌和本地文件名。`curl.exe -F` 会自动生成文件表单和边界。

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/admin/profile/avatar" -H "Authorization: Bearer <后台令牌>" -F "image=@avatar.jpg"
```

成功后返回新头像。原头像解除关联后由清理流程处理。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "头像已更新。",
  "data": {
    "id": 6,
    "display_name": "体验运营",
    "avatar": {
      "media_id": 11,
      "url": "https://media.example.com/demo/11.jpg?signature=example",
      "expires_at": "2030-01-01T02:10:00Z",
      "mime_type": "image/jpeg",
      "byte_size": 184320,
      "width_px": 960,
      "height_px": 640,
      "usage_location": "avatar",
      "group_sort_order": 0,
      "caption": "",
      "is_visible": true,
      "display_image": {
        "url": "https://media.example.com/demo/11.jpg?x-oss-process=image%2Fresize%2Cl_384%2Climit_1%2Fquality%2CQ_85&signature=display-example",
        "expires_at": "2030-01-01T02:10:00Z"
      }
    }
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 本人资料。 |
| `data.id` | 整数 | 本人账号 ID。 |
| `data.display_name` | 字符串或 `null` | 显示名称，未设置为 `null`。 |
| `data.avatar` | 图片对象或 `null` | 当前头像，未关联为 `null`。对象字段见[图片对象](#图片对象)。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`600005`](#err-600005) | 绑定的文件不存在、不处于可引用状态、路径不受管或当前操作者无权建立该新关联。<br>删除时记录不存在、仍在上传或不属于受管文件。<br>上传中遭遇并发清理而不能确认文件可用。 |
| `413` | [`600001`](#err-600001) | 上传时文件原始字节数超限。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `422` | [`600002`](#err-600002) | 图片实际内容不在支持的 JPEG、PNG、WebP 格式中，例如可识别的 GIF 或 SVG。 |
| `422` | [`600003`](#err-600003) | 上传文件为空、损坏或图片无法完整解码。 |
| `422` | [`600004`](#err-600004) | 图片解码后的像素数超过限制，或解码器触发超大图保护。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

## 6. 账号管理

<a id="admin-users"></a>
### 查询账号列表

`GET /api/admin/users`

PC「账号管理」统一查询微信和后台账号，按编号升序返回，可为授权、启停或重置密码定位目标。 **仅已改密的管理员**。使用后台 Bearer Token，返回 `Cache-Control: no-store`。

**请求**

Query 参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `offset` | 整数 | `0` | 否 | 跳过多少条。 允许 `0–1000000`。 |
| `limit` | 整数 | `20` | 否 | 最多返回多少条，允许 `1–100`。 |
| `user_id` | 整数 | 省略 | 否 | 精确匹配账号编号，允许 `1–2147483647`。页面搜索 `#208` 时发送 `user_id=208`。 |
| `keyword` | 字符串 | 空串 | 否 | 1–50 字符的昵称内容按字面包含匹配，先去除首尾空白。空白或省略时不筛选昵称。 |
| `login_type` | 枚举 | 省略 | 否 | `wechat` 查 `wechat_openid` 有值的账号，`password` 查 `username` 有值的账号。省略查全部。 |

无请求体。多个条件同时提交时需全部匹配。账号同时具备两种登录方式时，任一种筛选均可查到。

请求示例

```http
GET /api/admin/users?offset=0&limit=20&user_id=6&login_type=password
Authorization: Bearer <后台令牌>
```

例如按昵称「小白」搜索微信账号，使用 `GET /api/admin/users?offset=0&limit=20&keyword=%E5%B0%8F%E7%99%BD&login_type=wechat`。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    // 筛选后未分页的匹配总数。
    "total": 1,
    "offset": 0,
    "limit": 20,
    "items": [
      {
        "id": 6,
        "username": "operator_demo",
        "role": "operator",
        "is_active": true,
        "must_change_password": false,
        "display_name": "运营示例",
        "has_wechat_identity": false,
        "booking_phone_masked": null
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `data.total` | 整数 | 筛选后、分页前的匹配总数。 |
| `data.offset` | 整数 | 当前查询跳过的记录数。 |
| `data.limit` | 整数 | 每页最多返回的记录数。 |
| `data.items` | 账号对象数组 | 无匹配记录为 `[]`。元素在[账号对象字段](#type-user)基础上增加以下三项。 |
| `data.items[].display_name` | 字符串或 `null` | 用户当前昵称，未设置返回 `null`。 |
| `data.items[].has_wechat_identity` | 布尔值 | 每条必返。是否已保存 OpenID，由服务端计算。 |
| `data.items[].booking_phone_masked` | 字符串或 `null` | 每条必返。服务端从顾客当前预约联系电话保留前三位及末四位，中间用星号遮盖。未填写返回 `null`。 |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 分页数据。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="admin-user-create"></a>
### 创建后台账号

`POST /api/admin/users`

创建普通或运营账号并设置初始密码。PC「新增运营账号」显式提交 `role=operator`。 **仅已改密的管理员**。使用后台 Bearer Token。

**请求**

JSON 请求体

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `username` | 字符串 | — | 是 | 3–32 位 ASCII 字母、数字或下划线，服务端统一小写。 |
| `password` | 字符串 | — | 是 | 密码，15–128 字符，保留首尾空格和大小写。 |
| `role` | 枚举 | `customer` | 否 | `customer` 普通账号或 `operator` 运营。 |

请求示例

```http
POST /api/admin/users
Authorization: Bearer <后台令牌>
Content-Type: application/json
```

```jsonc
{
  "username": "operator_example",
  "password": "Example-Temporary-789",
  // 可省略。省略时创建普通账号 customer。
  "role": "operator"
}
```

新账号的 `must_change_password` 为 `true`。需要后台登录则角色须有后台访问资格。账号创建无需提交头像、微信标识或账号 ID。

**成功响应（HTTP 201）**

```json
{
  "code": 0,
  "message": "账号已创建。",
  "data": {
    "id": 7,
    "username": "operator_example",
    "role": "operator",
    "is_active": true,
    "must_change_password": true
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 账号对象。 |
| `data.id` | 整数 | 账号 ID。 |
| `data.username` | 字符串或 `null` | 后台登录名。微信注册账号可为 `null`。 |
| `data.role` | 枚举 | `customer` 普通顾客，`operator` 运营，`admin` 管理员。 |
| `data.is_active` | 布尔值 | 账号当前是否启用。 |
| `data.must_change_password` | 布尔值 | 是否需要先修改临时密码。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `409` | [`200014`](#err-200014) | 创建账号时用户名已经存在，包括同时提交重复用户名而由数据库拦截。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `422` | [`200010`](#err-200010) | 后台登录或创建账号时，用户名不是 3–32 位 ASCII 字母、数字或下划线。 |
| `422` | [`200011`](#err-200011) | 后台登录或创建账号时，提供的密码长度不合规则。<br>修改或重置目标新密码时没有满足 15–128 字符。带 128 字符上限的密码字段超长时也可作为字段错误返回。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="admin-user-access"></a>
### 更新账号权限及启停

`PUT /api/admin/users/{user_id}/access`

PC 账号列表确认后赋予或撤回运营权限，或启用、停用目标账号。 **仅已改密的管理员**。使用后台 Bearer Token。

**请求**

路径参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `user_id` | 正整数 | — | 是 | 账号 ID，必须填在路径中。 最大为 `2147483647`。 |

JSON 请求体

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `role` | 枚举 | — | 否 | 省略保留。提交 `customer` 或 `operator`，`null` 无效。 |
| `is_active` | 严格布尔值 | — | 否 | 省略保留。`true` 启用，`false` 停用；`null`、数字和字符串无效。 |

请求示例

```http
PUT /api/admin/users/6/access
Authorization: Bearer <后台令牌>
Content-Type: application/json
```

```jsonc
{
  "role": "operator",
  // 两项均可省略。只停用时可仅提交 {"is_active": false}。
  "is_active": true
}
```

管理员目标不能通过这个接口撤权或停用。省略的字段保留，`{}` 返回当前完整账号资料。角色或启停实际变更后，目标账号的旧令牌失效；空表单或重复提交相同值不增加令牌版本。

**成功响应（HTTP 200）**

```json
{
  "code": 0,
  "message": "账号权限已保存。",
  "data": {
    "id": 6,
    "username": "operator_demo",
    "role": "operator",
    "is_active": true,
    "must_change_password": false
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 账号对象。 |
| `data.id` | 整数 | 账号 ID。 |
| `data.username` | 字符串或 `null` | 后台登录名。微信注册账号可为 `null`。 |
| `data.role` | 枚举 | `customer` 普通顾客，`operator` 运营，`admin` 管理员。 |
| `data.is_active` | 布尔值 | 账号当前是否启用。 |
| `data.must_change_password` | 布尔值 | 是否需要先修改临时密码。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`200013`](#err-200013) | 更新权限或重置密码时，目标账号 ID 对应记录不存在。 |
| `409` | [`200015`](#err-200015) | 尝试从权限/启停接口修改管理员目标账号。 |
| `409` | [`200017`](#err-200017) | 修改权限加载目标后，等待锁期间该账号已不存在。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `503` | [`900005`](#err-900005) | 退登、改密、重置密码或实际权限变更时要递增令牌版本，但达到范围上限。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="admin-user-reset"></a>
### 重置账号临时密码

`POST /api/admin/users/{user_id}/reset-password`

管理员验证自己密码后，为目标非管理员账号设置临时密码。PC 列表对已设置后台登录名的非管理员账号提供此操作。 **仅已改密的管理员**。使用后台 Bearer Token。

**请求**

路径参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `user_id` | 正整数 | — | 是 | 账号 ID，必须填在路径中。 最大为 `2147483647`。 |

JSON 请求体

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `admin_password` | 字符串 | — | 是 | 当前管理员本人的密码，最多 128 字符。 |
| `temporary_password` | 字符串 | — | 是 | 目标账号的新临时密码，15–128 字符，不能与该账号原密码相同。 |

请求示例

```http
POST /api/admin/users/6/reset-password
Authorization: Bearer <后台令牌>
Content-Type: application/json
```

```jsonc
{
  // 操作者自己的密码。
  "admin_password": "Example-Only-Password-123",
  // 目标账号下一次登录使用的临时密码。
  "temporary_password": "Example-Temporary-789"
}
```

成功后目标账号的旧令牌失效。管理员自己忘记密码应使用本地恢复命令。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "密码已重置，目标账号下次登录必须先修改临时密码。",
  // 动作成功，无额外数据。
  "data": null
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | `null` | 此操作成功后无业务数据。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `401` | [`200005`](#err-200005) | 后台登录的账号或密码不匹配。<br>本人改密提供的原密码不匹配。<br>管理员重置别人密码时，操作者自己的密码不匹配。 |
| `404` | [`200013`](#err-200013) | 更新权限或重置密码时，目标账号 ID 对应记录不存在。 |
| `409` | [`200016`](#err-200016) | 尝试从管理员重置接口修改管理员目标账号的密码。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `422` | [`200011`](#err-200011) | 后台登录或创建账号时，提供的密码长度不合规则。<br>修改或重置目标新密码时没有满足 15–128 字符。带 128 字符上限的密码字段超长时也可作为字段错误返回。 |
| `422` | [`200012`](#err-200012) | 本人修改密码或管理员重置目标密码时，提交的新密码能通过目标账号当前密码校验。 |
| `429` | [`200009`](#err-200009) | 已存在账号的后台登录、验证原密码或验证管理员密码达到失败阈值并处于冷却期，读取 Retry-After 得到剩余秒数。 |
| `503` | [`900005`](#err-900005) | 退登、改密、重置密码或实际权限变更时要递增令牌版本，但达到范围上限。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

## 7. 可约时间与本人预约

<a id="booking-slots"></a>
### 查询可预约时间

`GET /api/services/{service_id}/time-slots`

选择日期后查询养生项目的候选开始时刻及余量。 公开，可直接调用。

**请求**

路径参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `service_id` | 正整数 | — | 是 | 项目 ID，必须填在路径中。 |

Query 参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `date` | 日期字符串 | — | 是 | `YYYY-MM-DD`，按门店当地日期填写。须在当天至开放的最后一天内。 |

无请求体。

请求示例

```http
GET /api/services/12/time-slots?date=2030-01-01
```

测试时替换成门店开放范围内的日期。查询不占位，创建时重新计算完整区间的容量。满足时间规则但已满或暂停的卡片返回 `available: false` 并附原因。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "service_id": 12,
    "date": "2030-01-01",
    "timezone": "Asia/Shanghai",
    "duration_minutes": 45,
    "slots": [
      {
        "start_time": "15:15",
        "end_time": "16:00",
        "available": true,
        // 服务加缓冲整个区间的余量。
        "remaining_capacity": 1,
        "unavailable_reason": null
      },
      {
        "start_time": "15:30",
        "end_time": "16:15",
        "available": false,
        // 服务加缓冲整个区间的余量。
        "remaining_capacity": 0,
        "unavailable_reason": "capacity_full"
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 项目及时间卡片。 |
| `data.service_id` | 整数 | 查询的项目 ID。 |
| `data.date` | 日期字符串 | 门店当地预约日期。 |
| `data.timezone` | 字符串 | 门店时区，例如 `Asia/Shanghai`。 |
| `data.duration_minutes` | 整数，分钟 | 当前服务时长。 |
| `data.slots` | 对象数组 | 候选时间卡片，可能为空。 |
| `data.slots[].start_time` | 字符串，`HH:MM` | 门店当地服务开始时刻。 |
| `data.slots[].end_time` | 字符串，`HH:MM` | 门店当地服务结束时刻，缓冲单独计入占用。 |
| `data.slots[].available` | 布尔值 | 本次查询时是否还有容量。 |
| `data.slots[].remaining_capacity` | 整数 | 服务加缓冲整个区间的有效剩余名额，暂停为 `0`。 |
| `data.slots[].unavailable_reason` | 枚举或 `null` | 暂停为 `booking_paused`，容量不足为 `capacity_full`，可约时为 `null`。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`300001`](#err-300001) | 查询门店资料或预约选时、创建时，门店尚未配置。 |
| `404` | [`400001`](#err-400001) | 所选项目不存在或已下架。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `422` | [`500006`](#err-500006) | 可预约时间查询或新预约提交的日期早于当天，或超过开放日期范围。 |
| `422` | [`500007`](#err-500007) | 对生活服务尝试线上选时或提交新预约。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="booking-create"></a>
### 提交本人预约

`POST /api/bookings`

从选时结果提交一笔预约。微信顾客需先[保存预约电话](#wechat-phone)。服务端读取账号的当前号码并生成快照。**微信本人**。

**请求**

JSON 请求体

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `service_id` | 正整数 | — | 是 | 已上架且可预约的养生项目 ID。 |
| `date` | 日期字符串 | — | 是 | `YYYY-MM-DD`，门店当地预约日期。 |
| `start_time` | 时间字符串 | — | 是 | 例如 `15:15`，秒须为零，不带时区。选择时间查询返回的开始时刻。 |
| `request_id` | UUIDv4 字符串 | — | 是 | 客户端为一次新预约生成。**同次重试沿用原编号**。 |
| `note` | 字符串或 `null` | `null` | 否 | 到店备注，最多 500 字符。省略、`null` 或只有空白统一按无备注保存。 |

请求示例

```http
POST /api/bookings
Authorization: Bearer <微信令牌>
Content-Type: application/json
```

```jsonc
{
  "service_id": 12,
  // 替换为当前门店开放范围内的真实测试日期和查询到的开始时刻。
  "date": "2030-01-01",
  "start_time": "15:15",
  // 示例为 UUIDv4。新预约重新生成，网络重试继续使用同一个值。
  "request_id": "f420f858-41ec-43f2-8683-f27eaf4fab9c",
  // 可省略。null 或纯空白表示不填备注。
  "note": "预计提前五分钟到店"
}
```

账号来自令牌，联系电话由当前账号复制为快照。**同账号同编号同内容重试仍返回 201、原预约 ID 及当前状态**。内容以项目、原始开始时间和规范化备注比较。改约后仍用改约前的时间识别原创建请求，成功重试返回当前时间与状态。查询与提交之间的余量可能变化。

**成功响应（HTTP 201）**

```jsonc
{
  "code": 0,
  "message": "预约已确认。",
  "data": {
    "id": 18,
    "user_id": 9,
    "service_id": 12,
    "service_name_snapshot": "肩背舒缓",
    "price_cent_snapshot": 8900,
    "booking_phone_snapshot_masked": "138****0000",
    "note": "预计提前五分钟到店",
    "start_at": "2030-01-01T15:15:00+08:00",
    "end_at": "2030-01-01T16:00:00+08:00",
    // 服务结束后另加门店缓冲时间。
    "occupied_until": "2030-01-01T16:15:00+08:00",
    "status": "confirmed",
    "request_id": "f420f858-41ec-43f2-8683-f27eaf4fab9c",
    "created_at": "2030-01-01T10:00:00+08:00"
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 预约对象。 |
| `data.id` | 整数 | 预约 ID，供本人详情路径使用。 |
| `data.user_id` | 整数 | 发起预约的登录账号 ID。 |
| `data.service_id` | 整数 | 服务项目 ID。 |
| `data.service_name_snapshot` | 字符串 | 创建时的服务名称快照。 |
| `data.price_cent_snapshot` | 整数，分 | 创建时的价格快照。 |
| `data.booking_phone_snapshot_masked` | 字符串或 `null` | 创建时保存的预约联系电话快照的脱敏值，匿名化后可为空。 |
| `data.note` | 字符串或 `null` | 到店备注，无备注为 `null`。 |
| `data.start_at` | 日期时间字符串 | 服务开始时间，带门店时区偏移。 |
| `data.end_at` | 日期时间字符串 | 服务结束时间，带门店时区偏移。 |
| `data.occupied_until` | 日期时间字符串 | 含缓冲的占用截止时间，带门店时区偏移。 |
| `data.status` | 枚举 | `confirmed` 已确认，`in_service` 服务中，`completed` 已完成，`cancelled` 已取消，`no_show` 已爽约。 |
| `data.request_id` | UUIDv4 字符串 | 创建请求编号。 |
| `data.created_at` | 日期时间字符串 | 创建时间，带门店时区偏移。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`300001`](#err-300001) | 查询门店资料或预约选时、创建时，门店尚未配置。 |
| `404` | [`400001`](#err-400001) | 所选项目不存在或已下架。 |
| `409` | [`500001`](#err-500001) | 创建新预约时，服务及缓冲覆盖的任一段已无容量。 |
| `409` | [`500009`](#err-500009) | 同一个账号复用已有 request_id，但项目、开始时间或清理后的备注已改变。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `422` | [`500002`](#err-500002) | 新预约的开始时间虽然在未来，但没有满足门店配置的最少提前分钟数。 |
| `403` | [`500024`](#err-500024) | 新建预约时顾客有有效限制。`message` 中的截止时间按门店当地年月日时分秒显示，时间独占一行。 |
| `409` | [`500025`](#err-500025) | 服务或缓冲与暂停重叠。 |
| `422` | [`500003`](#err-500003) | 提交新预约时，开始时刻等于或早于门店当前时间。 |
| `422` | [`500004`](#err-500004) | 提交新预约时，服务早于开门，或服务与缓冲未能在关门前结束。 |
| `422` | [`500005`](#err-500005) | 提交的开始时间未落在相对于营业起点的开始间隔上。 |
| `422` | [`500006`](#err-500006) | 可预约时间查询或新预约提交的日期早于当天，或超过开放日期范围。 |
| `422` | [`500007`](#err-500007) | 对生活服务尝试线上选时或提交新预约。 |
| `422` | [`500008`](#err-500008) | 预约开始时间已能解析，但带了时区、非零秒或非零微秒。作为参数校验的字段错误返回。 在 `data.errors[]` 中返回。 |
| `422` | [`500010`](#err-500010) | 微信账号提交新预约前未保存当前预约联系电话。 |
| `503` | [`900007`](#err-900007) | 微信登录缺少 AppID 或 AppSecret，或微信平台不接受配置。<br>微信本人或微信预约身份核验时未配置 AppID。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="booking-list"></a>
### 查询本人预约列表

`GET /api/bookings`

供「我的预约」筛选分页与门店取消提醒，以及首页获取最近一笔已确认预约。**微信本人**。响应包含 `Cache-Control: no-store`。

**请求**

Query 参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `offset` | 整数 | `0` | 否 | 跳过多少条。 允许 `0–1000000`。 |
| `limit` | 整数 | `20` | 否 | 最多返回多少条，允许 `1–100`。 |
| `status` | 预约状态，可重复传入 | 省略时全部 | 否 | `confirmed`、`in_service`、`completed`、`cancelled`、`no_show`。重复键取并集，重复值去重。空值、`null` 字面量及未知状态校验失败。 |
| `view` | 字符串枚举 | 省略时为常规列表 | 否 | `upcoming` 排除已经到结束时间的预约，并按开始时间、预约 ID 升序排列。可与状态、偏移和页大小组合。空值、`null` 字面量及未知值校验失败。 |
| `sort` | 字符串枚举 | 原排序 | 否 | `cancelled_at_desc` 仅在单筛 `cancelled` 且省略 `view` 时生效。按取消事件时间倒序，同时间按预约 ID 倒序。空值、`null` 字面量及未知值校验失败。 |
| `include_store_cancellations` | 布尔值 | `false` | 否 | 传 `true` 附带本人近 7 天的门店取消提醒。独立于状态和分页，空值和 `null` 字面量校验失败。 |

无请求体。

请求示例

```http
GET /api/bookings?offset=0&limit=20&status=cancelled&sort=cancelled_at_desc&include_store_cancellations=true
Authorization: Bearer <微信令牌>
```

省略 `view` 时沿用常规列表。省略 `status` 则先显示已预约和服务中，两组内分别按创建时间和预约 ID 倒序。传入 `status` 时先筛选，通常按创建时间与预约 ID 倒序分页。单筛已取消并请求 `cancelled_at_desc` 时，以顾客取消、门店取消或爽约更正为取消的事件时刻排序。传入 `view=upcoming` 后按服务端时间过滤，结束时间等于当前时刻的记录排除，已开始但尚未结束的记录可进入结果。

首页查询示例

```http
GET /api/bookings?view=upcoming&status=confirmed&offset=0&limit=1
Authorization: Bearer <微信令牌>
```

无匹配预约时返回 `total: 0` 和 `items: []`。服务名称和预约时间来自原预约。封面取当前项目关联中可见的 `cover`，下架项目的本人历史仍可用。无可见封面或 OSS 签名失败时返回空封面，预约正常返回。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    // 筛选后未分页的匹配总数。
    "total": 1,
    "offset": 0,
    "limit": 20,
    "items": [
      {
        "id": 18,
        "user_id": 9,
        "service_id": 12,
        "service_name_snapshot": "肩背舒缓",
        "price_cent_snapshot": 8900,
        "booking_phone_snapshot_masked": "138****0000",
        "note": "预计提前五分钟到店",
        "start_at": "2030-01-01T15:15:00+08:00",
        "end_at": "2030-01-01T16:00:00+08:00",
        "occupied_until": "2030-01-01T16:15:00+08:00",
        "status": "cancelled",
        "request_id": "f420f858-41ec-43f2-8683-f27eaf4fab9c",
        "created_at": "2030-01-01T10:00:00+08:00",
        "service_cover": {
          // 临时链接为示例，列表仅返回缩略图地址。
          "url": "https://media.example.com/services/covers/demo.jpg?x-oss-process=image%2Fresize%2Cm_fill%2Cw_480%2Ch_360%2Climit_1",
          "expires_at": "2030-01-01T08:10:00Z"
        }
      }
    ],
    // 仅 include_store_cancellations=true 时出现，没有提醒返回 []。
    "recent_store_cancellations": [
      {
        "booking_id": 18,
        "service_name_snapshot": "肩背舒缓",
        "start_at": "2030-01-01T15:15:00+08:00",
        "cancelled_at": "2030-01-01T12:50:00+08:00"
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `data.total` | 整数 | 筛选后、分页前的匹配总数。 |
| `data.offset` | 整数 | 当前查询跳过的记录数。 |
| `data.limit` | 整数 | 每页最多返回的记录数。 |
| `data.items` | 预约对象数组 | 无匹配记录为 `[]`。元素见[预约对象字段](#type-booking)。 |
| `data.items[].service_cover` | 对象或 `null` | 当前项目的封面缩略图，不可用时为 `null`。 |
| `data.items[].service_cover.url` | 字符串 | 后端签发的临时缩略图 URL，沿用目录封面规格。 |
| `data.items[].service_cover.expires_at` | 日期时间字符串 | 缩略图链接到期时间，带时区。 |
| `data.recent_store_cancellations` | 对象数组 | 请求提醒时返回，按门店取消时间倒序。恰满 7 天的记录退出提醒，有效期内的历史由客户端决定是否提示。 |
| `data.recent_store_cancellations[].booking_id` | 整数 | 本人预约编号。 |
| `data.recent_store_cancellations[].service_name_snapshot` | 字符串 | 预约保存的服务名称。 |
| `data.recent_store_cancellations[].start_at` | 日期时间字符串 | 预约原定的开始时间，带门店时区偏移。 |
| `data.recent_store_cancellations[].cancelled_at` | 日期时间字符串 | 门店取消事件时间，带门店时区偏移。 |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 分页数据。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `503` | [`900007`](#err-900007) | 微信登录缺少 AppID 或 AppSecret，或微信平台不接受配置。<br>微信本人或微信预约身份核验时未配置 AppID。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="booking-get"></a>
### 读取本人预约详情

`GET /api/bookings/{booking_id}`

从小程序提交成功后进入本单详情，读取当前状态、历史快照和有效签到码。**微信本人**。

**请求**

路径参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `booking_id` | 正整数 | — | 是 | 预约 ID，必须填在路径中。 |

无请求体。

请求示例

```http
GET /api/bookings/18
Authorization: Bearer <微信令牌>
```

其他账号的预约也返回同样的未找到结果。本人详情附带是否由门店取消、取消原因、改约前时间、爽约标记时间和有效签到码。仅已确认且未到原服务结束时返回六位码，其他时候为 `null`。响应包含 `Cache-Control: no-store`。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "id": 18,
    "user_id": 9,
    "service_id": 12,
    "service_name_snapshot": "肩背舒缓",
    "price_cent_snapshot": 8900,
    "booking_phone_snapshot_masked": "138****0000",
    "note": "预计提前五分钟到店",
    "start_at": "2030-01-01T15:15:00+08:00",
    "end_at": "2030-01-01T16:00:00+08:00",
    // 服务结束后另加门店缓冲时间。
    "occupied_until": "2030-01-01T16:15:00+08:00",
    "status": "confirmed",
    "request_id": "f420f858-41ec-43f2-8683-f27eaf4fab9c",
    "created_at": "2030-01-01T10:00:00+08:00",
    "cancelled_by_store": false,
    "cancellation_reason": null,
    "check_in_code": "002731",
    "is_late_cancel": null,
    "triggered_booking_restriction": false,
    "previous_start_at": "2030-01-01T14:15:00+08:00",
    "no_show_marked_at": null
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 预约对象。 |
| `data.id` | 整数 | 预约 ID，供本人详情路径使用。 |
| `data.user_id` | 整数 | 发起预约的登录账号 ID。 |
| `data.service_id` | 整数 | 服务项目 ID。 |
| `data.service_name_snapshot` | 字符串 | 创建时的服务名称快照。 |
| `data.price_cent_snapshot` | 整数，分 | 创建时的价格快照。 |
| `data.booking_phone_snapshot_masked` | 字符串或 `null` | 创建时保存的预约联系电话快照的脱敏值，匿名化后可为空。 |
| `data.note` | 字符串或 `null` | 到店备注，无备注为 `null`。 |
| `data.start_at` | 日期时间字符串 | 服务开始时间，带门店时区偏移。 |
| `data.end_at` | 日期时间字符串 | 服务结束时间，带门店时区偏移。 |
| `data.occupied_until` | 日期时间字符串 | 含缓冲的占用截止时间，带门店时区偏移。 |
| `data.status` | 枚举 | `confirmed` 已确认，`in_service` 服务中，`completed` 已完成，`cancelled` 已取消，`no_show` 已爽约。 |
| `data.request_id` | UUIDv4 字符串 | 创建请求编号。 |
| `data.created_at` | 日期时间字符串 | 创建时间，带门店时区偏移。 |
| `data.cancelled_by_store` | 布尔值 | 本单由门店取消为 `true`，其余为 `false`。由服务端根据取消事件生成。 |
| `data.cancellation_reason` | 字符串或 `null` | 顾客或门店取消原因。误标爽约更正为取消时仅显示核实提示。 |
| `data.is_late_cancel` | 布尔值或 `null` | 顾客取消时区分临期与正常，其他情况为 `null`。 |
| `data.triggered_booking_restriction` | 布尔值 | 这笔预约是否曾触发限制，解除后仍可追溯。 |
| `data.check_in_code` | 字符串或 `null` | 本人预约的有效六位码，保留前导零。 |
| `data.previous_start_at` | 日期时间字符串或 `null` | 改约事件保存的原开始时间，带门店时区偏移。配合 `start_at` 展示前后时间，无改约为 `null`。 |
| `data.no_show_marked_at` | 日期时间字符串或 `null` | 门店标记本单爽约的时间，带门店时区偏移。当前状态为 `no_show` 且存在标记事件时返回，更正后为 `null`。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`500011`](#err-500011) | 预约不存在或不属于本人，均返回同样的 404。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `503` | [`900007`](#err-900007) | 微信登录缺少 AppID 或 AppSecret，或微信平台不接受配置。<br>微信本人或微信预约身份核验时未配置 AppID。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="booking-cancel-preview"></a>
### 预览顾客取消

`GET /api/bookings/{booking_id}/cancel-preview`

微信顾客在预约详情打开底部取消确认卡，或在收到 `500019`、`500020` 后重新核对影响。按服务端时间计算，不占用或释放名额。返回 `Cache-Control: no-store`。


| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `booking_id` | 正整数 | — | 是 | 属于当前微信顾客的预约。 |

无请求体。

**成功响应（HTTP 200）**。示例中已有一次临期或爽约，这笔取消将触发七天限制。

```json
{
  "code": 0,
  "message": "本次取消会计为临期取消，并触发预约限制。",
  "data": {
    "is_late_cancel": true,
    "late_cancel_threshold_minutes": 120,
    "booking_violation_count_in_window": 1,
    "booking_violation_window_days": 30,
    "restriction_days_if_cancelled": 7
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `is_late_cancel` | 布尔值 | 这笔现在取消是否临期。 |
| `late_cancel_threshold_minutes` | 整数，分钟 | 门店的临期界线，恰好达到界线算正常。 |
| `booking_violation_count_in_window` | 整数 | 当前窗口内已发生且有效的临期取消加爽约，不含本笔未提交的取消。 |
| `booking_violation_window_days` | 整数，天 | 往前统计的天数；有重置时只计重置时刻之后。 |
| `restriction_days_if_cancelled` | 整数或 `null` | 本次提交预计会新增限制的天数。没有新增限制时为 `null`。 |



| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`500011`](#err-500011) | 预约缺失或不属于本人。 |
| `409` | [`500012`](#err-500012) | 预约状态不允许取消。 |
| `409` | [`500013`](#err-500013) | 预约已开始。 |


<a id="booking-cancel"></a>
### 顾客确认取消

`POST /api/bookings/{booking_id}/cancel`

微信顾客在底部确认卡提交。锁内重算时间、次数及限制后果。相同取消内容重试返回已保存结果。若收到 `500019` 或 `500020`，前端重新预览，顾客查看最新影响后再次确认。


| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `booking_id` | 正整数 | — | 是 | 属于当前微信顾客的预约。 |
| `cancellation_reason` | 枚举 | — | 是 | `unexpected_event` 临时有事，`plan_changed` 计划变化，`wrong_time_or_service` 选错时间或项目，`other` 其他。 |
| `cancellation_note` | 字符串或 `null` | `null` | 否 | 只有选择其他时可填写非空补充，去首尾空白后至多300字。 |
| `accept_late_cancel` | 布尔值 | `false` | 临期必填 `true` | 表示顾客确认这次将计为临期。`null` 无效。 |
| `accepted_restriction_days` | 正整数或 `null` | `null` | 预计触发限制时必填 | 提交后端此前提示的天数。 |

**请求示例**

```json
{
  "cancellation_reason": "other",
  "cancellation_note": "当天无法到店",
  "accept_late_cancel": true,
  "accepted_restriction_days": 7
}
```

**成功响应（HTTP 200）**。使用[本人预约详情](#booking-get)字段。

```json
{
  "code": 0,
  "message": "预约已取消。",
  "data": {
    "id": 18,
    "user_id": 9,
    "service_id": 12,
    "service_name_snapshot": "肩背舒缓",
    "price_cent_snapshot": 8900,
    "booking_phone_snapshot_masked": "138****0000",
    "note": null,
    "start_at": "2030-01-01T14:00:00+08:00",
    "end_at": "2030-01-01T14:45:00+08:00",
    "occupied_until": "2030-01-01T15:00:00+08:00",
    "status": "cancelled",
    "request_id": "f420f858-41ec-43f2-8683-f27eaf4fab9c",
    "created_at": "2030-01-01T08:00:00+08:00",
    "cancellation_reason": "其他：当天无法到店",
    "check_in_code": null,
    "is_late_cancel": true,
    "triggered_booking_restriction": true,
    "previous_start_at": null,
    "no_show_marked_at": null
  }
}
```



| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`500011`](#err-500011) | 预约缺失或不属于本人。 |
| `409` | [`500012`](#err-500012) | 状态冲突，或已经取消后提交不同原因。 |
| `409` | [`500013`](#err-500013) | 预约已开始。 |
| `409` | [`500019`](#err-500019) | 尚未确认临期取消。 |
| `409` | [`500020`](#err-500020) | 尚未确认当前判定的限制天数。 |
| `422` | [`100001`](#err-100001) | 请求字段无效。填写非空补充说明时，取消原因须选「其他」。否则在 `data.errors` 返回字段码 [`100107`](#err-100107)，位置为 `body.cancellation_note`。 |


<a id="booking-reschedule-slots"></a>
### 查询改约时间

`GET /api/bookings/{booking_id}/time-slots`

微信顾客在预约详情打开改约选时卡时查询资格与首日时段，切换日期时查询新一天。沿用原服务和缓冲，排除本单占用。


| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `booking_id` | 正整数 | — | 是 | 属于当前微信顾客的预约。 |
| `date` | 日期 | — | 是 | Query 中的门店日期，例如 `2030-01-01`。 |

无请求体。

**成功响应（HTTP 200）**。使用[选时卡片](#booking-slots)的完整结构，时长来自原预约，暂停和已满分别标记。


| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`500011`](#err-500011) | 预约缺失或不属于本人。 |
| `409` | [`500012`](#err-500012) | 预约当前状态不可改约。 |
| `409` | [`500021`](#err-500021) | 原预约进入临期或到达开始。 |
| `409` | [`500022`](#err-500022) | 次数已用完或门店关闭改约。 |
| `422` | [`500006`](#err-500006) | 超出开放日期。 |


<a id="booking-reschedule"></a>
### 确认改约

`POST /api/bookings/{booking_id}/reschedule`

微信顾客提交新时间。锁内检查状态、旧约临期、规则、暂停与容量。成功后原子替换旧占用。已成功的同一改约编号与目标重试直接返回当前结果。


| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `booking_id` | 正整数 | — | 是 | 属于当前微信顾客的预约。 |
| `date` | 日期 | — | 是 | 目标门店日期，格式 `YYYY-MM-DD`。 |
| `start_time` | 时间字符串 | — | 是 | 选时结果中的开始时刻，例如 `14:00`，不填时区，秒为零。 |
| `request_id` | UUIDv4 | — | 是 | 改约独立编号，同次重试沿用。 |

**请求示例**

```json
{
  "date": "2030-01-01",
  "start_time": "14:00",
  "request_id": "773e6c12-5c4f-482e-a90f-ea3748e372e1"
}
```

**成功响应（HTTP 200）**。使用[本人预约详情](#booking-get)字段，小程序可直接更新当前详情。响应中的 `request_id` 仍是创建编号，`Cache-Control: no-store`。

```json
{
  "code": 0,
  "message": "预约时间已确认。",
  "data": {
    "id": 18,
    "user_id": 9,
    "service_id": 12,
    "service_name_snapshot": "肩背舒缓",
    "price_cent_snapshot": 8900,
    "booking_phone_snapshot_masked": "138****0000",
    "note": null,
    "start_at": "2030-01-01T14:00:00+08:00",
    "end_at": "2030-01-01T14:45:00+08:00",
    "occupied_until": "2030-01-01T15:00:00+08:00",
    "status": "confirmed",
    "request_id": "f420f858-41ec-43f2-8683-f27eaf4fab9c",
    "created_at": "2030-01-01T08:00:00+08:00",
    "cancellation_reason": null,
    "check_in_code": "002731",
    "is_late_cancel": null,
    "triggered_booking_restriction": false,
    "previous_start_at": "2030-01-01T13:00:00+08:00",
    "no_show_marked_at": null
  }
}
```



| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `409` | [`500001`](#err-500001) | 目标时段已满。 |
| `409` | [`500021`](#err-500021) | 旧预约已进入临期或已开始。 |
| `409` | [`500022`](#err-500022) | 已改一次或门店关闭改约。 |
| `409` | [`500025`](#err-500025) | 目标候选与暂停重叠。 |
| `409` | [`500030`](#err-500030) | 同一改约编号提交不同目标。 |


## 7.1 门店预约管理

管理员和运营可通过后台令牌或已授权的微信令牌访问。列表与顾客本人接口通过权限和响应字段隔离。

<a id="booking-admin-list"></a>
### 查询门店预约列表

`GET /api/admin/bookings`

供 PC 预约列表和小程序工作台使用。按关键词、预约编号、门店日期、预约状态、告知状态或待处理事项筛选后分页，开始时间相同时按预约 ID 排序。注销时超期未结的旧单只归入 `closed_unverified`，已注销顾客的待告知记录退出待办。

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `booking_id` | 整数 | — | 否 | 精确匹配预约编号，允许 `1–2147483647`。空字符串与 `null` 字面量均校验失败。 |
| `keyword` | 字符串 | `""` | 否 | 最长 50 字符，去首尾空格后为空则省略此条件。有值时字面包含匹配项目名称快照或顾客当前昵称。`%`、`_` 按普通字符匹配。 |
| `date` | 日期字符串 | — | 否 | `YYYY-MM-DD`，按预约开始时间所在的门店日期筛选。 |
| `status` | 枚举 | — | 否 | `confirmed` 已确认，`in_service` 服务中，`completed` 已完成，`cancelled` 已取消，`no_show` 已爽约，`closed_unverified` 已关闭、结果未核实。 |
| `customer_notification_status` | 枚举 | — | 否 | `pending` 待告知，`notified` 已通知。传入时筛选门店取消记录。 |
| `pending_action` | 枚举 | — | 否 | `all` 全部待处理，`service_outcome` 待结单（已到服务结束时刻，仍为已预约或服务中），`customer_notification` 待告知（门店已取消，尚未通知）。省略不限，空字符串和 `null` 字面量均校验失败。 |
| `offset` | 整数 | `0` | 否 | 跳过的条数，允许 `0–1000000`。 |
| `limit` | 整数 | `20` | 否 | 每页条数，允许 `1–200`。 |

省略筛选项表示不限。项目名或昵称任一匹配即符合关键词条件，关键词与其它筛选取交集。顾客注销后的历史预约仍可按项目名称搜索。无匹配时返回空列表和总数 `0`。无请求体。

```http
GET /api/admin/bookings?pending_action=customer_notification&offset=0&limit=20
Authorization: Bearer <运营令牌>
```

按关键词查已完成的预约时，可以同时传状态。示例中「肩颈」使用 URL 编码。

```http
GET /api/admin/bookings?keyword=%E8%82%A9%E9%A2%88&status=completed&offset=0&limit=10
Authorization: Bearer <运营令牌>
```

按编号跨日期查单时，可以省略日期。

```http
GET /api/admin/bookings?booking_id=1042&offset=0&limit=10
Authorization: Bearer <运营令牌>
```

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "total": 1,
    "offset": 0,
    "limit": 20,
    "items": [
      {
        "id": 18,
        "service_name_snapshot": "肩背舒缓",
        "start_at": "2030-01-01T15:15:00+08:00",
        "end_at": "2030-01-01T16:00:00+08:00",
        "status": "cancelled",
        "customer_notification_status": "pending"
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` / `message` | 整数 / 字符串 | 成功码与提示。 |
| `data.items` | 数组 | 本页记录，含预约 ID、名称快照、带门店时区偏移的起止时间及状态。 |
| `data.items[].customer_notification_status` | 枚举或 `null` | `pending`、`notified`，门店尚未取消时为 `null`。 |
| `data.total` / `offset` / `limit` | 整数 | 同筛选条件总数、偏移及每页条数。 |

常见失败为 `401`、`403` 或参数校验 `422`，见[通用失败](#通用拒绝鉴权与系统故障)。

<a id="booking-admin-get"></a>
### 查看门店预约详情

`GET /api/admin/bookings/{booking_id}`

PC 预约列表由此打开只读详情，小程序详情或取消弹窗按需从这里取得预约时保存的完整联系电话，列表继续只展示必要信息。路径参数如下，无请求体。

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `booking_id` | 正整数 | — | 是 | 预约 ID。 |

```http
GET /api/admin/bookings/18
Authorization: Bearer <运营令牌>
```

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "id": 18,
    "user_id": 9,
    "service_name_snapshot": "肩背舒缓",
    "start_at": "2030-01-01T15:15:00+08:00",
    "end_at": "2030-01-01T16:00:00+08:00",
    "status": "cancelled",
    "customer_notification_status": "pending",
    "service_id": 12,
    "price_cent_snapshot": 8900,
    "booking_phone_snapshot": "13800000000",
    "note": null,
    "cancellation_reason": "门店临时无法安排接待。",
    "completion_note": null,
    "is_late_cancel": null,
    "triggered_booking_restriction": false,
    "status_history": [
      {"event_type":"submitted","occurred_at":"2030-01-01T10:00:00+08:00","actor_user_id":null,"previous_start_at":null,"new_start_at":null,"corrected_status":null,"correction_reason":null},
      {"event_type":"store_cancelled","occurred_at":"2030-01-01T11:00:00+08:00","actor_user_id":1,"previous_start_at":null,"new_start_at":null,"corrected_status":null,"correction_reason":null}
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` / `message` | 整数 / 字符串 | 成功码与提示。 |
| `data` | 对象 | 包含[列表项字段](#booking-admin-list)。 |
| `data.service_id` / `price_cent_snapshot` | 整数 | 项目 ID 与价格快照，金额单位为分。 |
| `data.booking_phone_snapshot` | 字符串或 `null` | 预约联系电话快照，只有管理详情返回完整号码。 |
| `data.note` / `cancellation_reason` | 字符串或 `null` | 到店备注和门店取消原因。 |
| `data.completion_note` | 字符串或 `null` | 漏签到完成时的内部补记说明；其他情况为 `null`。 |
| `data.user_id` | 整数或 `null` | 顾客账号，用于受权限保护的限制查询。顾客已注销时为空。 |
| `data.is_late_cancel` / `triggered_booking_restriction` | 布尔值或 `null` / 布尔值 | 顾客取消是否临期，以及这笔是否曾触发过限制。 |
| `data.status_history` | 对象数组 | 历史含提交、门店取消、告知、签到、完成、顾客取消、改约、爽约和更正。 |
| `data.status_history[].event_type` / `occurred_at` / `actor_user_id` | 字符串 / 日期时间 / 整数或 `null` | 动作、当地时刻和操作者，提交历史占位的操作者为 `null`。 |
| `data.status_history[].previous_start_at` / `new_start_at` | 日期时间或 `null` | 改约的旧开始和新开始时刻。 |
| `data.status_history[].corrected_status` / `correction_reason` | 字符串或 `null` | 误标更正的结果和内部原因，仅后台详情可见。 |

预约缺失返回 `404` / [`500011`](#err-500011)，其他见[通用失败](#通用拒绝鉴权与系统故障)。

<a id="booking-admin-cancel"></a>
### 门店取消预约或补记已通知

`POST /api/admin/bookings/{booking_id}/cancel`

PC 与小程序预约详情共用本接口。取消弹框使用本单预约电话，PC 提供复制号码，小程序提供拨打。运营先尝试联系顾客，再选择已通知或待告知并提交。开始前取消释放该单原容量。联系上待告知的顾客后，在详情点击「标记已通知」并确认。PC 从预约列表以 `pending_action=customer_notification` 筛选待告知，返回列表时同步重新查询预约及工作台待处理总数。

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `booking_id` | 正整数 | — | 是 | 路径中的预约 ID。 |
| `cancellation_reason` | 字符串 | — | 首次取消必填 | 去首尾空白后 1–500 字符，顾客可见。补记时省略，显式 `null` 无效。 |
| `customer_notification_status` | 枚举 | — | 是 | 首次可填 `pending` 或 `notified`。补记只填 `notified`。 |

```http
POST /api/admin/bookings/18/cancel
Authorization: Bearer <运营令牌>
Content-Type: application/json
```

```jsonc
{
  "cancellation_reason": "门店临时无法安排接待。",
  // 尝试联系后顾客尚未知悉，填 pending。顾客已知悉时填 notified。
  "customer_notification_status": "pending"
}
```

后续联系上顾客时，仍用同一路径：

```json
{
  "customer_notification_status": "notified"
}
```

**成功响应（HTTP 200）**沿用完整[门店预约详情](#booking-admin-get)结构。首次取消返回 `status: "cancelled"`，提示「预约已取消。」。补记提示「告知结果已记录。」，详情中的告知状态更新为 `notified`，历史增加告知事件。重复提交相同取消原因或重复补记返回最新详情，保留首次事件时间。

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`500011`](#err-500011) | 预约不存在。 |
| `409` | [`500012`](#err-500012) | 当前状态无法取消、未取消先补记或已取消后提交不同原因。 |
| `409` | [`500013`](#err-500013) | 第一次门店取消时已到预约开始时间。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，按字段或请求体位置读取 `data.errors`。 |


<a id="booking-admin-check-in-lookup"></a>
### 查找可签到的预约

`POST /api/admin/bookings/check-in-candidates`

管理员、运营从「我的」或工作台打开快捷签到，按六位码查找仍是已预约且未到服务结束时间的记录。允许匹配未来日期，提交签到时才校验是否为门店当地预约当天。同一个账号从窗口首次有效请求起 60 秒内最多查 20 次，匹配结果为空、多笔或单笔都计一次。

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `check_in_code` | 字符串 | — | 是 | JSON 请求体中的六位 ASCII 数字。数字类型、空值和格式不符均不计额度。 |

```http
POST /api/admin/bookings/check-in-candidates
Authorization: Bearer <运营令牌>
Content-Type: application/json
```

```json
{"check_in_code": "002731"}
```

**成功响应（HTTP 200）** 的 `data` 是候选数组，未命中返回 `[]`。已签到的预约不再出现在候选里。查询结果禁止缓存。

```json
{
  "code": 0,
  "message": "查询成功。",
  "data": [
    {
      "id": 18,
      "service_name_snapshot": "肩背舒缓",
      "start_at": "2026-12-01T10:30:00+08:00",
      "end_at": "2026-12-01T11:15:00+08:00",
      "booking_phone_snapshot_last_four": "0024"
    }
  ]
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `id` | 正整数 | 预约编号，供核对及确认签到。 |
| `service_name_snapshot` | 字符串 | 下单时的项目名称。 |
| `start_at` / `end_at` | 带时区时间字符串 | 门店时区的服务起止。快捷确认需带回 `start_at`。 |
| `booking_phone_snapshot_last_four` | 字符串或 null | 预约电话快照的四位尾号，缺失返回 null。 |

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `403` | [`200006`](#err-200006) | 账号没有运营权限。 |
| `422` | [`100001`](#err-100001) | 签到码缺失、类型或格式无效。 |
| `429` | [`500018`](#err-500018) | 同一账号的查码窗口已满，`Retry-After` 提供剩余秒数。 |

<a id="booking-admin-check-in"></a>
### 到店签到

`POST /api/admin/bookings/{booking_id}/check-in`

管理员、运营在 PC 或小程序的预约详情页输入顾客出示的签到码。小程序运营还可在快捷查码弹层选中候选后签到。首次签到限门店当地预约当天，且须早于当前预约保存的服务结束时间。当天可以提前到店签到。

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `booking_id` | 正整数 | — | 是 | 路径中的预约 ID。 |
| `check_in_code` | 字符串 | — | 是 | 恰好六位 ASCII 数字。用字符串传输以保留开头的 0。 |
| `expected_start_at` | 带时区时间字符串或 null | null | 否 | 快捷确认传查码返回的 `start_at`。详情直接签到可省略或传 null。 |

```http
POST /api/admin/bookings/18/check-in
Authorization: Bearer <运营令牌>
Content-Type: application/json
```

```jsonc
{
  "check_in_code": "002731",
  // 详情页直接签到时可以删掉这一行。
  "expected_start_at": "2026-12-01T10:30:00+08:00"
}
```

**成功响应（HTTP 200）**使用[门店预约详情](#booking-admin-get)结构，`status` 为 `in_service`，历史新增一次 `checked_in`。相同正确码在服务中重试返回原结果。

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`500011`](#err-500011) | 预约不存在。 |
| `409` | [`500012`](#err-500012) | 预约状态不允许签到，或查码核对后预约时间已变更。 |
| `409` | [`500015`](#err-500015) | 首次签到已到原服务结束时刻。 |
| `409` | [`500031`](#err-500031) | 服务尚未结束，提交首次签到的日期不是门店当地预约当天。 |
| `422` | [`100001`](#err-100001) | 签到码缺失、类型或格式无效，或预约开始时间未带时区。 |
| `422` | [`500017`](#err-500017) | 当前预约签到码输错，还没达到冷却阈值。 |
| `429` | [`500018`](#err-500018) | 同一预约第 5 次输错或仍处于 1 分钟冷却，`Retry-After` 为剩余秒数。 |

<a id="booking-admin-complete"></a>
### 完成服务

`POST /api/admin/bookings/{booking_id}/complete`

管理员、运营在 PC 或小程序的预约详情页自原预约开始时刻起按实际完成情况操作。签到不是完成的必经步骤。已签到的预约直接完成，未签到时填写私有完成备注，用同一接口补记完成。

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `booking_id` | 正整数 | — | 是 | 路径中的预约 ID。 |
| `completion_note` | 字符串或 `null` | `null` | 未签到时必填 | 去首尾空白后至多 500 字符。空白或 `null` 视为未填写。 |

已签到时可省略请求体：

```http
POST /api/admin/bookings/18/complete
Authorization: Bearer <运营令牌>
```

未签到时在同一请求地址提交 JSON：

```json
{"completion_note": "顾客已完成服务，接待时忘记签到"}
```

省略整个请求体、JSON `null` 或 `{}` 均表示没有备注。已签到时允许携带合法备注，正常完成事件以 `null` 保存补记说明。

**成功响应（HTTP 200）**沿用[门店预约详情](#booking-admin-get)。`status` 为 `completed`，历史只增加一条 `completed`。完成后释放本单余下的有效占用。重复完成返回现有详情，保留首次时间和补记说明。

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`500011`](#err-500011) | 预约不存在。 |
| `409` | [`500012`](#err-500012) | 当前状态不允许完成。 |
| `409` | [`500014`](#err-500014) | 尚未到预约开始时间。 |
| `422` | [`500016`](#err-500016) | 当前仍未签到且没有备注。 |
| `422` | [`100001`](#err-100001) | 请求体或字段不符合格式。 |

<a id="booking-admin-no-show"></a>
### 标记爽约

`POST /api/admin/bookings/{booking_id}/no-show`

管理员、运营在 PC 或小程序预约详情确认顾客未到店后提交。已确认且达到保存的原服务结束时刻才允许；确认后记一次违规，按合并规则判断限制。

路径 `booking_id` 为必填正整数，目标预约编号。

无请求体。

**成功响应（HTTP 200）**沿用[后台预约详情](#booking-admin-get)，`status` 为 `no_show`，历史只有一条 `no_show_marked`。重复提交同一笔未更正的爽约返回当前结果。

不存在返回 `404 / 500011`。状态冲突返回 `409 / 500012`。尚未到结束时间返回 `409 / 500023`。

<a id="booking-no-show-correction"></a>
### 更正误标爽约

`POST /api/admin/bookings/{booking_id}/no-show-correction`

管理员、运营在 PC 或小程序预约详情核实后可更正为已完成或已取消。原爽约退出计次，按受影响限制的原窗口和门槛重算。更正为取消不补算临期，顾客只看到统一核实提示。

路径 `booking_id` 为必填正整数，目标预约编号。

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `reason` | 字符串 | — | 是 | 去首尾空白后 1–500 字，记录门店核实依据。 |
| `corrected_status` | 枚举 | — | 是 | `completed` 已完成，`cancelled` 已取消。 |

请求示例
```json
{
  "corrected_status": "cancelled",
  "reason": "已核实顾客电话取消，门店漏录"
}
```


**成功响应（HTTP 200）**沿用[后台预约详情](#booking-admin-get)，状态为实际结果。新增 `no_show_corrected` 事件，含 `corrected_status` 及内部 `correction_reason`。

非运营身份返回 `403 / 200006`。预约不存在返回 `404 / 500011`。状态冲突或更换已保存的更正内容返回 `409 / 500012`。原因缺失、为空或超长返回 `422 / 100001`。

## 7.2 工作台、暂停和预约限制

<a id="booking-workbench"></a>
### 今日预约工作台

`GET /api/admin/workbench`

管理员、运营进入或刷新 PC 或小程序工作台，并在设置或撤销暂停后重读接单状态。PC 预约列表也用此接口读取门店当天日期和跨日待处理总数。今日各状态数量按门店当地当天汇总。待告知和待处理总数覆盖所有日期，与[门店预约列表](#booking-admin-list)使用同一待处理口径。

无路径参数。

无请求体。

**成功响应（HTTP 200）**。

```json
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "date": "2030-01-01",
    "online_booking_state": "paused",
    "confirmed_count": 3,
    "in_service_count": 1,
    "completed_count": 2,
    "cancelled_count": 1,
    "no_show_count": 0,
    "pending_notification_count": 1,
    "pending_action_count": 3,
    "booking_closures": [
      {
        "id": 6,
        "closure_mode": "duration",
        "start_at": "2030-01-01T12:00:00+08:00",
        "end_at": "2030-01-01T12:30:00+08:00",
        "revoked_at": null
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `date` | 日期字符串 | 门店当地日期。 |
| `online_booking_state` | 枚举 | 当前时刻处于营业时段 `open`、营业中暂停 `paused` 或非营业时段 `outside_business_hours`。 |
| `confirmed_count`、`in_service_count`、`completed_count`、`cancelled_count`、`no_show_count` | 整数 | 当天各状态数量。 |
| `pending_notification_count` | 整数 | 各日期仍待告知的门店取消数量。 |
| `pending_action_count` | 非负整数 | 各日期待结单和待告知的预约笔数，每笔只计一次。没有待处理时返回 `0`。 |
| `booking_closures` | 数组 | 当前及未来仍有效的暂停，字段同[暂停响应](#booking-closure-create)。 |

门店未配置返回 `404 / 300001`。

<a id="booking-closure-create"></a>
### 暂停线上接单

`POST /api/admin/closures`

管理员、运营在 PC 或小程序工作台确认影响时段后提交。暂停只影响与其重叠的新建或改约占用，已有预约照常保留。

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `closure_mode` | 枚举 | — | 是 | `duration` 固定时长、`today` 到门店当地次日零点、`custom` 自定义。 |
| `duration_minutes` | 整数，分钟 | — | duration 必填 | 只允许 15、30、60；其他模式省略。 |
| `start_at` / `end_at` | 带时区日期时间 | — | custom 必填 | 如 `2030-01-01T12:00:00+08:00`。其他模式省略。 |
| `request_id` | UUIDv4 | — | 是 | 暂停请求编号。网络重试复用，结果沿用原区间。 |

请求示例
```json
{
  "closure_mode": "duration",
  "duration_minutes": 30,
  "request_id": "773e6c12-5c4f-482e-a90f-ea3748e372e1"
}
```


**成功响应（HTTP 201）**。

```json
{
  "code": 0,
  "message": "暂停已设置。",
  "data": {
    "id": 6,
    "closure_mode": "duration",
    "start_at": "2030-01-01T12:00:00+08:00",
    "end_at": "2030-01-01T12:30:00+08:00",
    "revoked_at": null
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `id` | 整数 | 暂停记录编号，供工作台撤销。 |
| `closure_mode` | 枚举 | 实际选择的暂停方式。 |
| `start_at` / `end_at` | 带时区日期时间 | 实际暂停区间，开始包含、结束不包含。 |
| `revoked_at` | 带时区日期时间或 `null` | 运营撤销的时刻，未撤销为 `null`。 |

模式内缺少时长或起止字段时，`422 / 100001` 的字段明细为 [`100101`](#err-100101)，消息列出缺少项。时长不在三档内为 [`100107`](#err-100107)，多填当前模式不接收的字段为 [`100117`](#err-100117)，并定位到该字段。自定义起止顺序非法或开始已过返回 `422 / 500028`。重复请求号更换内容返回 `409 / 500029`。

<a id="booking-closure-revoke"></a>
### 撤销接单暂停

`POST /api/admin/closures/{closure_id}/revoke`

管理员、运营在 PC 或小程序工作台撤销选中的暂停。其他暂停各自生效；根据工作台查询结果更新接单状态。

路径 `closure_id` 为必填正整数，工作台返回的暂停记录编号。

无请求体。

**成功响应（HTTP 200）**。使用[暂停响应](#booking-closure-create)字段。仍有效的暂停填入撤销时刻，重复撤销或已自然结束则返回原记录。

暂停不存在返回 `404 / 500027`。

<a id="booking-restriction-active"></a>
### 查询当前有效的预约限制

`GET /api/admin/restrictions`

管理员、运营从小程序工作台进入「提前解除限制」，或从 PC「预约管理 → 预约限制」进入列表时调用。只返回已开始、未到期且未解除的限制。先按关键词筛选，再按到期时间和编号升序分页。跳过注销后保留的限制摘要。响应禁止缓存。

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `offset` | 整数 | 0 | 否 | 跳过条数，0–1000000。 |
| `limit` | 整数 | 20 | 否 | 本次最多返回的条数，1–100。 |
| `keyword` | 字符串 | `""` | 否 | 最长 50 字符。去掉首尾空白后为空则查询全部有效限制。有值时按昵称字面包含匹配，纯数字同时精确匹配顾客账号编号。 |

无请求体。查询示例为 `GET /api/admin/restrictions?offset=0&limit=20&keyword=9`。

**成功响应（HTTP 200）**。

```json
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "total": 1,
    "offset": 0,
    "limit": 20,
    "items": [
      {
        "id": 4,
        "user_id": 9,
        "display_name": "顾客小林",
        "booking_phone_masked": "138****0000",
        "source_type": "late_cancel",
        "expires_at": "2030-01-08T13:00:00+08:00"
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `total` / `offset` / `limit` | 整数 | 有效总数、本次跳过条数和本页限制。 |
| `items` | 数组 | 当前页。无记录或超过末页为 `[]`。 |
| `items[].id` / `user_id` | 整数 | 限制编号、顾客账号编号。解除接口使用限制编号。 |
| `items[].display_name` | 字符串或 `null` | 顾客昵称，未设置时用账号编号核对。 |
| `items[].booking_phone_masked` | 字符串或 `null` | 脱敏的当前预约联系电话，未设置时为 `null`。 |
| `items[].source_type` | 枚举 | `late_cancel` 临期取消，`no_show` 爽约。 |
| `items[].expires_at` | 带时区日期时间 | 到达该时刻后自然失效。 |

非运营身份返回 `403 / 200006`。查询参数无效返回 `422 / 100001`。

<a id="booking-restriction-list"></a>
### 查询顾客预约限制

`GET /api/admin/users/{user_id}/restrictions`

仅管理员。PC「账号管理 → 预约违规」打开弹框时读取计次和当前有效限制，重置成功后再次读取。列表最多一条。

路径 `user_id` 为必填正整数，目标顾客的内部账号编号。

无请求体。

**成功响应（HTTP 200）**。

```json
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "booking_violation_count_in_window": 2,
    "items": [
      {
        "id": 4,
        "user_id": 9,
        "booking_id": 18,
        "source_type": "late_cancel",
        "starts_at": "2030-01-01T13:00:00+08:00",
        "expires_at": "2030-01-08T13:00:00+08:00",
        "released_at": null,
        "released_by_user_id": null,
        "release_reason": null
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `booking_violation_count_in_window` | 整数 | 最近统计窗口内有效违规次数。 |
| `items` | 数组 | 当前有效的限制，空数组表示没有有效限制。 |
| `items[].id` / `user_id` / `booking_id` | 整数 | 限制、顾客、触发预约编号。 |
| `items[].source_type` | 枚举 | `late_cancel` 临期取消，`no_show` 人工爽约。 |
| `items[].starts_at` / `expires_at` | 日期时间 | 起效和自然结束，带门店时区。 |
| `items[].released_at` / `released_by_user_id` / `release_reason` | 日期时间／整数／字符串或 `null` | 提前解除时刻、操作者和内部原因。 |

账号不存在返回 `404 / 200013`。

<a id="booking-restriction-release"></a>
### 提前解除预约限制

`POST /api/admin/restrictions/{restriction_id}/release`

管理员、运营在 PC 或小程序的预约限制列表中提前解除选中的有效限制。既有违规次数保留，后续新违规仍可能触发。重复处理或限制已自然到期时返回已存结果。

路径 `restriction_id` 为必填正整数，目标限制编号。

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `reason` | 字符串 | — | 是 | 去首尾空白后 1–500 字，记录门店核实依据。 |

请求示例
```json
{
  "reason": "已核实并同意提前解除"
}
```


**成功响应（HTTP 200）**。使用[限制列表](#booking-restriction-list)的单项结构，成功解除时包含解除时间、操作者编号和原因。自然到期且未解除时 `released_at` 仍为 `null`。

非运营身份返回 `403 / 200006`。记录不存在返回 `404 / 500026`。原因缺失、为空或超长返回 `422 / 100001`。

<a id="booking-violations-reset"></a>
### 重置顾客违规计次

`POST /api/admin/users/{user_id}/booking-violations/reset`

仅管理员。PC「账号管理 → 预约违规」填写内部原因并确认后调用。只计本次重置时间之后的新违规，并解除由统一计次产生的当前有效限制。保留原预约历史。

路径 `user_id` 为必填正整数，目标顾客的内部账号编号。

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `reason` | 字符串 | — | 是 | 去首尾空白后 1–500 字，供管理员核实处理。 |

请求示例
```json
{
  "reason": "已核实特殊情况，同意重新计次"
}
```


**成功响应（HTTP 200）**。

```json
{
  "code": 0,
  "message": "预约违规计次已重置。",
  "data": {
    "booking_violation_reset_at": "2030-01-01T14:00:00+08:00",
    "released_restriction_id": 4
  }
}
```

`booking_violation_reset_at` 是新的统计起点。`released_restriction_id` 为同时解除的记录编号，无当前限制时为 `null`。

账号不存在返回 `404 / 200013`。

## 8. 首发图片与显示名称协议

### 8.1 图片在资料表单中的使用

[头像上传](#wechat-avatar)后立即关联。[门店保存](#store-save)和[项目保存](#service-update)在表单提交时建立关联。文件上传登记使用 `upload_purpose`，实际关联使用 `usage_location`。门店宣传图以 `store_gallery` 上传，再关联到 `poster`。项目海报以 `service_detail` 上传，再用 `poster_media_id` 关联到 `service_poster`。未关联文件的清理等待时间和访问签名有效期是两项不同设置，见[图片详细设计](system-architecture-design.md#图片上传与事务详细设计)。

<a id="media-list"></a>
### 查询图片及关联

`GET /api/admin/media`

查询当前库中登记的图片以及实际业务关联。 **仅已改密的管理员**。使用后台 Bearer Token。

**请求**

Query 参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `media_id` | 正整数 | — | 否 | 精确匹配图片 ID。省略不限。 |
| `upload_purpose` | 枚举 | — | 否 | `avatar`、`store_logo`、`store_gallery`、`service_cover`、`service_detail`。省略不限。 |
| `file_status` | 枚举 | — | 否 | `uploading`、`ready`、`deleting`、`deleted`。省略查全部状态。 |
| `is_referenced` | 布尔值 | — | 否 | `true` 已关联，`false` 未关联。省略查两类。 |
| `offset` | 整数 | `0` | 否 | 跳过多少条。 最小为 `0`。 |
| `limit` | 整数 | `20` | 否 | 最多返回多少条，允许 `1–100`。 |

无请求体。

请求示例

```http
GET /api/admin/media?media_id=31&upload_purpose=service_cover&file_status=ready&is_referenced=true&offset=0&limit=20
Authorization: Bearer <后台令牌>
```

省略四个筛选条件时查全库登记记录，含已删记录，仍分页。组合筛选取交集，按 ID 倒序。本接口返回安全的登记信息和关联摘要。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "查询成功。",
  "data": {
    "total": 1,
    "offset": 0,
    "limit": 20,
    "items": [
      {
        "media_id": 31,
        "upload_purpose": "service_cover",
        "file_status": "ready",
        "uploaded_by_user_id": 6,
        "created_at": "2030-01-01T02:00:00+00:00",
        "unreferenced_since": null,
        "usage_count": 1,
        // 已被项目引用，当前不可删除。
        "can_delete": false,
        "cleanup_reason": null,
        "usages": [
          {
            "resource_type": "service",
            "resource_id": 12,
            "usage_location": "cover"
          }
        ]
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `data.total` | 整数 | 筛选后、分页前的匹配总数。 |
| `data.offset` | 整数 | 当前查询跳过的记录数。 |
| `data.limit` | 整数 | 每页最多返回的记录数。 |
| `data.items` | 图片管理记录数组 | 无匹配记录为 `[]`。元素见[图片管理记录字段](#type-mediaAdmin)。 |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 分页数据。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `422` | [`100001`](#err-100001) | 筛选或分页参数不合法。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="media-upload"></a>
### 上传门店或项目图片

`POST /api/admin/media`

PC 门店资料编辑时，先在当前分组上传并取得 `media_id`，再由「保存资料」关联。放弃的上传沿用未关联图片清理任务；移除已绑定图片时，先随门店资料保存解除关联，再由后端按引用决定是否清理。项目表单沿用先上传再关联的流程，封面用途用 `service_cover`，详情图和海报用 `service_detail`。使用后台 Bearer Token，具体权限按上传用途区分。

**请求**

表单字段

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `image` | 文件 | — | 是 | 真实内容为 JPEG、PNG 或 WebP。默认上限 5 MiB、2000 万像素，取当前后端配置。 |
| `upload_purpose` | 枚举 | — | 是 | `store_logo` 门店标志、`store_gallery` 门店其他图、`service_cover` 项目封面、`service_detail` 项目详情图或海报。头像由本人头像接口处理。 |

请求示例，替换令牌和本地文件名。`curl.exe -F` 会自动生成文件表单和边界。

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/admin/media" -H "Authorization: Bearer <后台令牌>" -F "image=@service-detail.jpg" -F "upload_purpose=service_detail"
```

**门店用途仅管理员**。项目用途管理员和运营可用。成功只表示文件已登记并上传，可用 `media_id` 关联。上传阶段 `usage_location` 为 `null`。

**成功响应（HTTP 201）**

```jsonc
{
  "code": 0,
  "message": "图片已上传，请保存表单。",
  "data": {
    "media_id": 35,
    "url": "https://media.example.com/demo/35.jpg?signature=example",
    "expires_at": "2030-01-01T02:10:00Z",
    "mime_type": "image/jpeg",
    "byte_size": 184320,
    "width_px": 960,
    "height_px": 640,
    // 通用上传此时尚未关联业务位置。
    "usage_location": null,
    "group_sort_order": 0,
    "caption": "",
    "is_visible": true,
    "display_image": null
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | 对象 | 图片对象。 |
| `data.media_id` | 整数 | 文件 ID，保存关联时引用。 |
| `data.url` | 字符串 | 临时签名文件地址，过期后重新查询对应资料。 |
| `data.expires_at` | 日期时间字符串 | 地址的 UTC 到期时间。默认有效期 600 秒，可配置。 |
| `data.mime_type` | 枚举 | 实际内容类型，`image/jpeg`、`image/png` 或 `image/webp`。 |
| `data.byte_size` | 整数，字节 | 规范化后存储的文件大小。 |
| `data.width_px` | 整数，像素 | 规范化后图片宽度。 |
| `data.height_px` | 整数，像素 | 规范化后图片高度。 |
| `data.usage_location` | 枚举或 `null` | 使用位置，`avatar`、`logo`、`exterior`、`environment`、`certificate`、`poster`、`cover`、`detail` 或 `service_poster`。刚上传未关联时为 `null`。 |
| `data.group_sort_order` | 整数 | 同一使用位置内从 `0` 开始排序。头像、Logo、封面固定为 `0`。 |
| `data.caption` | 字符串 | 图片说明，为空时 `""`。 |
| `data.is_visible` | 布尔值 | 用于公开门店与项目读取时的图片显隐。本人头像仍由本人接口鉴权。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `403` | [`200007`](#err-200007) | 管理员专属接口收到运营请求，例如保存门店、删除分类或维护账号。 |
| `404` | [`600005`](#err-600005) | 绑定的文件不存在、不处于可引用状态、路径不受管或当前操作者无权建立该新关联。<br>删除时记录不存在、仍在上传或不属于受管文件。<br>上传中遭遇并发清理而不能确认文件可用。 |
| `413` | [`600001`](#err-600001) | 上传时文件原始字节数超限。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `422` | [`600002`](#err-600002) | 图片实际内容不在支持的 JPEG、PNG、WebP 格式中，例如可识别的 GIF 或 SVG。 |
| `422` | [`600003`](#err-600003) | 上传文件为空、损坏或图片无法完整解码。 |
| `422` | [`600004`](#err-600004) | 图片解码后的像素数超过限制，或解码器触发超大图保护。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

<a id="media-delete"></a>
### 删除未使用图片

`DELETE /api/admin/media/{media_id}`

安全删除仍在登记表中且可删除的未引用图片。 **仅已改密的管理员**。使用后台 Bearer Token。

**请求**

路径参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `media_id` | 正整数 | — | 是 | 图片 ID，必须填在路径中。 |

无请求体。

请求示例

```http
DELETE /api/admin/media/35
Authorization: Bearer <后台令牌>
```

仍有任何引用时拒绝，隐藏图也算引用。已删除记录重复调用仍成功。删除成功后登记记录保留。

**成功响应（HTTP 200）**

```jsonc
{
  "code": 0,
  "message": "图片已删除。",
  // 动作成功，无额外数据。
  "data": null
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 成功固定为 `0`。 |
| `message` | 字符串 | 接口返回的操作提示。 |
| `data` | `null` | 此操作成功后无业务数据。 |

常见失败

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `404` | [`600005`](#err-600005) | 文件登记不存在、正在上传或路径不受管。 |
| `409` | [`600007`](#err-600007) | 管理员删除图片时仍有任何实际引用，包括不公开展示的关联。 |
| `422` | [`100001`](#err-100001) | 参数校验失败，查看 `data.errors`。 |
| `503` | [`900009`](#err-900009) | 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>OSS 返回鉴权或配置类错误。 |
| `503` | [`900010`](#err-900010) | OSS 调用超时、连接异常或服务失败。<br>生成临时签名或删除图片时发生存储故障。 |

其他失败见[通用拒绝、鉴权与系统故障](#通用拒绝鉴权与系统故障)。

## PC 顾客档案和操作日志

这三个 PC 读取接口均要求已改密的后台管理员 Bearer 凭证，响应均带 `Cache-Control: no-store`。无请求体。按各接口的筛选规则统计总数和当页，空页的 `items` 为 `[]`。

<a id="customer-booking-history"></a>

### 查询顾客预约历史

`GET /api/admin/users/{user_id}/booking-history`

查询指定微信顾客的预约结果。门店取消在「全部」中展示，参数 `result` 可筛顾客正常取消、临期取消、已完成和爽约。

```http
GET /api/admin/users/208/booking-history?result=late_cancel&offset=0&limit=20
Authorization: Bearer <后台管理员令牌>
```

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| 路径 `user_id` | 整数，1～2147483647 | — | 是 | 有微信身份的顾客账号编号。 |
| 查询 `result` | 枚举字符串 | 全部 | 否 | `completed`（已完成）、`normal_cancel`（顾客正常取消）、`late_cancel`（顾客临期取消）或 `no_show`（爽约）。 |
| 查询 `offset` | 整数，0～1000000 | `0` | 否 | 跳过的记录数。 |
| 查询 `limit` | 整数，1～100 | `20` | 否 | 每页最多返回的条数。 |

```json
{
  "code": 0, "message": "查询成功。",
  "data": {
    "total": 1, "offset": 0, "limit": 20,
    "items": [{
      "id": 1042, "service_name_snapshot": "肩颈舒缓",
      "start_at": "2026-12-07T13:30:00+08:00", "end_at": "2026-12-07T14:00:00+08:00",
      "status": "cancelled", "customer_notification_status": null, "cancellation_kind": "late"
    }]
  }
}
```

条目沿用后台预约列表字段，按预约开始时间、预约编号倒序。每条必返 `cancellation_kind`，由取消事件计算，`normal` 是顾客正常取消，`late` 是顾客临期取消，`store` 是门店取消，无对应取消事件为 `null`。点「查看预约」把 `id` 传给已有后台预约详情。

<a id="customer-restriction-history"></a>

### 查询顾客限制历史

`GET /api/admin/users/{user_id}/restriction-history`

```http
GET /api/admin/users/208/restriction-history?offset=0&limit=20
Authorization: Bearer <后台管理员令牌>
```

路径 `user_id` 和查询 `offset`、`limit` 与[顾客预约历史](#customer-booking-history)一致。该接口不接收结果筛选。响应按生效时间和限制编号倒序，条目沿用[预约限制记录字段](#booking-restriction-list)。

```json
{
  "code": 0, "message": "查询成功。",
  "data": {
    "total": 1, "offset": 0, "limit": 20,
    "items": [{
      "id": 32, "user_id": 208, "booking_id": 1042, "source_type": "no_show",
      "starts_at": "2026-12-07T14:00:00+08:00", "expires_at": "2026-12-14T14:00:00+08:00",
      "released_at": null, "released_by_user_id": null, "release_reason": null
    }]
  }
}
```

<a id="admin-audit-logs"></a>

### 查询操作日志

`GET /api/admin/audit-logs`

```http
GET /api/admin/audit-logs?date=2026-12-07&category=login&result=denied&include_session_successes=false&offset=0&limit=20
Authorization: Bearer <后台管理员令牌>
```

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `date` | `YYYY-MM-DD` 字符串 | 近 7 个自然日 | 否 | 传入时按指定的北京时间自然日查询。 |
| `category` | 枚举字符串 | 全部 | 否 | `login`（登录）、`account`（账号与权限）或 `booking`（预约与接单）。 |
| `result` | 枚举字符串 | 全部 | 否 | `success`、`denied`（含密码错误和凭证未通过）或 `throttled`。 |
| `include_session_successes` | 布尔值 | `true` | 否 | `false` 时排除后台及微信的登录、退出成功事件，保留其他符合筛选的记录。 |
| `offset` | 整数，0～1000000 | `0` | 否 | 跳过的记录数。 |
| `limit` | 整数，1～100 | `20` | 否 | 每页最多返回的条数。 |

```json
{
  "code": 0, "message": "查询成功。",
  "data": {
    "total": 1, "offset": 0, "limit": 20,
    "items": [{
      "occurred_at": "2026-12-07T15:59:19+08:00", "category": "login", "action": "login",
      "actor_user_id": null, "target_id": null, "result": "denied"
    }]
  }
}
```

PC 页面进入或重置时传当天日期和 `include_session_successes=false`。清空日期并查询可查看近 7 个自然日，开启「显示登录和退出成功记录」后传 `true`。总数与分页按相同条件计算。

条目六个字段均必返。 `occurred_at` 为带北京时间偏移的时间字符串，按它倒序。 `action` 是服务端安全日志的操作代码，`category` 和 `result` 是上述枚举。 `actor_user_id` 和 `target_id` 为日志记载的内部整数编号，无编号时为 `null`。接单暂停和撤销的对象是暂停记录，签到等预约动作的对象是顾客账号。查询超出保留范围返回空页。

**本组三个接口的常见失败**

| HTTP 状态 | 错误码 | 触发场景 |
| --- | --- | --- |
| `403` | [`200007`](#err-200007) · [`200008`](#err-200008) | 账号无管理员权限，或还需先修改临时密码。 |
| `404` | [`200013`](#err-200013) | 查询顾客的两项历史时，指定账号不存在或没有微信身份。 |
| `422` | [`100001`](#err-100001) | 路径参数、日期、枚举或分页值不合法。 |

令牌和系统错误见[通用失败](#通用拒绝鉴权与系统故障)。

## 共用响应结构

### 分页与不分页列表

分页返回 `data.items`、`data.total`、`data.offset`、`data.limit`。`total` 按相同筛选和权限统计。偏移超过总数时 `items=[]`，总数仍是原匹配总数。分类列表不分页，只有 `data.items`。

### 图片对象

用于头像、门店图、项目封面与详情图、通用上传。签名地址用于读取图片，关联操作提交 `media_id`。未关联的通用上传响应使用 `usage_location: null`，`group_sort_order: 0`、`caption: ""` 和 `is_visible: true` 是该阶段的输出默认值。

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `media_id` | 整数 | 文件 ID，保存关联时引用。 |
| `url` | 字符串 | OSS 存图的临时签名地址，用于查看完整尺寸。过期后重新查询对应资料。 |
| `expires_at` | 日期时间字符串 | 地址的 UTC 到期时间。默认有效期 600 秒，可配置。 |
| `mime_type` | 枚举 | 实际内容类型，`image/jpeg`、`image/png` 或 `image/webp`。 |
| `byte_size` | 整数，字节 | 规范化后存储的文件大小。 |
| `width_px` | 整数，像素 | 规范化后图片宽度。 |
| `height_px` | 整数，像素 | 规范化后图片高度。 |
| `usage_location` | 枚举或 `null` | 使用位置，`avatar`、`logo`、`exterior`、`environment`、`certificate`、`poster`、`cover`、`detail` 或 `service_poster`。刚上传未关联时为 `null`。 |
| `group_sort_order` | 整数 | 同一使用位置内从 `0` 开始排序。头像、Logo、封面固定为 `0`。 |
| `caption` | 字符串 | 图片说明，为空时 `""`。 |
| `is_visible` | 布尔值 | 用于公开门店与项目读取时的图片显隐。本人头像仍由本人接口鉴权。 |
| `display_image` | 对象或 `null` | 普通页面使用的展示图。同一 OSS 对象按位置缩小后返回。通用上传草稿未确定展示位置时为 `null`。 |
| `display_image.url` | 字符串 | 已包含 OSS 处理参数的临时地址。尺寸由展示位置决定，沿用存图格式。PC 图片展示和放大均使用此地址。小程序按现有交互查看原图时使用外层 `url`。 |
| `display_image.expires_at` | 日期时间字符串 | 展示图签名的 UTC 到期时间。 |

<a id="type-category"></a>
### 分类对象字段

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `id` | 整数 | 分类 ID。 |
| `name` | 字符串 | 分类名称。 |
| `business_type` | 枚举 | 分类业务类型，`wellness` 或 `life_service`。 |
| `sort_order` | 整数 | 分类排序值，范围 `0–2147483647`。数值较小的分类先显示，同值按分类 ID 升序。 |

<a id="type-service"></a>
### 项目对象字段

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `id` | 整数 | 项目 ID。 |
| `name` | 字符串 | 项目名称。 |
| `business_type` | 枚举 | `wellness` 养生，`life_service` 生活服务。 |
| `category_id` | 整数 | 所属分类 ID。 |
| `category_name` | 字符串 | 所属分类当前名称，由后端查询。 |
| `description` | 字符串 | 项目描述，未填写为 `""`。 |
| `price_cent` | 整数，分 | 服务价格。 |
| `duration_minutes` | 整数分钟或 `null` | 服务时长，生活服务为 `null`。 |
| `published` | 布尔值 | 项目当前是否上架。 |
| `sort_order` | 整数 | 项目之间的排序值，数值越小越靠前。 |
| `cover` | 图片对象或 `null` | 封面，无封面为 `null`。见[图片对象](#图片对象)。 |
| `detail_images` | 图片对象数组 | 详情图，项目列表固定为 `[]`。见[图片对象](#图片对象)。 |
| `poster` | 图片对象或 `null` | 单张海报。项目详情和新增、保存响应返回，首页预览与列表省略。 |

<a id="type-user"></a>
### 账号对象字段

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `id` | 整数 | 账号 ID。 |
| `username` | 字符串或 `null` | 后台登录名。微信注册账号可为 `null`。 |
| `role` | 枚举 | `customer` 普通顾客，`operator` 运营，`admin` 管理员。 |
| `is_active` | 布尔值 | 账号当前是否启用。 |
| `must_change_password` | 布尔值 | 是否需要先修改临时密码。 |

<a id="type-booking"></a>
### 预约对象字段

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `id` | 整数 | 预约 ID，供本人详情路径使用。 |
| `user_id` | 整数 | 发起预约的登录账号 ID。 |
| `service_id` | 整数 | 服务项目 ID。 |
| `service_name_snapshot` | 字符串 | 创建时的服务名称快照。 |
| `price_cent_snapshot` | 整数，分 | 创建时的价格快照。 |
| `booking_phone_snapshot_masked` | 字符串或 `null` | 创建时保存的预约联系电话快照的脱敏值，匿名化后可为空。 |
| `note` | 字符串或 `null` | 到店备注，无备注为 `null`。 |
| `start_at` | 日期时间字符串 | 服务开始时间，带门店时区偏移。 |
| `end_at` | 日期时间字符串 | 服务结束时间，带门店时区偏移。 |
| `occupied_until` | 日期时间字符串 | 含缓冲的占用截止时间，带门店时区偏移。 |
| `status` | 枚举 | `confirmed` 已确认，`in_service` 服务中，`completed` 已完成，`cancelled` 已取消，`no_show` 已爽约。 |
| `request_id` | UUIDv4 字符串 | 创建请求编号。 |
| `created_at` | 日期时间字符串 | 创建时间，带门店时区偏移。 |

<a id="type-mediaAdmin"></a>
### 图片管理记录字段

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `media_id` | 整数 | 图片 ID。 |
| `upload_purpose` | 枚举 | 上传登记用途，取值与同名筛选字段一致。 |
| `file_status` | 枚举 | 当前文件状态，取值与同名筛选字段一致。 |
| `uploaded_by_user_id` | 整数或 `null` | 上传者内部账号 ID，上传者已注销时为空。 |
| `created_at` | 日期时间字符串 | 文件登记的 UTC 时间。 |
| `unreferenced_since` | 日期时间字符串或 `null` | 未关联状态的 UTC 起算时间，有关联时为 `null`。 |
| `usage_count` | 整数 | 当前关联数，隐藏图也计入。 |
| `can_delete` | 布尔值 | 当前无关联、文件状态符合且文件路径受管时可尝试删除。提交删除后会再次核验。 |
| `cleanup_reason` | 字符串或 `null` | 安全的清理提示，无记录为 `null`。 |
| `usages` | 对象数组 | 实际使用关系，无关联时为 `[]`。 |
| `usages[].resource_type` | 枚举 | 关联对象类型，`user`、`store` 或 `service`。 |
| `usages[].resource_id` | 整数 | 相应类型下的对象 ID。 |
| `usages[].usage_location` | 枚举 | 实际使用位置，枚举同[图片对象](#图片对象)。 |

### 通用拒绝、鉴权与系统故障

| 适用范围 | 可返回的共用错误 |
| --- | --- |
| 业务路由及提交校验 | [`100001`](#err-100001)、[`100002`](#err-100002)、[`100003`](#err-100003)、[`100004`](#err-100004)、[`100099`](#err-100099) |
| 受保护业务接口 | [`200001`](#err-200001)、[`200002`](#err-200002)、[`200003`](#err-200003)、[`200004`](#err-200004)、[`900004`](#err-900004) |
| 后台资格、管理员角色和改密检查 | [`200006`](#err-200006)、[`200007`](#err-200007)、[`200008`](#err-200008)，按每个接口的权限要求判断。 |
| 含微信身份检查的接口 | [`900007`](#err-900007) |
| 含数据库读写的业务接口 | [`900001`](#err-900001)、[`900002`](#err-900002)、[`900003`](#err-900003) |
| 业务响应校验或未知异常 | [`900006`](#err-900006)、[`900099`](#err-900099) |

<a id="首发待实现路由"></a>

## 后续候选路由

| 方法 | 候选路径 | 何时补充 |
| --- | --- | --- |
| `GET` | `/api/admin/users/{user_id}` | 账号编辑当前复用列表和权限保存接口。联调确认需要独立账号详情时再审核。 |

## 错误响应结构

普通业务失败返回 `code/message/data`。HTTP 状态由响应单独提供。普通业务拒绝时 `data` 为 `null`。下面用缺少分类 ID 为例展示参数校验失败的同一结构。

```jsonc
{
  "code": 100001,
  "message": "请检查填写内容。",
  "data": {
    // 校验失败才有 errors。普通业务失败的 data 为 null。
    "errors": [
      {
        "code": 100101,
        // body 表示请求体。复杂字段还可能带数组下标。
        "loc": ["body", "category_id"],
        "message": "请选择服务分类。"
      }
    ]
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code` | 整数 | 外层业务错误码。 |
| `message` | 字符串 | 面向用户的错误提示。 |
| `data` | 对象或 `null` | 参数校验时含 `errors`，普通业务拒绝时为 `null`。 |
| `data.errors[].code` | 整数 | 单个字段或跨字段校验的错误码。 |
| `data.errors[].loc` | 字符串或整数数组 | 错误来源和字段位置，例如 `body`、`query`、`path`、字段名或数组下标。 |
| `data.errors[].message` | 字符串 | 具体校验提示。 |

后台登录失败也使用此业务结构。运行探针、框架预检和代理错误按各自格式。网络失败可能没有响应。部分 `401` 带 `WWW-Authenticate`。`429` 的 `Retry-After` 以秒表示剩余等待时间，`405` 可读取 `Allow`。写操作遇到网络错误或 `500`，可先查询确认是否已保存。预约重试继续用原 `request_id`。

## HTTP 状态码

| 状态码 | 含义 |
| --- | --- |
| `200` | 查询或操作成功 |
| `201` | 创建成功，预约命中同内容重试也返回此状态 |
| `400` | 请求内容无法读取 |
| `401` | 身份或凭证需要重新验证 |
| `403` | 运行环境或账号权限不允许 |
| `404` | 接口或目标资源不存在 |
| `405` | HTTP 方法不支持 |
| `409` | 业务状态或数据冲突 |
| `413` | 上传图片超过大小限制 |
| `422` | 请求字段或业务规则校验失败 |
| `429` | 密码尝试处于冷却期 |
| `500` | 服务端异常 |
| `503` | 服务配置或依赖不可用 |

## 错误码索引

编号来自[当前代码定义](../../apps/backend/error_codes.py)。`10` 请求、`20` 账号、`30` 门店、`40` 项目、`41` 分类、`50` 预约、`60` 图片、`90` 系统。花括号是服务端替换的安全提示参数。新增或改变编号含义需按项目约定审核，废弃编号不复用。

标注「字段」的错误码出现在 `data.errors[]`，外层码是 `100001`。密码超长的 `200011` 也可能来自这一层。

### 通用请求

| 错误码 | HTTP 状态 | 原因 | 对外提示 | 触发场景 | 关联接口 |
| --- | --- | --- | --- | --- | --- |
| <a id="err-100001"></a> `100001` | `422` | 请求参数校验失败集合，具体原因放在字段错误中。 | 请检查填写内容。 | 请求参数收集到一项或多项校验错误，具体原因位于 data.errors。 | [共用失败](#通用拒绝鉴权与系统故障) |
| <a id="err-100002"></a> `100002` | `404` | 请求的API路由不存在。 | 接口地址不存在，请检查访问地址。 | 1. 请求路径不在当前业务路由中。<br>2. 路径拼写错误，或仍请求已迁走的旧地址。 | [共用失败](#通用拒绝鉴权与系统故障) |
| <a id="err-100003"></a> `100003` | `405` | 路由不支持当前HTTP方法。 | 当前接口不支持此请求方式。 | 1. 路径存在但不支持请求的方法，例如对本人预约详情发送 POST。<br>2. 服务器可能在 Allow 响应头列出可用方法。 | [共用失败](#通用拒绝鉴权与系统故障) |
| <a id="err-100004"></a> `100004` | `400` | 请求正文无法读取或解析。 | 请求内容无法读取，请检查格式后重试。 | 框架无法读取或解析请求正文，例如 multipart 缺少必要边界或表单正文损坏。 | [共用失败](#通用拒绝鉴权与系统故障) |
| <a id="err-100099"></a> `100099` | 原状态 | 未登记的框架HTTP异常；处理器保留其原状态码。 | 请求未能处理，请检查后重试。 | 业务路径进入框架 HTTP 异常处理，状态没有独立映射时保留原 HTTP 状态。 | [共用失败](#通用拒绝鉴权与系统故障) |

### 字段校验

| 错误码 | HTTP 状态 | 原因 | 对外提示 | 触发场景 | 关联接口 |
| --- | --- | --- | --- | --- | --- |
| <a id="err-100101"></a> `100101`（字段） | `422` | 缺少必填字段。 | 请{action}{field}。 | 1. 缺少 JSON 必填字段，例如保存项目漏传 category_id。<br>2. 缺少必填 query 或表单项，例如选时漏传 date、上传漏传 image。 | [参数校验结构](#错误响应结构) |
| <a id="err-100102"></a> `100102`（字段） | `422` | JSON语法无效。 | 请求内容不是有效的JSON，请检查格式。 | JSON 缺少引号、括号或逗号位置错误，框架无法解析正文。 | [参数校验结构](#错误响应结构) |
| <a id="err-100103"></a> `100103`（字段） | `422` | 正文结构不符合输入模型。 | 请求内容应为JSON对象。 | 接口需要 JSON 对象，传入数组、字符串等不匹配的正文结构。 | [参数校验结构](#错误响应结构) |
| <a id="err-100104"></a> `100104`（字段） | `422` | 不能按要求读取整数。 | {field}请填写整数。 | 1. 路径或 Query 的整数无法解析，例如 limit=abc。<br>2. JSON 中对价格、容量等整数项提交不满足约束的数据。 | [参数校验结构](#错误响应结构) |
| <a id="err-100105"></a> `100105`（字段） | `422` | 不能按要求读取布尔值。 | {field}请选择开启或关闭。 | 1. 布尔输入无法解析，例如 published 填无效文本。<br>2. 账号启停要求严格布尔值，字符串 "true" 也不符合该字段。 | [参数校验结构](#错误响应结构) |
| <a id="err-100106"></a> `100106`（字段） | `422` | 不能按要求读取字符串。 | {field}请填写文字。 | 应为字符串的输入收到错误类型，例如把 booking_phone 传成数字。 | [参数校验结构](#错误响应结构) |
| <a id="err-100107"></a> `100107`（字段） | `422` | 字段值不在允许的选项中。 | {field}请选择{options}。 | 枚举输入超出允许值，例如 business_type=other 或上传用途填未知值。 | [参数校验结构](#错误响应结构) |
| <a id="err-100108"></a> `100108`（字段） | `422` | 文字过短或清理后为空。 | 请填写{field}。 | 必填文字太短或清理首尾空白后为空，例如 display_name 只填空格。 | [参数校验结构](#错误响应结构) |
| <a id="err-100109"></a> `100109`（字段） | `422` | 文字超过长度限制。 | {field}不能超过{max_length}个字符。 | 字符串超过对应长度，例如项目描述超过 10000 字符或到店备注超过 500 字符。密码长度错误另见 200011。 | [参数校验结构](#错误响应结构) |
| <a id="err-100110"></a> `100110`（字段） | `422` | 数值低于下限，含严格大于约束。 | {field}{comparison}{minimum}。 | 数字低于下限，例如 limit=0 或 price_cent 为负数。 | [参数校验结构](#错误响应结构) |
| <a id="err-100111"></a> `100111`（字段） | `422` | 数值超过上限，含严格小于约束。 | {field}{comparison}{maximum}。 | 数字超过上限，例如 limit=101 或 booking_capacity=101。 | [参数校验结构](#错误响应结构) |
| <a id="err-100112"></a> `100112`（字段） | `422` | 分钟数不符合指定倍数。 | {field}请填写{multiple_of}分钟的整数倍，例如30、45或60分钟。 | 要求按固定分钟倍数输入时提交其它整数，例如养生时长填 40，或缓冲填 10。 | [参数校验结构](#错误响应结构) |
| <a id="err-100113"></a> `100113`（字段） | `422` | 文字不符合格式约束。 | {field}{format_hint}。 | 字段值不符合所要求的格式，例如预约联系电话的号段不合规则或分类名含控制字符。 | [保存本人预约联系电话](#wechat-phone) |
| <a id="err-100114"></a> `100114`（字段） | `422` | 日期无法解析或不合法。 | 日期填写不正确，请使用有效日期，例如2026-11-05。 | 日期解析失败，例如选时填 2030-02-30。有效日期超出业务范围见 500006。 | [参数校验结构](#错误响应结构) |
| <a id="err-100115"></a> `100115`（字段） | `422` | 时间无法解析或不合法。 | 时间填写不正确，请使用有效时间，例如10:00。 | 时间解析失败，例如营业或预约开始时刻填 25:00。成功解析后不满足业务格式的时间见 300002 或 500008。 | [参数校验结构](#错误响应结构) |
| <a id="err-100116"></a> `100116`（字段） | `422` | 请求编号不是 UUIDv4。 | 预约请求编号无效，请重新发起提交。 | 创建预约时 request_id 不是合法的 UUIDv4，例如传普通文本或其它 UUID 版本。 | [参数校验结构](#错误响应结构) |
| <a id="err-100117"></a> `100117`（字段） | `422` | 模型禁止接收额外字段。 | 请求中包含不允许提交的字段。 | 禁止额外字段的 JSON 模型收到未知字段，例如在创建预约里提交 user_id。 | [参数校验结构](#错误响应结构) |
| <a id="err-100199"></a> `100199`（字段） | `422` | 未识别的请求参数校验类型。 | 此项填写不正确，请检查后重试。 | 字段校验失败但框架错误类型未单独映射，例如应为数组的 detail_images 收到 null。 | [参数校验结构](#错误响应结构) |

### 账号和权限

| 错误码 | HTTP 状态 | 原因 | 对外提示 | 触发场景 | 关联接口 |
| --- | --- | --- | --- | --- | --- |
| <a id="err-200001"></a> `200001` | `401` | 未携带Bearer凭证或认证方式不匹配。 | 请先登录后再操作。 | 1. 受保护接口缺少 Authorization 请求头。<br>2. 认证方案不是接口支持的 Bearer，无法取到令牌。 | [共用失败](#通用拒绝鉴权与系统故障) |
| <a id="err-200002"></a> `200002` | `401` | JWT校验失败或已过期。 | 登录信息无效或已过期，请重新登录。 | 1. JWT 已过期、签名无效或字段格式异常。<br>2. JWT 用途与入口不符，或微信账号的绑定与当前 AppID 不相符。<br>3. 续期时，微信令牌缺少有效的会话截止声明。<br>4. 自动恢复时，旧微信令牌与新微信码核验出的身份不符。 | [共用失败](#通用拒绝鉴权与系统故障) |
| <a id="err-200003"></a> `200003` | `401` | JWT版本与账号当前版本不一致。 | 当前登录已失效，请重新登录。 | 账号令牌版本与请求版本不同，例如退出、改密、重置密码或实际权限变更后仍带旧 JWT。 | [共用失败](#通用拒绝鉴权与系统故障) |
| <a id="err-200004"></a> `200004` | `401` | 凭证对应账号不存在或已停用。 | 当前账号无法使用，请联系管理员。 | 1. 令牌对应的账号已不存在或停用。<br>2. 微信登录匹配到了已停用或在核验时已消失的账号。 | [身份检查](#通用拒绝鉴权与系统故障) · [微信登录](#wechat-login) |
| <a id="err-200005"></a> `200005` | `401` | 登录、改密或重置确认中的密码验证失败。 | 登录时：账号或密码不正确，请重新输入。<br>本人改密：原密码不正确，请重新输入。<br>管理员重置：管理员密码不正确，请重新输入。 | 1. 后台登录的账号或密码不匹配。<br>2. 本人改密提供的原密码不匹配。<br>3. 管理员重置别人密码时，操作者自己的密码不匹配。 | [后台账号密码登录](#admin-login) · [修改本人后台密码](#admin-change-password) · [重置账号临时密码](#admin-user-reset) |
| <a id="err-200006"></a> `200006` | `403` | 账号不具备后台访问资格，登录时也包含停用。 | 当前账号无法进入后台，请联系管理员。 | 1. 后台密码登录时没有管理员或运营角色，或账号停用。<br>2. 账号身份校验后不具备当前后台业务资格。 | [身份检查](#通用拒绝鉴权与系统故障) · [后台登录](#admin-login) |
| <a id="err-200007"></a> `200007` | `403` | 操作需要管理员角色。 | 此操作需要管理员权限，请联系管理员。 | 1. 管理员专属接口收到运营请求，例如保存门店、删除分类或维护账号。<br>2. 运营调用通用上传并选择门店用途。<br>3. 写入期间重新检查后发现操作者已不满足管理员要求。 | [管理角色规则](#通用拒绝鉴权与系统故障) · [门店/项目图片上传](#media-upload) |
| <a id="err-200008"></a> `200008` | `403` | 临时密码尚未修改。 | 请先修改临时密码，再继续操作。 | 1. 临时密码账号直接进入要求已改密的后台业务、个人资料或后台预约测试。<br>2. 管理员重置密码前，操作者仍处于必须先改密状态。 | [共用失败](#通用拒绝鉴权与系统故障) |
| <a id="err-200009"></a> `200009` | `429` | 已有账号达到失败阈值，仍在冷却期。 | 密码尝试次数过多，请稍后再试。 | 已存在账号的后台登录、验证原密码或验证管理员密码达到失败阈值并处于冷却期，读取 Retry-After 得到剩余秒数。 | [后台账号密码登录](#admin-login) · [修改本人后台密码](#admin-change-password) · [重置账号临时密码](#admin-user-reset) |
| <a id="err-200010"></a> `200010` | `422` | 用户名不符合既有格式规则。 | 用户名请使用3至32位字母、数字或下划线。 | 后台登录或创建账号时，用户名不是 3–32 位 ASCII 字母、数字或下划线。 | [后台账号密码登录](#admin-login) · [创建后台账号](#admin-user-create) |
| <a id="err-200011"></a> `200011` | `422` | 密码长度不符合既有规则。 | 密码长度应为15至128个字符。 | 1. 后台登录或创建账号时，提供的密码长度不合规则。<br>2. 修改或重置目标新密码时没有满足 15–128 字符。带 128 字符上限的密码字段超长时也可作为字段错误返回。 | [后台账号密码登录](#admin-login) · [创建后台账号](#admin-user-create) · [修改本人后台密码](#admin-change-password) · [重置账号临时密码](#admin-user-reset) |
| <a id="err-200012"></a> `200012` | `422` | 新密码与原密码相同。 | 新密码不能与原密码相同，请重新设置。 | 本人修改密码或管理员重置目标密码时，提交的新密码能通过目标账号当前密码校验。 | [修改本人后台密码](#admin-change-password) · [重置账号临时密码](#admin-user-reset) |
| <a id="err-200013"></a> `200013` | `404` | 要管理的目标账号不存在。 | 账号不存在，请刷新账号列表。 | 更新权限或重置密码时，目标账号 ID 对应记录不存在。 | [更新账号权限及启停](#admin-user-access) · [重置账号临时密码](#admin-user-reset) |
| <a id="err-200014"></a> `200014` | `409` | 创建账号违反用户名唯一约束。 | 用户名已被使用，请换一个。 | 创建账号时用户名已经存在，包括同时提交重复用户名而由数据库拦截。 | [创建后台账号](#admin-user-create) |
| <a id="err-200015"></a> `200015` | `409` | 权限管理接口禁止修改管理员角色或启停状态。 | 管理员账号不能在此修改权限或停用。 | 尝试从权限/启停接口修改管理员目标账号。 | [更新账号权限及启停](#admin-user-access) |
| <a id="err-200016"></a> `200016` | `409` | 后台重置接口禁止重置管理员密码。 | 管理员请在个人改密中修改密码；忘记密码时请使用管理员密码恢复命令。 | 尝试从管理员重置接口修改管理员目标账号的密码。 | [重置账号临时密码](#admin-user-reset) |
| <a id="err-200017"></a> `200017` | `409` | 修改权限时目标账号在等待锁期间被删除。 | 账号信息已变化，请刷新后再操作。 | 修改权限加载目标后，等待锁期间该账号已不存在。 | [更新账号权限及启停](#admin-user-access) |
| <a id="err-200019"></a> `200019` | `401` | 微信登录code无效、过期或已被消费。 | 微信登录凭证已失效，请重新登录。 | 微信平台拒绝一次性登录码，例如码已过期或用过。 | [微信登录](#wechat-login) · [账号注销](#wechat-account-closure) |
| <a id="err-200020"></a> `200020` | `403` | 顾客入口保护后台身份。 | 此账号包含后台访问权限，请联系门店处理。 | 管理员、运营或有后台登录凭据的账号预查或提交注销。 | [注销预查](#wechat-account-closure-check) · [账号注销](#wechat-account-closure) |
| <a id="err-200021"></a> `200021` | `409` | 仍有处于注销拦截期限内的未结预约。 | 你还有未结束的预约，请先处理后再注销。 | 已确认或服务中的预约，距离服务结束尚未满 7 天。 | [注销预查](#wechat-account-closure-check) · [账号注销](#wechat-account-closure) |
| <a id="err-200022"></a> `200022` | `403` | 临时码对应微信身份与当前账号不一致。 | 微信身份与当前账号不一致，请切回原微信账号后重试。 | 使用了另一个微信账号取得的一次性临时码。 | [账号注销](#wechat-account-closure) |

### 门店

| 错误码 | HTTP 状态 | 原因 | 对外提示 | 触发场景 | 关联接口 |
| --- | --- | --- | --- | --- | --- |
| <a id="err-300001"></a> `300001` | `404` | 门店尚无配置记录。 | 门店信息尚未设置，请联系门店。 | 查询门店资料或预约选时、创建时，门店尚未配置。 | [读取公开门店](#store-public) · [读取后台门店配置](#store-get) · [查询可预约时间](#booking-slots) · [提交本人预约](#booking-create) |
| <a id="err-300002"></a> `300002`（字段） | `422` | 营业时间含时区、秒数或不符合15分钟粒度。 | 营业时间请按15分钟间隔设置，不填写秒数或时区。 | 保存门店时，开门或关门时间含时区、非零秒或没有对齐到 15 分钟。 | [保存门店配置](#store-save) |
| <a id="err-300003"></a> `300003`（字段） | `422` | 开门不早于关门，或试图跨天营业。 | 关门时间应晚于开门时间，目前不支持跨天营业。 | 保存门店时，开门时间等于或晚于关门时间，含尝试跨天营业。 | [保存门店配置](#store-save) |

### 服务项目

| 错误码 | HTTP 状态 | 原因 | 对外提示 | 触发场景 | 关联接口 |
| --- | --- | --- | --- | --- | --- |
| <a id="err-400001"></a> `400001` | `404` | 后台项目不存在；公开查询也包含下架项目。 | 项目不存在或暂不可用，请重新选择。 | 1. 读取公开项目详情时，项目缺失或未上架。<br>2. 读取后台详情、编辑或删除时，目标项目不存在或在保存期间消失。<br>3. 预约选时或提交新预约时，所选项目缺失或已下架。 | [读取公开项目详情](#service-public-get) · [读取后台项目详情](#service-admin-get) · [保存服务项目](#service-update) · [删除无预约的项目](#service-delete) · [查询可预约时间](#booking-slots) · [提交本人预约](#booking-create) |
| <a id="err-400002"></a> `400002` | `409` | 同业务类型项目重名，下架项目也参与。 | 已有同名项目，请修改名称或编辑原项目。 | 1. 新增项目时同一业务类型已有同名项目。<br>2. 编辑项目时与同类型的其它项目重名。<br>3. 并发保存由唯一约束拦截，已有下架项目仍计入。 | [创建服务项目](#service-create) · [保存服务项目](#service-update) |
| <a id="err-400003"></a> `400003` | `409` | 项目被预约引用，禁止物理删除。 | 项目已有预约记录，无法删除，可以将其下架。 | 删除项目时发现已有预约引用，包括查询后新预约先提交而被外键拦截。 | [删除无预约的项目](#service-delete) |
| <a id="err-400004"></a> `400004`（字段） | `422` | 养生项目未配置服务时长。 | 请填写服务时长。 | 新增或编辑养生项目时没有给出服务时长，显式 null 同样触发。 | [创建服务项目](#service-create) · [保存服务项目](#service-update) |
| <a id="err-400005"></a> `400005`（字段） | `422` | 生活服务填写了不应设置的预约时长。 | 生活服务无需预约，请将服务时长留空。 | 新增或编辑生活服务时给出了非空的预约时长。 | [创建服务项目](#service-create) · [保存服务项目](#service-update) |

### 服务分类

| 错误码 | HTTP 状态 | 原因 | 对外提示 | 触发场景 | 关联接口 |
| --- | --- | --- | --- | --- | --- |
| <a id="err-410001"></a> `410001` | `404` | 分类不存在或已被删除。 | 分类不存在，请刷新后重新选择。 | 1. 项目保存时所选分类不存在。<br>2. 编辑或删除时目标分类已不存在，也可能在保存期间消失。 | [编辑分类](#category-update) · [删除空分类](#category-delete) · [创建服务项目](#service-create) · [保存服务项目](#service-update) |
| <a id="err-410002"></a> `410002` | `409` | 同业务类型分类名称重复。 | 已有同名分类，请修改名称。 | 新增分类或改名时，同一业务类型下有其他分类使用该名称。 | [新增分类](#category-create) · [编辑分类](#category-update) |
| <a id="err-410003"></a> `410003` | `409` | 分类仍被项目引用，禁止删除。 | 分类下还有项目，请先调整这些项目的分类。 | 删除分类时仍有项目引用，包括已下架项目。 | [删除空分类](#category-delete) |
| <a id="err-410004"></a> `410004` | `409` | 所选分类与项目业务类型不一致。 | 项目和分类的业务类型不一致，请重新选择分类。 | 项目新增或编辑时，分类的 business_type 与提交的项目业务类型不同。 | [创建服务项目](#service-create) · [保存服务项目](#service-update) |
| <a id="err-410005"></a> `410005` | `409` | 保存期间分类关联已失效，如被并发删除。 | 所选分类已变化，请刷新后重新选择。 | 项目保存前的分类核验通过，但实际写入时关联已变化，例如并发删除分类导致联合外键冲突。 | [创建服务项目](#service-create) · [保存服务项目](#service-update) |

### 预约

| 错误码 | HTTP 状态 | 原因 | 对外提示 | 触发场景 | 关联接口 |
| --- | --- | --- | --- | --- | --- |
| <a id="err-500001"></a> `500001` | `409` | 预约整个占用区间容量不足。 | 该时段已约满，请选择其他时间。 | 创建新预约时，服务及缓冲覆盖的任一段已无容量。 | [提交本人预约](#booking-create) |
| <a id="err-500002"></a> `500002` | `422` | 不满足当前最小提前预约时间。 | 预约需至少提前{advance_text}，请选择更晚的时间。 | 新预约的开始时间虽然在未来，但没有满足门店配置的最少提前分钟数。 | [提交本人预约](#booking-create) |
| <a id="err-500003"></a> `500003` | `422` | 开始时间不晚于当前时刻。 | 该时间已过，请重新选择预约时间。 | 提交新预约时，开始时刻等于或早于门店当前时间。 | [提交本人预约](#booking-create) |
| <a id="err-500004"></a> `500004` | `422` | 服务及缓冲不能完整位于营业时间内。 | 该时段无法安排完整服务及准备时间，请重新选择。 | 提交新预约时，服务早于开门，或服务与缓冲未能在关门前结束。 | [提交本人预约](#booking-create) |
| <a id="err-500005"></a> `500005` | `422` | 开始时间不符合相对营业起点的时间粒度。 | 请从可预约时间列表中重新选择时间。 | 提交的开始时间未落在相对于营业起点的开始间隔上。 | [提交本人预约](#booking-create) |
| <a id="err-500006"></a> `500006` | `422` | 预约日期在过去或超过开放天数。 | 请选择今天至{last_date}之间的预约日期。 | 可预约时间查询或新预约提交的日期早于当天，或超过开放日期范围。 | [查询可预约时间](#booking-slots) · [提交本人预约](#booking-create) |
| <a id="err-500007"></a> `500007` | `422` | 生活服务不允许线上预约。 | 生活服务无需线上预约，请到店办理。 | 对生活服务尝试线上选时或提交新预约。 | [查询可预约时间](#booking-slots) · [提交本人预约](#booking-create) |
| <a id="err-500008"></a> `500008`（字段） | `422` | 开始时间含秒数、微秒或时区。 | 预约时间请填写到分钟，例如10:00，不填写秒数或时区。 | 预约开始时间已能解析，但带了时区、非零秒或非零微秒。作为参数校验的字段错误返回。 | [提交本人预约](#booking-create) |
| <a id="err-500009"></a> `500009` | `409` | 同账号同request_id对应不同创建内容。 | 本次提交与原预约不一致，请核对原预约后再提交。 | 同一个账号复用已有 request_id，但项目、开始时间或清理后的备注已改变。 | [提交本人预约](#booking-create) |
| <a id="err-500010"></a> `500010` | `422` | 微信用户创建新预约前尚未填写当前联系电话。 | 请先填写预约联系电话。 | 微信账号提交新预约前未保存当前预约联系电话。 | [提交本人预约](#booking-create) |
| <a id="err-500011"></a> `500011` | `404` | 预约不存在或不属于当前账号，统一返回404避免泄露归属。 | 未找到这笔预约。 | 1. 读取本人预约详情时预约不存在。<br>2. 该预约属于其他账号，外部也只收到同样的 404。 | [读取本人预约详情](#booking-get) |

| <a id="err-500012"></a> `500012` | `409` | 当前预约状态或已保存的取消记录不允许本次操作。 | 这笔预约当前无法执行该操作，请刷新详情后查看。 | 取消、告知、签到或完成时的状态冲突，例如已取消仍尝试签到，或已完成后再尝试签到。快捷确认的核对时间已变化时返回「预约时间已变更，请重新查找。」 | [门店取消](#booking-admin-cancel) · [到店签到](#booking-admin-check-in) · [完成服务](#booking-admin-complete) |
| <a id="err-500013"></a> `500013` | `409` | 顾客预览或首次取消、门店首次取消时已到预约开始时间。 | 这笔预约已到开始时间，无法在线取消。 | 顾客取消预览，或顾客、门店首次提交取消时已到预约开始。 | [门店取消](#booking-admin-cancel) · [顾客取消](#booking-cancel) |

| <a id="err-500014"></a> `500014` | `409` | 完成服务时间早于本次预约开始。 | 预约还没开始，请到开始时间再操作。 | 运营在预约开始前提交完成。 | [完成服务](#booking-admin-complete) |
| <a id="err-500015"></a> `500015` | `409` | 首次签到已经到原服务结束时间。 | 预约服务时段已结束，无法签到。 | 当前时间等于或晚于原服务结束，仍试图首次签到。 | [到店签到](#booking-admin-check-in) |
| <a id="err-500016"></a> `500016` | `422` | 未签到的完成补记缺少说明。 | 这笔预约还未签到，请填写完成备注。 | 预约仍为已确认，且提交的备注为空。 | [完成服务](#booking-admin-complete) |
| <a id="err-500017"></a> `500017` | `422` | 签到码不匹配当前预约。 | 签到码不正确，请核对后重试。 | 六位输入与该预约的码不符，未达到冷却阈值。 | [到店签到](#booking-admin-check-in) |
| <a id="err-500018"></a> `500018` | `429` | 查码或逐笔签到达到允许次数。 | 签到码尝试次数过多，请稍后重试。 | 账号查码窗口已满，或同一预约第 5 次输错或冷却未结束。两种情况都返回 Retry-After。 | [快捷查码](#booking-admin-check-in-lookup) · [到店签到](#booking-admin-check-in) |

| <a id="err-500019"></a> `500019` | `409` | 顾客提交临期取消前未确认。 | 这笔预约已进入临期，请查看提示后再确认取消。 | 取消提交。 | [取消提交](#booking-cancel) |
| <a id="err-500020"></a> `500020` | `409` | 顾客取消时当前限制天数未确认。 | 本次取消将触发预约限制，请查看提示后重新确认。 | 取消提交。 | [取消提交](#booking-cancel) |
| <a id="err-500021"></a> `500021` | `409` | 原预约已进入临期或开始。 | 这笔预约已不能在线改约，请联系门店。 | 改约选时或提交。 | [改约选时或提交](#booking-reschedule) |
| <a id="err-500022"></a> `500022` | `409` | 已用完改约次数或门店关闭改约。 | 这笔预约已无可用的线上改约次数。 | 改约选时或提交。 | [改约选时或提交](#booking-reschedule) |
| <a id="err-500023"></a> `500023` | `409` | 原服务尚未结束。 | 服务时段还未结束，暂不能标记爽约。 | 标记爽约。 | [标记爽约](#booking-admin-no-show) |
| <a id="err-500024"></a> `500024` | `403` | 顾客有有效限制并尝试新建预约。 | 预约限制将于以下时间结束<br>{expires_at} | 提交新预约。 | [提交新预约](#booking-create) |
| <a id="err-500025"></a> `500025` | `409` | 目标服务或缓冲与暂停重叠。 | 该时段暂停线上预约，请选择其他时间。 | 创建或改约。 | [创建或改约](#booking-create) |
| <a id="err-500026"></a> `500026` | `404` | 指定限制记录不存在。 | 未找到这条预约限制，请刷新后查看。 | 提前解除。 | [提前解除](#booking-restriction-release) |
| <a id="err-500027"></a> `500027` | `404` | 指定暂停记录不存在。 | 未找到这条暂停记录，请刷新后查看。 | 撤销暂停。 | [撤销暂停](#booking-closure-revoke) |
| <a id="err-500028"></a> `500028` | `422` | 自定义暂停开始已过或结束不晚于开始。 | 请选择有效的暂停开始和结束时间。 | 自定义暂停。 | [自定义暂停](#booking-closure-create) |
| <a id="err-500029"></a> `500029` | `409` | 同一操作者用原暂停请求编号提交不同内容。 | 本次暂停设置与原提交不一致，请刷新后重试。 | 创建暂停。 | [创建暂停](#booking-closure-create) |
| <a id="err-500030"></a> `500030` | `409` | 同一预约用原改约请求编号提交不同目标。 | 本次改约与原提交不一致，请核对后重试。 | 提交改约。 | [提交改约](#booking-reschedule) |
| <a id="err-500031"></a> `500031` | `409` | 首次签到时，尚未结束的预约不属于门店当地当天。 | 请在预约当天签到。 | 为未来日期的预约提交首次签到。 | [到店签到](#booking-admin-check-in) |

### 图片

| 错误码 | HTTP 状态 | 原因 | 对外提示 | 触发场景 | 关联接口 |
| --- | --- | --- | --- | --- | --- |
| <a id="err-600001"></a> `600001` | `413` | IMAGE_TOO_LARGE；读取/规范化后字节超限 | 图片太大，请上传不超过{max_mb}MB的图片。 | 1. 上传时文件原始字节数超限。<br>2. 图片规范化后的字节数超限。 | [上传或更换微信头像](#wechat-avatar) · [上传或更换后台头像](#admin-avatar) · [上传门店或项目图片](#media-upload) |
| <a id="err-600002"></a> `600002` | `422` | IMAGE_FORMAT_UNSUPPORTED；实际格式不支持 | 暂不支持这种图片格式，请选择JPEG、PNG或WebP图片。 | 图片实际内容不在支持的 JPEG、PNG、WebP 格式中，例如可识别的 GIF 或 SVG。 | [上传或更换微信头像](#wechat-avatar) · [上传或更换后台头像](#admin-avatar) · [上传门店或项目图片](#media-upload) |
| <a id="err-600003"></a> `600003` | `422` | IMAGE_UNREADABLE；空文件、损坏或无法解码 | 图片无法读取，请重新选择。 | 上传文件为空、损坏或图片无法完整解码。 | [上传或更换微信头像](#wechat-avatar) · [上传或更换后台头像](#admin-avatar) · [上传门店或项目图片](#media-upload) |
| <a id="err-600004"></a> `600004` | `422` | IMAGE_PIXELS_EXCEEDED；解码像素超限 | 图片尺寸过大，请缩小后再上传。 | 图片解码后的像素数超过限制，或解码器触发超大图保护。 | [上传或更换微信头像](#wechat-avatar) · [上传或更换后台头像](#admin-avatar) · [上传门店或项目图片](#media-upload) |
| <a id="err-600005"></a> `600005` | `404` | MEDIA_UNAVAILABLE；记录缺失、无权新关联或不可引用 | 图片不可用，请重新选择或上传。 | 1. 绑定的文件不存在、不处于可引用状态、路径不受管或当前操作者无权建立该新关联。<br>2. 删除时记录不存在、仍在上传或不属于受管文件。<br>3. 上传中遭遇并发清理而不能确认文件可用。 | [保存门店配置](#store-save) · [创建服务项目](#service-create) · [保存服务项目](#service-update) · [上传或更换微信头像](#wechat-avatar) · [上传或更换后台头像](#admin-avatar) · [上传门店或项目图片](#media-upload) · [删除未使用图片](#media-delete) |
| <a id="err-600006"></a> `600006` | `409` | MEDIA_PURPOSE_MISMATCH；用途与使用位置不匹配 | 这张图片不能用于此位置，请重新选择。 | 保存门店或项目图片时，文件登记用途与目标使用位置不符，例如拿详情图做封面。 | [保存门店配置](#store-save) · [创建服务项目](#service-create) · [保存服务项目](#service-update) |
| <a id="err-600007"></a> `600007` | `409` | MEDIA_IN_USE；物理删除时仍有引用 | 图片仍在使用，请先从相关资料中移除。 | 管理员删除图片时仍有任何实际引用，包括不公开展示的关联。 | [删除未使用图片](#media-delete) |
| <a id="err-600008"></a> `600008` | `422` | IMAGE_COUNT_EXCEEDED；单图/图组数量超过限制 | 图片数量超过上限，请减少后再保存。 | 单图位置超过一张，或其它同组图片数超过配置上限。 | [保存门店配置](#store-save) · [创建服务项目](#service-create) · [保存服务项目](#service-update) |

### 系统和依赖

| 错误码 | HTTP 状态 | 原因 | 对外提示 | 触发场景 | 关联接口 |
| --- | --- | --- | --- | --- | --- |
| <a id="err-900001"></a> `900001` | `503` | 数据库连接参数未配置完成。 | 数据服务尚未配置，请联系维护人员。 | 业务接口需要数据库连接，而后端尚未配置用来建立连接的必要参数。 | [共用失败](#通用拒绝鉴权与系统故障) |
| <a id="err-900002"></a> `900002` | `503` | 数据库连接或结构等导致操作失败。 | 数据服务暂时不可用，请联系维护人员。 | 业务接口数据库连接失败、必要表结构缺失或查询/写入失败。运行探针使用自己的失败结构。 | [共用失败](#通用拒绝鉴权与系统故障) |
| <a id="err-900003"></a> `900003` | `409` | 未归入具体业务原因的数据库约束冲突。 | 数据存在冲突，请刷新后检查填写内容。 | 1. 数据库产生未单独映射的约束冲突。<br>2. 微信登录发现身份或 UnionID 冲突。<br>3. 图片关联清单在同组重复使用了同一个文件。 | [数据库业务错误](#通用拒绝鉴权与系统故障) · [微信登录](#wechat-login) · [门店保存](#store-save) · [项目保存](#service-update) |
| <a id="err-900004"></a> `900004` | `503` | JWT签名配置不满足要求。 | 登录服务尚未配置，请联系维护人员。 | 1. 后台或微信签发 JWT 时没有可用的密钥。<br>2. 受保护入口验证 JWT 时签名配置不满足要求。 | [后台登录](#admin-login) · [微信登录](#wechat-login) · [受保护业务接口](#通用拒绝鉴权与系统故障) |
| <a id="err-900005"></a> `900005` | `503` | 令牌版本达到上限，禁止回绕。 | 账号状态暂时无法更新，请联系维护人员。 | 退登、改密、重置密码或实际权限变更时要递增令牌版本，但达到范围上限。 | [退出微信登录](#wechat-logout) · [修改本人后台密码](#admin-change-password) · [退出后台登录](#admin-logout) · [更新账号权限及启停](#admin-user-access) · [重置账号临时密码](#admin-user-reset) |
| <a id="err-900006"></a> `900006` | `500` | 后端输出不符合响应模型。 | 服务响应异常，请稍后再试。 | 业务接口生成的数据不符合定义的响应模型。 | [共用失败](#通用拒绝鉴权与系统故障) |
| <a id="err-900007"></a> `900007` | `503` | 微信AppID或AppSecret缺失、错误。 | 微信登录配置有误，请联系维护人员。 | 1. 微信登录缺少 AppID 或 AppSecret，或微信平台不接受配置。<br>2. 微信本人或微信预约身份核验时未配置 AppID。 | [身份检查](#通用拒绝鉴权与系统故障) · [微信登录](#wechat-login) |
| <a id="err-900008"></a> `900008` | `503` | 微信调用失败、平台响应异常或未获得有效身份。 | 微信登录暂时不可用，请稍后重试。 | 1. 微信上游调用超时或失败。<br>2. 响应格式异常、错误未单独映射或没有返回有效微信身份。 | [微信登录](#wechat-login) |
| <a id="err-900009"></a> `900009` | `503` | OSS_NOT_CONFIGURED；凭据/地域/桶/域名配置或鉴权错误 | 图片服务尚未配置正确，请联系管理员。 | 1. 图片配置未就绪，例如凭据、桶、地域或自定义域名不符合要求。<br>2. OSS 返回鉴权或配置类错误。 | [读取公开门店](#store-public) · [读取后台门店配置](#store-get) · [保存门店配置](#store-save) · [查询公开项目列表](#service-public-list) · [读取首页养生预览](#service-home-preview) · [读取公开项目详情](#service-public-get) · [查询后台项目列表](#service-admin-list) · [创建服务项目](#service-create) · [读取后台项目详情](#service-admin-get) · [保存服务项目](#service-update) · [读取微信本人资料](#wechat-me) · [保存微信显示名称](#wechat-profile) · [上传或更换微信头像](#wechat-avatar) · [读取后台本人资料](#admin-me) · [保存后台显示名称](#admin-profile) · [上传或更换后台头像](#admin-avatar) · [上传门店或项目图片](#media-upload) · [删除未使用图片](#media-delete) |
| <a id="err-900010"></a> `900010` | `503` | OSS_UNAVAILABLE；OSS超时或调用失败 | 图片服务暂时不可用，请稍后再试。 | 1. OSS 调用超时、连接异常或服务失败。<br>2. 生成临时签名或删除图片时发生存储故障。 | [读取公开门店](#store-public) · [读取后台门店配置](#store-get) · [保存门店配置](#store-save) · [查询公开项目列表](#service-public-list) · [读取首页养生预览](#service-home-preview) · [读取公开项目详情](#service-public-get) · [查询后台项目列表](#service-admin-list) · [创建服务项目](#service-create) · [读取后台项目详情](#service-admin-get) · [保存服务项目](#service-update) · [读取微信本人资料](#wechat-me) · [保存微信显示名称](#wechat-profile) · [上传或更换微信头像](#wechat-avatar) · [读取后台本人资料](#admin-me) · [保存后台显示名称](#admin-profile) · [上传或更换后台头像](#admin-avatar) · [上传门店或项目图片](#media-upload) · [删除未使用图片](#media-delete) |
| <a id="err-900099"></a> `900099` | `500` | 其他未预料到的程序异常。 | 服务暂时无法处理请求，请稍后再试。 | 业务接口出现未单独处理的内部程序异常。 | [共用失败](#通用拒绝鉴权与系统故障) |

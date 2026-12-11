# 暂停线上接单案例

这是一个可独立阅读的单门店业务案例，包含事务、数据、接口和人工验收模板。示例字段、权限、状态和错误码适用于本案例。

## 设计与数据

**功能目标。** 运营在营业控制弹窗确认暂停，新增或改期的预约不能占用相交区间，已有预约继续保留。工作台显示有效暂停并可撤销指定记录。

**流程。** 运营提交模式和请求号 => FastAPI 校验参数组合 => 锁门店并复核运营身份 => 先查该账号原请求 => 同内容返回原区间、不同内容返回冲突 => 计算区间并提交暂停 => 工作台刷新。自定义时间非法时回滚。撤销指定记录，其他相交暂停继续生效。

**规则。** 固定时长以本次创建时刻为起点，今日停止以门店当地次日零点为终点。自定义允许带时区的未来或当前开始时刻，结束须更晚。有效区间为左闭右开，即开始时刻算生效、结束时刻不再生效。选时、新建和改期与当前暂停区间比较完整占用时段，含缓冲。

| 表/对象 | 字段 | 类型、约束和理由 |
| --- | --- | --- |
| `store_closure` | `id` | 自增整数主键。撤销时精确定位指定记录。 |
| `store_closure` | `closure_mode` | 非空枚举字符串，保留当时选择的方式，并用于比对重试。 |
| `store_closure` | `start_at`、`end_at` | 非空 UTC `DATETIME(6)`，开始早于结束。持久化实际区间，延迟重试不会顺延。 |
| `store_closure` | `created_at`、`created_by_user_id` | 创建时刻和操作者。身份来自服务端，用户外键允许在删除账号后置空。 |
| `store_closure` | `request_id` | 非空 UUIDv4 字符串，与创建者联合唯一。同一个人可用新请求号另建暂停。 |
| `store_closure` | `revoked_at`、`revoked_by_user_id` | 可空。保留撤销时刻和操作者，未撤销时为空，历史可追溯。 |

请求和响应见[暂停契约示例](#http-契约)，执行步骤见[人工验收样例](#人工验收)。实现后核对同请求号重试是否沿用原区间，以及撤销后与另一个有效暂停重叠的时段是否仍受限。

## HTTP 契约

`POST /api/admin/closures` 供管理员或运营在营业控制弹窗提交，带 `Authorization: Bearer <已获授权的测试令牌>` 和 `Content-Type: application/json`，无路径参数、无 Query。任选一种模式。区间和事务见[暂停技术设计](#设计与数据)。

### 模式字段组合

每种模式都提交 `closure_mode` 和 `request_id`。其余字段按模式选择。

| 模式 | 额外必填 | 必须省略 | 值和时间规则 |
| --- | --- | --- | --- |
| `duration` | `duration_minutes` | `start_at`、`end_at` | 只接收整数 15、30、60，单位为分钟。 |
| `today` | 无 | `duration_minutes`、`start_at`、`end_at` | 后端从当前时刻算至门店当地次日零点。 |
| `custom` | `start_at` 和 `end_at` | `duration_minutes` | 两者都带时区。开始不得早于当前时间，结束晚于开始。 |

模式内的必填值省略或传 `null`，返回 HTTP 422，外层 `100001`、明细 `100101`。例如 `duration_minutes: null` 属于缺少固定时长。对于本模式禁止的字段，出现字段本身就触发明细 `100117`。例如 `today` 携带 `duration_minutes: null`。

### 请求参数

| 参数 | 类型 | 默认值 | 必填 | 描述 |
| --- | --- | --- | --- | --- |
| `closure_mode` | 枚举 | — | 是 | `duration` 固定分钟，`today` 现在到门店次日零点，`custom` 指定区间。 |
| `request_id` | UUIDv4 | — | 是 | 客户端为本次逻辑操作生成。请求重试复用同一个 UUID，两次不同操作各用新 UUID。 |
| `duration_minutes` | 整数，分钟 | — | 仅 `duration` | 15、30、60 三档。其余模式省略。 |
| `start_at` | 带时区日期时间 | — | 仅 `custom` | 暂停开始时间，不得早于当前时间。与 `end_at` 成对提供。 |
| `end_at` | 带时区日期时间 | — | 仅 `custom` | 暂停结束时间，须晚于 `start_at`。与 `start_at` 成对提供。 |

请求内演示 UUID 仅用于隔离示例，实际重新创建应换新值。

**固定时长暂停。** 下面的请求填写 30 分钟。

```jsonc
{
  "closure_mode": "duration",
  "duration_minutes": 30,
  "request_id": "773e6c12-5c4f-482e-a90f-ea3748e372e1"
  // 后端从当前时刻起计算 30 分钟。提交时省略 start_at 和 end_at。
}
```

**今日停止接单。** 提交模式和请求号，由后端计算区间。

```jsonc
{
  "closure_mode": "today",
  "request_id": "5fb70c81-7c41-4cbb-aea1-0b1d6fcd923d"
  // 后端计算门店当地次日零点。提交时省略时长和起止时刻。
}
```

**自定义暂停区间。** 提交带时区的起止时刻。

```jsonc
{
  "closure_mode": "custom",
  "request_id": "219893e5-ec6a-4503-8ec8-82fd0702fef0",
  "start_at": "2030-01-02T12:30:00+08:00",
  "end_at": "2030-01-02T13:00:00+08:00"
  // 采用隔离示例日期。真实测试使用未来时段，两个时间都要带时区。
}
```

成功响应 HTTP 201。下面演示于门店当地 12:00 提交 `duration`，ID 与时间以实际响应为准。

```jsonc
{
  "code": 0,
  "message": "暂停已设置。",
  "data": {
    "id": 6, // 撤销时用该 ID。
    "closure_mode": "duration",
    "start_at": "2030-01-02T12:00:00+08:00",
    "end_at": "2030-01-02T12:30:00+08:00",
    "revoked_at": null
  }
}
```

| 参数 | 类型 | 描述 |
| --- | --- | --- |
| `code`、`message` | 整数、字符串 | 业务编号和对外提示，成功编号为 0。 |
| `data.id` | 整数 | 暂停记录 ID。 |
| `data.closure_mode` | 枚举 | 当时选择的暂停方式。 |
| `data.start_at`、`data.end_at` | 带时区日期时间 | 已保存的实际生效区间。 |
| `data.revoked_at` | 带时区日期时间或 `null` | 已撤销时返回撤销时刻。 |

| HTTP | 外层/明细码 | 内部含义与触发 |
| --- | --- | --- |
| 401 | `200001` | 需要登录，缺少令牌。 |
| 403 | `200006` | 当前身份缺管理权限。 |
| 409 | `500029` | 同操作者用原请求号提交不同内容。 |
| 422 | `100001 / 100101` | 暂停模式内必填参数缺失。 |
| 422 | `100001 / 100107` | 时长超出 15、30、60 三档。 |
| 422 | `100001 / 100117` | 提交了当前模式不接受的字段。 |
| 422 | `500028` | 自定义区间开始已过或结束不晚于开始。 |

例如 `duration` 漏传时长，跨字段校验的 `loc` 指向请求体。生产配置的环境限制另外按项目实际约定。

```json
{
  "code": 100001,
  "message": "请检查填写内容。",
  "data": {
    "errors": [
      {
        "code": 100101,
        "loc": ["body"],
        "message": "请填写暂停时长（15、30或60分钟）。"
      }
    ]
  }
}
```

普通业务拒绝的示例。自定义结束等于开始时返回 HTTP 422。

```json
{
  "code": 500028,
  "message": "请选择有效的暂停开始和结束时间。",
  "data": null
}
```

## 人工验收

在实现了本节接口契约的隔离环境演练。准备一条营业时间为 07:30–21:30 的测试门店记录，以及具备运营权限、启用且已改密的测试账号。账号数据见第 1 步。暂停记录从空状态开始。在 Swagger 展开对应操作并点击「Try it out」。演示 UUID 是一次测试的输入，下一轮新建换新 UUID。

1. **授权运营。** 在 Swagger 点「Authorize」，选择后台账号登录。词条对应 `POST /api/admin/auth/login` 的表单，有用户名和密码必填，保留 Swagger 其余可选字段的默认值。

   ```text
   username = test_operator
   password = Fixture-Operator-Only-42!
   ```

   预期 HTTP 200。后台登录返回 `access_token`、`token_type="bearer"`、`expires_in` 和 `must_change_password=false`。Swagger 保存本轮授权，随后写请求带该令牌。

2. **暂停 30 分钟。** 执行 `POST /api/admin/closures`，无路径参数和 Query。请求体如下。

   ```json
   {
     "closure_mode": "duration",
     "duration_minutes": 30,
     "request_id": "773e6c12-5c4f-482e-a90f-ea3748e372e1"
   }
   ```

   预期 HTTP 201、`code=0`、`data.closure_mode="duration"`、`data.revoked_at=null`。`end_at` 比 `start_at` 晚 30 分钟。记下 `data.id` 和两端时间。

3. **模拟网络重试。** 在同一接口用同一运营身份原样重发。

   ```json
   {
     "closure_mode": "duration",
     "duration_minutes": 30,
     "request_id": "773e6c12-5c4f-482e-a90f-ea3748e372e1"
   }
   ```

   预期仍是 HTTP 201、`code=0`，且 ID、起止时间均与第 2 步一致。

4. **验证不同内容的冲突。** 对 `POST /api/admin/closures` 保持第 2 步的请求号，只把时长改为 60 分钟。

   ```json
   {
     "closure_mode": "duration",
     "duration_minutes": 60,
     "request_id": "773e6c12-5c4f-482e-a90f-ea3748e372e1"
   }
   ```

   预期 HTTP 409、`code=500029`、`data=null`。原暂停仍是 30 分钟。

5. **验证模式字段校验。** 向同一路径提交今日停止模式，刻意带上只属于固定时长的字段。

   ```json
   {
     "closure_mode": "today",
     "duration_minutes": 15,
     "request_id": "820cbcb2-cc4b-4be1-9a98-631158adc5b3"
   }
   ```

   预期 HTTP 422、外层 `code=100001`，明细码 `100117`，`loc=["body","duration_minutes"]`。没有新增今日暂停。

6. **撤销并确认。** 在第 2 步创建的暂停仍有效时执行 `POST /api/admin/closures/{closure_id}/revoke`。把第 2 步 `data.id` 填入 `closure_id`，无 Query、无请求体。预期 HTTP 200、`code=0`，相同 ID 的 `revoked_at` 变为带时区的时刻。再执行 `GET /api/admin/workbench`，无参数、无请求体，预期 HTTP 200、`code=0`，`data.booking_closures` 无该 ID，其他仍有效的暂停照常显示。

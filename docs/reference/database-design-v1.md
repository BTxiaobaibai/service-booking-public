# 数据库设计与当前模型

**更新日期：** 2026-12-08。

本文负责表字段、关联、数据库约束及结构升级。业务规则见[PRD](../product/prd.md)，调用/提交/锁顺序见[图片详细设计](system-architecture-design.md#图片上传与事务详细设计)，HTTP格式见[接口契约](api-contract-v1.md)。数据库是否实际升级、测试及发布只见[项目状态](../status.md)。

下方十一表描述当前代码要求的数据库结构。新环境先创建并选中目标库，再一次导入 [init.sql](../../apps/backend/sql/init.sql)。同一脚本用于本地、ECS 联调与正式环境，应用启动时从 `.env` 的 `DB_NAME` 连接已初始化的库。具体操作见[启动教程](../../启动教程.md)，实际验收见[项目状态](../status.md)。

## 当前实际数据模型

本节以apps/backend/models及当前SQL为准。代码要求十一张表。v0.8 新增预约限制和门店暂停，v0.10.2 新增注销后的限期预约限制摘要。

| 实际表 | 当前数据与关键约束 | 源码 |
| --- | --- | --- |
| store_profile | 单店id=1，基础信息、公开微信联系方式、地图坐标、同日营业时间及预约规则；坐标和规则受CHECK约束 | [store.py](../../apps/backend/models/store.py) |
| service_category | id/name/business_type/sort_order。同类名称唯一，供项目选择与排序 | [category.py](../../apps/backend/models/category.py) |
| service_item | category_id加business_type联合外键保证分类归属；同业务类型名称唯一；价格、时长、上架和排序 | [service.py](../../apps/backend/models/service.py) |
| users | 可空后台凭据和微信标识、单一联系电话、显示名称、固定角色、启停和令牌版本/失败计数 | [user.py](../../apps/backend/models/user.py) |
| appointments | 项目及联系方式快照、备注、start_at/end_at/occupied_until、request_id；账号＋编号唯一；状态为confirmed、in_service、completed、cancelled或no_show，默认confirmed | [appointment.py](../../apps/backend/models/appointment.py) |
| appointment_event | 保存取消、告知、签到、完成、改约、爽约及更正；每个预约各类事件最多一条 | [appointment.py](../../apps/backend/models/appointment.py) |
| booking_restriction | 按违规来源保留限制起止、当时的计次门槛和解除记录 | [booking_control.py](../../apps/backend/models/booking_control.py) |
| retained_booking_restriction | 仅存微信身份 HMAC 摘要与限制原到期时间 | [booking_control.py](../../apps/backend/models/booking_control.py) |
| store_closure | 指定暂停区间、防重编号和撤销记录 | 同上 |
| media_asset | 文件定位、实际属性、上传者及清理状态 | [media.py](../../apps/backend/models/media.py) |
| media_usage | 文件在用户、门店或项目中的使用关系、位置和展示属性 | 同上 |

当前用户由同一users表保存；username唯一，微信AppID＋OpenID组合唯一，非空UnionID在本实例单一开放平台范围内唯一。微信新账号没有密码凭据。微信标识列在MySQL区分大小写；联系电话只作联系、不跨账号唯一，历史预约保留创建时快照。

原项目名称/分类唯一性及账号安全约束继续保留。预约用户与项目外键RESTRICT，历史项目、时间、价格和电话快照不随资料编辑追改；创建借用门店行锁协调容量，不写门店内容。当前未建下文的日期锁、独立幂等表、独立会话或后台账户表。

当前业务ID为整数，接口也返回JSON数字；时间字段按UTC保存，门店日期/时间转换由业务层完成。下方完整参考中的BIGINT字符串ID、occupied_end_at、app_user及通用owner_type不是当前实现字段。

### 服务分类排序

`service_category.sort_order` 为非空 `INT`，范围 `0–2147483647`，默认 `100`。分类由 `(sort_order, id)` 决定顺序，同类型分类名称唯一及项目关联约束保持原规则。

统一入口在旧库缺少排序列时按默认值 `100` 补齐，并补上排序约束。已有排序及分类关联保留。操作见[初始化与升级](#当前结构初始化与升级)。

### 门店联系与导航字段

`store_profile` 新增公开 `wechat_contact`（`VARCHAR(100) NOT NULL DEFAULT ''`）和门店经纬度 `latitude`、`longitude`（`DECIMAL(10,7) NULL`）。坐标约束 `ck_store_coordinates` 允许两项均空，或两项同时有值且纬度在 −90 至 90、经度在 −180 至 180。`online_booking_state` 由后端按请求计算。

统一入口补齐联系信息列和坐标约束。原有门店资料保留，新增联系微信的旧行取空串，新增坐标取 `NULL`。完成后用 `/ready` 和 `/api/store` 核对。

## 当前预约处理结构

`appointments.status` 允许 `confirmed`（默认）、`in_service`、`completed`、`cancelled` 和 `no_show`。`appointment_event` 用 `id`（INT 自增）、`appointment_id`（INT 外键）、`event_type`、`actor_user_id`（可空 INT 外键）、`occurred_at`（UTC DATETIME(6)）记录变化，`reason_text`（VARCHAR(500)）用于门店取消和漏签到完成补记。`store_cancelled` 必有原因，`customer_notified` 原因为空。`checked_in` 和 `completed` 分别记录签到和完成，前者原因为空，后者的漏签到备注通过原因字段保存。每个事件类型在同一预约内至多一条。取消状态和事件原子提交，告知状态从事件推导。预约外键阻止级联删除；操作者标识支持按个人资料清理规则置空。

预约表的签到字段如下。

| 字段 | 类型及默认值 | 含义 |
| --- | --- | --- |
| check_in_code | CHAR(6)，数据库可空，无固定默认值 | 有预约归属时必有六位数字字符串，可带前导零，与 `user_id` 联合唯一。同一创建编号重试沿用原码。顾客注销时与 `user_id`、`request_id` 一起清空。 |
| check_in_failed_count | INT，必填，默认 0 | 同一预约连续错码次数，范围 0–5。 |
| check_in_locked_until | DATETIME(6)，可空，默认 NULL | 冷却截止 UTC 时刻。成功核验或冷却到期后清理。 |

快捷查码在 `users` 保存服务端计数，不和密码失败或单预约签到冷却共用字段。

| 字段 | 类型及默认值 | 含义 |
| --- | --- | --- |
| check_in_lookup_window_started_at | DATETIME(6)，可空，默认 NULL | 当前查码窗口的 UTC 开始时刻。 |
| check_in_lookup_request_count | INT，必填，默认 0 | 当前窗口内已计入的查码请求数，上限 20。 |

`appointments` 使用 `ix_appointment_check_in_lookup (check_in_code, status, end_at)` 查询仍可签到的候选。此索引允许不同顾客的签到码相同。统一入口补齐以上两列及索引，既有预约和签到码照常使用。

v0.7.3 旧库通过统一入口保留数据升级。预约规则增量补齐规则字段、限制与暂停接单表，并扩展预约状态和事件约束。

### v0.8 规则和事件字段

| 位置 | 字段、类型和含义 |
| --- | --- |
| `store_profile` | 五项非空整数，默认 `late_cancel_threshold_minutes=120`、`booking_violation_window_days=30`、`booking_violation_count_threshold=2`、`booking_restriction_days=7`、`max_reschedules=1`。保存省略项沿用旧值。 |
| `users.booking_violation_reset_at` | UTC DATETIME(6)，可空。管理员重置后，计次只读取严格晚于此时刻且仍在滚动窗口内的事件。 |
| `customer_cancelled` | `is_late_cancel` 为布尔值，四项整数快照为 `late_cancel_threshold_minutes_snapshot`、`booking_violation_window_days_snapshot`、`booking_violation_count_threshold_snapshot`、`booking_restriction_days_snapshot`。原因复用 `reason_text`。 |
| `rescheduled` | `previous_start_at`、`new_start_at` 为 UTC DATETIME；`reschedule_request_id` 为 VARCHAR(36)。三项在改约事件必填。原创建请求用 `previous_start_at` 辨认。 |
| `no_show_marked`、`no_show_corrected` | 爽约事件保留。更正事件另存 `corrected_status`（`completed` 或 `cancelled`）及 `reason_text`。更正为取消不生成顾客临期取消事件。 |

专用事件字段在其他事件中为空。原 `appointment_id + event_type` 保证一次改约和同一更正各只落一条历史。

### booking_restriction

一行记录一次已触发的限制。保留后续更正需要的实际统计起点，规则改变不追改原限制。

| 字段 | 类型和含义 |
| --- | --- |
| `id`、`user_id`、`source_event_id` | 非空 INT，分别为限制编号、顾客外键、触发事件外键；事件外键唯一。 |
| `source_type` | 非空 VARCHAR(16)，`late_cancel` 临期取消或 `no_show` 爽约。 |
| `starts_at`、`expires_at`、`violation_window_start_at` | 非空 UTC DATETIME(6)。限制起效、自然到期及触发时的统计范围下界。 |
| `booking_violation_count_threshold_snapshot` | 非空 INT，触发时的次数门槛。 |
| `released_at`、`released_by_user_id`、`release_reason` | 可空，分别为 UTC DATETIME(6)、执行账号的 INT 外键、VARCHAR(500)。管理员或运营可提前解除，管理员重置时若存在有效限制也写入解除信息。执行账号被删除时外键置空。 |

当前有效条件为未解除且 `starts_at <= now < expires_at`。所有生成、解除、重置都持门店锁。历史条目可以保留，账号同时仅生成一条有效限制。

### store_closure

一行保存一段指定暂停。后续新增占用检查服务及缓冲是否与任意有效暂停重叠。

| 字段 | 类型和含义 |
| --- | --- |
| `id` | INT，主键自增。 |
| `closure_mode` | 非空 VARCHAR(16)，`duration`、`today` 或 `custom`。 |
| `start_at`、`end_at`、`created_at` | 非空 UTC DATETIME(6)，实际起止与创建时间。 |
| `created_by_user_id`、`request_id` | 可空 INT 操作者外键、非空 VARCHAR(36) 请求编号，组合唯一。 |
| `revoked_at`、`revoked_by_user_id` | 可空 UTC DATETIME(6) 与操作者 INT 外键，未撤销时为空。 |

### 注销的保留字段与旧库升级

| 表 | 变化 |
| --- | --- |
| retained_booking_restriction | 新表。wechat_identity_hmac 为 BINARY(32) 主键，保存 AppID 和 OpenID 的带密钥 SHA-256 摘要；expires_at 为 DATETIME(6) UTC，非空，按到期时间索引。没有账号或预约外键。 |
| appointments | user_id、check_in_code、request_id 在有归属时必须有值，注销后一起置 NULL。电话、备注、冷却一并清理。 |
| appointment_event | 允许保留原改约时间但清空改约请求号；清理自由文本。已有必须有原因的事件只保存通用「账号已注销，原说明已清理。」 |
| media_asset | uploaded_by_user_id 注销后可为 NULL。media_usage 的顾客头像关联直接删除。 |

已有 v0.8 库备份后执行统一入口。脚本扩展预约和改约校验、放宽相关字段的可空性，并创建注销保留限制表。升级本身保留既有预约、签到码、改约和上传者数据。参见[初始化与升级](#当前结构初始化与升级)。

## 当前首发图片结构

图片路径不直接加到users、store_profile或service_item中。media_asset登记文件，media_usage关联实际业务；短期URL、图片二进制和访问凭据不写进这些表。

| media_asset字段 | 实际类型/可空 | 含义 |
| --- | --- | --- |
| id | INTEGER，主键 | 文件编号，对应请求中的media_id |
| bucket_name | VARCHAR(63)，必填 | 对象所在Bucket；更换配置不改变旧记录 |
| object_key | VARCHAR(255)，必填 | 对象Key；与Bucket组合唯一 |
| uploaded_by_user_id | INTEGER，可空外键 | 保存已核验的上传账号，注销清理时解绑 |
| upload_purpose | VARCHAR(32)，必填 | avatar/store_logo/store_gallery/service_cover/service_detail；CHECK限定 |
| mime_type | VARCHAR(32)，必填 | 图片实际格式，非客户端文件后缀声明 |
| byte_size | INTEGER，必填且大于0 | 规范化后真正上传的字节数 |
| width_px/height_px | INTEGER，必填且大于0 | 规范化后的像素宽高 |
| file_status | VARCHAR(16)，必填 | uploading登记待上传；ready可引用；deleting禁止新引用；deleted外部删除已成功 |
| created_at | DATETIME，必填UTC | 登记时间，由应用提供 |
| unreferenced_since | DATETIME，可空UTC | 未使用或解绑候选起点；有引用时通常为NULL，最终清理仍重查引用 |
| cleanup_reason_code | VARCHAR(32)，可空 | 安全错误码/类别，不记录厂商原异常、密钥或签名URL |

索引ix_media_cleanup覆盖status、unreferenced_at和id。状态和图片属性由应用明确写入；不因时间过去自动变更状态。deleted记录当前保留，不在本轮物理删除登记行。

| media_usage字段 | 实际类型/可空 | 含义 |
| --- | --- | --- |
| id | INTEGER，主键 | 一处使用的编号 |
| media_id | INTEGER，必填外键 | 引用media_asset，RESTRICT |
| user_id/store_id/service_id | INTEGER，可空外键 | 三个归属恰好一个非空，各自RESTRICT |
| usage_location | VARCHAR(32)，必填 | 用户avatar；门店logo/exterior/environment/certificate/poster；项目cover/detail/service_poster |
| group_sort_order | INTEGER，必填且非负 | 分区内顺序；avatar/logo/cover/service_poster固定0 |
| caption | VARCHAR(255)，必填 | 图片说明，应用默认空字符串 |
| is_visible | BOOL，必填 | 当前使用位置的展示开关，默认true |

数据库CHECK约束要求kind与归属匹配、单图position=0；三个(owner, usage_location, group_sort_order)唯一键分别约束用户、门店和项目，media_id另建引用查询索引。上传权限、文件用途和归属合法性由业务层核验，外键不能替代鉴权。

unreferenced_since是清理候选提示，不能据此直接删除文件；同文件可有多处合法引用，删除时必须核实全部引用。引用变更、文件锁与删除事务协议只维护在[图片详细设计](system-architecture-design.md#锁与绑定删除协议)。

### 项目海报约束升级

项目海报使用已有的 `media_usage` 表和 `service_id`，位置为 `service_poster`，排序固定为 0。原有联合唯一键保证同一项目至多一张海报。项目表无需添加海报列。上传文件继续登记为 `service_detail`。

统一入口识别已有的图片用途和排序约束。缺少海报支持时更新这两项规则，原图片与关联记录保留。

## 当前结构初始化与升级

[sql/init.sql](../../apps/backend/sql/init.sql)是长期维护的唯一数据库结构入口。用 MySQL 8.0 的 `mysql` 客户端选中单门店专用库后执行。实验验证版本为 8.0.26。首次部署后仍按[启动教程](../../启动教程.md)初始化门店及首个管理员。

- **空库**一次创建当前十一张业务表，返回 `initialized`。
- **支持的旧库**从 v0.7.3 的建表结构起，按实际缺项添加表、列及索引，并更新已知旧约束，返回 `upgraded`。部分升级的库也可续跑，已有字段值保持原样。
- **已是当前结构**返回 `up_to_date`，`tables_created` 和 `changes_applied` 都为 0。前者显示新建的业务表数，后者显示额外应用的改表操作数。

脚本通过 MySQL 系统表读取实际结构。建表段负责最新全量结构，升级段保存保留数据所需的已确认差异。脚本使用此次运行的存储过程组织条件逻辑，正常完成后清理该过程。常规服务启动和重启继续使用原有就绪检查。

正式升级前停写、备份并核对当前库名。选错库、低于已支持结构或遇到升级项定义冲突时，脚本报错并停止；先处理错误再重新执行。MySQL 的结构变更有隐式提交，中途失败时已成功的步骤可能保留，下次执行会跳过已完成项。详见[MySQL 隐式提交](https://dev.mysql.com/doc/refman/8.0/en/implicit-commit.html)。

后续变更先写 `init.sql` 的最新建表段、旧库升级段和必要的数据回填，再同步 ORM 模型和相关文档。在隔离 MySQL 用空库、带数据的旧库和已经合规的库分别执行，核对目标结构和原业务数据。执行失败或结果不符时修正同一份脚本复跑。验证通过后的版本随相关变更提交推送，服务器拉取该版本后执行同一文件。CI 在临时 MySQL 中运行[自动升级检查](../../apps/backend/tests/mysql/check_schema.py)，用固定历史版本和虚构样本核对新增列、索引、重跑结果及旧预约保留。

### 新字段如何回填

- **旧记录确实共用一个初始值**时，用有业务含义的默认值直接新增非空列。例如分类排序统一从 `100` 开始，可用 `NOT NULL DEFAULT 100`。若初始值只适用于历史数据，后续的新记录就按业务规则显式提供值。
- **每条历史记录有自己的值**时，先加可空列，让新写入填好该字段，再按历史数据回填缺值。比如从预约起止时间算当时的服务时长。只回填尚无值的行，确认完整、正确后再加 `NOT NULL`，让中途中断后可以安全续跑。
- **历史值确实未知**时保留 `NULL`。例如旧预约没有保存当时的电话，使用当前账号的号码会改变历史含义。新预约可在业务入口要求填写。
- **拆表、改类型或收紧约束**时，在升级段写清数据转换和核验步骤。先保存并核验数据和关联，再切换结构。删列、删表或无法无损转换的情形单独明确如何处理，必要时分版本实施。

## 怎么阅读这份设计

当前开发先看上方实际模型和对应源码；下方原完整参考供后续按需讨论，不能直接当作当前SQL执行或未来全部获准。业务以PRD为准，界面布局以UI基线为准，协议以接口文档为准。

一套部署只服务一家门店，不建联系人表，不设置多租户、跨店查询或床位分配。以下28张表曾用于完整目标推演，不意味着当前必须创建；科普、统计、评价等后置模块仍须另审。

## 原完整设计参考（28表，非当前建表清单）

以下保留原字段讲解和推演流程，未实现的拆表、版本、库存/日期锁和其他技术默认值不覆盖上方当前模型。参考中的字段类型和示例须在对应功能审核时再对齐，不默认采用完整参考的所有列。

## 字段和数据库术语入门

### 主键、外键、唯一约束和索引

| 名称 | 白话解释 | 本项目例子 |
| --- | --- | --- |
| 表 table | 同类对象放在一起的清单。 | 服务项目表service_item。 |
| 行 row | 清单里的一个对象。 | id=1的肩背舒缓项目。 |
| 字段 column | 一个对象的一项资料。 | name、price_cent。 |
| 主键 primary key | 唯一找到一行的编号，不能为空、不能重复。 | service_item.id。 |
| 自增 auto increment | 新增时数据库生成递增编号；不是“总共多少行”，删除/回滚后可能有空号。 | 新项目得到id=2。 |
| 外键 foreign key | 某字段引用另一张表的一行，防止引用不存在的编号。 | appointment.service_id指向service_item.id。 |
| 唯一约束 unique | 不允许某个值或一组值重复。 | 服务code不能重复；同一用户同一次提交不能生成两个结果。 |
| 复合主键/唯一 | 用两个或多个字段一起确定唯一性。 | service_staff中同一项目与同一人员只能关联一次。 |
| 索引 index | 为常见查找建立快速目录，不会自己执行业务规则。 | 按用户和预约开始时间查“我的预约”。 |
| NULL | 目前没有值；不等于0、空字符串或false。 | 用户尚未关联号码时booking_phone=NULL。 |
| 默认值 default | 没有指定值时采用的初始值，不意味着用户不能改。 | reschedule_count从0开始。 |
| 事务 transaction | 一组数据库修改一起成功或一起回滚。 | 改约失败时原时间不变，不留半改的预约。 |
| 快照 snapshot | 把当时的信息复制保存，避免后来修改影响旧记录。 | 预约时保存当时99元，不因项目涨价变成109元。 |
| 幂等 idempotency | 同一次操作重复请求，仍只有一个业务结果。 | 网络重试不生成第二笔预约。 |

普通外键只确认“这一行存在”，不会自动确认“这个文章版本属于这篇文章”或“这个人有权操作”。后端仍要检查对象关系和权限。外键并不等于删除父表就删除所有子表，删除策略必须单独选择。参见[MySQL外键约束](https://dev.mysql.com/doc/refman/8.4/en/constraint-foreign-key.html)。

### 常用字段类型

| 类型 | 用来存什么 | 为什么在这里用它 |
| --- | --- | --- |
| BIGINT | 较大范围的整数。 | 内部编号、文件字节数。API把ID输出成字符串，避免前端大整数精度问题。 |
| INT | 普通整数。 | 价格分数、分钟数、计数、版本号。 |
| TINYINT | 范围较小的整数。 | 星期1—7；不能只凭类型就保证数值合法，仍需范围校验。 |
| BOOLEAN | true/false两个业务值。 | 是否上架、是否允许回访；数据库实现时明确限制为0/1。 |
| VARCHAR(n) | 最大n个字符的可变长度文字。 | 名称、手机号、状态。手机号是联系方式，不能用整数存。 |
| TEXT、MEDIUMTEXT | 较长文字；MEDIUMTEXT可容纳更长正文。 | 介绍与文章HTML，不拿它存图片二进制。 |
| DECIMAL(10,7) | 精确小数，总计最多10位数字、小数7位。 | 地图经纬度；范围另外校验。 |
| DATE | 年月日，没有时分秒。 | 门店本地营业日，例如2026-10-10。 |
| TIME | 时分秒，在本项目中表示每天的钟点。 | 开门07:30、关门21:30，不是某次预约的完整日期。 |
| DATETIME(6) | 完整日期时间，可带6位小数秒。 | 创建、服务、取消时间；应用约定写UTC，类型本身不保存时区标签。 |
| JSON | 有明确结构的对象或数组。 | 门店快照、标签列表。不能把所有配置都塞成一团JSON。 |
| BINARY(32) | 固定32字节的数据。 | SHA-256/HMAC结果；与图片二进制无关。 |

这里只列项目用法，MySQL类型细节可查[数据类型文档](https://dev.mysql.com/doc/refman/8.4/en/data-types.html)。DATE/TIME/DATETIME的区别可查[日期时间类型](https://dev.mysql.com/doc/refman/8.4/en/date-and-time-types.html)。

### 通用字段和命名

多数业务表都有id、created_at、updated_at；需要防止两人同时覆盖编辑时再加version。下方逐表列明，不默认所有表都具备这些列。

- id是当前数据库内部编号；code是可迁移的稳定业务标识。另一台服务器的同一项目可能id不同，但code保持一致。
- created_at是首次创建时间，updated_at是最后修改时间。uploaded_at、occurred_at等专门表示特定事件时间，不必再重复一个同含义的时间列。
- version是行编辑版本，初始1。两人都读取版本1，第一人修改成2后，第二人不能再按版本1直接覆盖，必须刷新。
- _id表示关联编号；_at表示一个具体时间点；_minutes表示分钟数；_cent表示人民币“分”；_snapshot表示历史副本。
- sort_order只控制显示顺序，不参与容量计算。建议小的排前面，相同时用id兜底排序。
- 布尔开关不是权限：booking_enabled允许用户预约这个项目，但仍需后端鉴权和容量校验。

“必填”表示数据库不能缺值，不一定要用户手填。id由数据库生成，手机号从账号读取，price_cent_snapshot由服务端复制。下方“默认值”是实现建议：复杂JSON及事件时间由应用填写，SQLAlchemy默认和数据库默认在迁移时具体落实。

“条件必填”表示数据库可以为空，但特定业务状态必须有值。例如允许预约的养生项目必须有时长；预约创建必须有联系电话，注销匿名化后号码才允许为空。状态以VARCHAR保存稳定英文值并在后端枚举校验，中文名称仅负责页面展示。

### 时间、金额与公开范围

首个实例每天07:30—21:30连续营业；服务后15分钟缓冲，线上最多同时两个项目。开门/关门和临时暂停来自配置，不写死在通用代码。

具体事件时间按UTC写DATETIME(6)，门店时区设Asia/Shanghai。顾客看到2026-10-10 08:30，数据库按约定保存2026-10-10 00:30；日期锁local_date仍是门店当天日期。DATETIME不会自动替你做这次转换，后端必须处理。

金额统一存整数分：99元保存9900，19.9元保存1990，显示时除以100。MVP没有支付表，“价格”不等于“已经付款”。

用户身份、会话和电话号码不能出现在公开接口。公开页面只读取允许公示的信息与图片；个人预约按user_id检查归属，不按电话判断用户。

## 表总览

| 模块 | 表名 | 一行代表什么 |
| --- | --- | --- |
| 门店配置 | store_profile | 当前部署的门店资料，全库一行。 |
| 门店配置 | opening_period | 某个星期几的一段营业时间。 |
| 门店配置 | booking_rule | 当前门店的一套预约规则，全库一行。 |
| 门店配置 | store_closure | 一次有起止时间的暂停或停业控制。 |
| 门店配置 | legal_document | 某类协议的一个文本版本。 |
| 服务项目与人员 | service_category | 一个服务分类。 |
| 服务项目与人员 | service_item | 一个实际展示或可预约的服务项目。 |
| 服务项目与人员 | staff | 一位服务人员的公开资料。 |
| 服务项目与人员 | service_staff | 一组“项目可由此人员服务”的关联。 |
| 账号和会话 | app_user | 一个微信/隔离开发内部账号。 |
| 账号和会话 | admin_account | 一个独立后台密码账号。 |
| 账号和会话 | auth_session | 一次登录产生的有效期会话。 |
| 账号和会话 | account_action_proof | 一次敏感操作前的短期身份确认。 |
| 预约与限制 | appointment | 一笔预约的当前状态和历史快照。 |
| 预约与限制 | appointment_date_lock | 一个营业日的数据库协调记录。 |
| 预约与限制 | appointment_event | 一笔预约的一次有效变化。 |
| 预约与限制 | booking_restriction | 一个有期限的线上预约限制来源。 |
| 预约与限制 | idempotency_record | 一个用户某次提交的已成功结果。 |
| 图片与科普 | media_asset | 一个图片文件的元信息，不含图片二进制。 |
| 图片与科普 | media_usage | 一张图片在某业务对象的一处引用。 |
| 图片与科普 | article_category | 一个科普内容分类。 |
| 图片与科普 | article | 一篇文章的长期身份与发布指针。 |
| 图片与科普 | article_version | 一篇文章的一版正文与审核状态。 |
| 运营记录 | feedback | 顾客一次文字意见及可选回访许可。 |
| 运营记录 | audit_log | 一次关键操作的脱敏审计记录。 |
| 运营记录 | scheduler_run | 一项定时任务的一次批次运行。 |
| 轻量统计 | daily_activity | 某访客/账号某天出现过的去重记录。 |
| 轻量统计 | content_daily_view | 某访客某天看过某项内容的去重记录。 |

这些表不是28个独立服务，它们仍属于同一个FastAPI应用、同一个MySQL库。表拆开是为了分清数据责任，不引入微服务或多租户。

### 关系怎么串起来

```text
app_user（一位顾客）
├─ appointment（他的多笔预约）
│  ├─ service_item（预约项目）
│  ├─ staff（服务人员）
│  └─ appointment_event（每笔预约的多条变化）
├─ auth_session（多次登录的会话）
├─ feedback（多次意见反馈）
└─ booking_restriction（零个或多个限制来源）

service_category ──< service_item ──< service_staff >── staff
article_category ──< article_version >── article
media_asset ──< media_usage（门店、项目、人员、稿件的图片位置）
```

`──<`表示左边一个对象可以对应右边多行。article会通过两个版本指针选择编辑版与公开版，这个关系后面单独说明。

## 门店配置表

保存门店卡片、营业时间、预约规则、临时控制和协议。

### store_profile 门店资料表

一行就是当前部署门店的资料卡。整个实例固定只有id=1一行；它不是多门店列表。首页、门店详情、电话、地图和分享默认图从这里取数据。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；固定为1 | 当前单门店唯一配置行，不自增创建多门店。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| code | VARCHAR(64) | 必填、唯一 | 稳定配置标识，例如store-main；换服务器导入配置时用它关联图片。 |
| name | VARCHAR(100) | 必填 | 门店名称，例如若瑶安康堂。 |
| tagline | VARCHAR(200) | 可空 | 简短定位，例如非医疗养生保健；首页标题区使用。 |
| introduction_html | MEDIUMTEXT | 可空 | 关于门店的介绍，存经过后端清洗的HTML，不存执行脚本。 |
| province | VARCHAR(50) | 可空 | 省份，例如示例省；开发期可先配置已知地区。 |
| city | VARCHAR(50) | 可空 | 城市，例如示例市。 |
| district | VARCHAR(100) | 可空 | 镇/街道或地区，例如示例镇。 |
| address | VARCHAR(255) | 可空 | 详细地址；未知时为空，不编造门牌号。 |
| phone | VARCHAR(32) | 可空 | 公开门店电话，不是顾客的预约号码。 |
| wechat_contact | VARCHAR(100) | 可空 | 公开门店微信联系方式，页面提供复制。 |
| latitude | DECIMAL(10,7) | 可空 | 纬度，必须和longitude一起配置，缺失时关闭地图导航。 |
| longitude | DECIMAL(10,7) | 可空 | 经度，与latitude配对；经纬度和地图坐标系统必须匹配。 |
| timezone | VARCHAR(64) | 必填；初始Asia/Shanghai | 把UTC时间换成门店本地时间。有预约后不得随意改变，否则营业日含义会变化。 |
| health_certificate_held | BOOLEAN | 必填；初始按实际情况 | 是否已持有健康证明；true不代表公开了证件照片。 |
| default_share_media_id | BIGINT | 可空；外键→media_asset.id | 文章未单独配置分享图时使用此媒体。必须允许公开。 |
| show_service_statistics | BOOLEAN | 必填；默认false | 是否公开显示项目预约量/完成量，开发期可隐藏。 |
| nonmedical_notice | TEXT | 必填 | 非医疗说明文案，由门店配置，不作疾病治疗承诺。 |
| booking_notice | TEXT | 可空 | 到店线下付款等页面提示。 |

**读写与约束：** 管理员维护；公开API只返回公示字段。地址、电话修改影响新页面和新预约，旧预约仍读store_snapshot。外观、环境、资质和海报通过media_usage分组管理，不把一串图片URL塞进这里。

### opening_period 每周营业时间表

一行代表某个星期几的一个营业区间。当前每天只有一段07:30—21:30，周一到周日共7行，设置页面只需开门和关门时间。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| weekday | TINYINT | 必填 | 1=周一，7=周日，决定哪一天使用这段营业时间。 |
| start_time | TIME | 必填 | 开门钟点，当前07:30:00；不包含日期或时区。 |
| end_time | TIME | 必填 | 关门钟点，当前21:30:00；包括服务与缓冲的结束上限。 |
| sort_order | INT | 必填；默认0 | 同日多段时的显示顺序；当前只有一段，无须复杂设置。 |

**读写与约束：** 唯一(weekday,start_time,end_time)防止完全重复。start_time必须早于end_time，不跨午夜。结构保留未来多段能力，但当前不设置固定午休/晚饭禁约。整周修改在同一事务替换，不能只更新半套；按booking_rule协调锁增加配置版本。

### booking_rule 预约规则表

一行存门店的预约规则，固定id=1。它不是某一个项目的时间表；服务时长放在service_item，通用限制放这里。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；固定为1 | 当前单门店唯一配置行，不自增创建多门店。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| advance_days | INT | 必填；默认3 | 从今天至+3自然日，共4日可以预约。 |
| slot_step_minutes | INT | 必填；默认15 | 候选开始时间每15分钟生成一次，例如07:30、07:45。 |
| online_capacity | INT | 必填；默认2 | 线上容量配置值，初始默认2，不分配具体床号；调低后保留旧约，新增不能继续增加超限占用。 |
| buffer_minutes | INT | 必填；默认15 | 每次实际服务结束后再占用15分钟，用于收尾和弹性。 |
| max_reschedules | INT | 必填；默认1 | 同一笔预约最多成功改约一次，不计失败尝试。 |
| late_cancel_minutes | INT | 必填；默认120 | 已确认预约距离开始不足120分钟取消算临期，恰好120分钟不算。 |
| late_cancel_window_days | INT | 必填；默认30 | 滚动统计近30天临期取消，不是每月1号清零。 |
| late_cancel_threshold | INT | 必填；默认2 | 窗口内达到2次触发线上预约限制。 |
| restriction_days | INT | 必填；默认7 | 临期阈值或人工确认爽约后限制线上预约的天数。 |
| configuration_version | INT | 必填；默认1 | 影响预约的任一配置变化时增加，供前端发现旧价格/时段和后端协调锁使用。 |

**读写与约束：** configuration_version与行version不同：前者跟踪整套预约相关配置，后者只保护本行编辑。修改营业时段、项目预约参数、人员关系、临时关闭时都增加configuration_version并统一加锁。规则有范围校验，不能把容量设为负数。

### store_closure 临时暂停或停业表

一行是一次明确的暂停区间，例如今天12:10—12:40吃饭。它叠加在正常营业时间上，不会改掉每天07:30—21:30的设置。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| start_at | DATETIME(6) | 必填；UTC | 这次控制开始时间，例如某日12:10的UTC对应值。 |
| end_at | DATETIME(6) | 必填；UTC | 这次控制结束时间，例如某日12:40。 |
| kind | VARCHAR(32) | 必填 | BOOKING_PAUSE只停新线上预约；CLOSED表示停业。 |
| reason | VARCHAR(500) | 可空 | 运营原因，如临时有事；私人的自由文本不直接给公开页面。 |
| active | BOOLEAN | 必填；默认true | false表示人工撤销，不等于到期删除。 |
| created_by_user_id | BIGINT | 可空；外键→app_user.id | 从小程序操作时记录运营微信账号。 |
| created_by_admin_id | BIGINT | 可空；外键→admin_account.id | 从独立后台操作时记录后台账号。 |

**读写与约束：** 创建人二选一，不能都填。有效控制同时检查active和时间。暂停15/30/60分钟、今日停接单最终都转成start_at/end_at；撤销一个控制不撤销其他控制。索引(active,start_at,end_at)。已有预约不自动取消，先显示受影响提醒，由门店联系顾客。

### legal_document 协议和隐私文本表

此处为历史数据模型参考。首发协议、隐私政策和注销说明随前端静态页面交付，当前数据库不建该表。

一行是某一种协议的一个版本。保留旧版是为了知道当时展示/确认的是哪份说明，不是把全部规则写死在小程序里。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| kind | VARCHAR(32) | 必填 | USER_AGREEMENT用户协议、PRIVACY_POLICY隐私政策、ACCOUNT_CLOSURE注销说明。 |
| revision | VARCHAR(32) | 必填 | 对用户可见的文本版本，如2026-10-v1；不同于行编辑version。 |
| title | VARCHAR(100) | 必填 | 页面标题，例如隐私政策。 |
| body_html | MEDIUMTEXT | 必填 | 经过清洗的正文，包括实际个人信息处理和限制保留说明。 |
| published | BOOLEAN | 必填；默认false | 该版本是否为当前公开版本；每类同时只能有一个。 |
| published_at | DATETIME(6) | 可空；UTC | 首次或本次公开该版本的时间，草稿为空。 |

**读写与约束：** 唯一(kind,revision)。发布时通过配置事务关闭同类原公开版，再公开新版。app_user记录确认的revision；旧版本不是普通编辑直接覆盖。上线前内容要与真正的数据处理一致。

## 服务项目与人员表

保存养生/生活项目及人员关联，不计算床位和设备类别。

### service_category 服务分类表

一行是一类服务，例如养生服务中的舒缓养护。分类是帮助顾客找项目，不是资源容量类别。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| code | VARCHAR(64) | 必填、唯一 | 稳定分类标识，例如wellness-relax，不依赖显示中文名称。 |
| name | VARCHAR(100) | 必填 | 分类显示名。 |
| business_type | VARCHAR(32) | 必填 | wellness养生服务或life_service生活价目；不用名称猜分类。 |
| sort_order | INT | 必填；默认100 | 分类显示顺序，范围 0–2147483647。 |
| active | BOOLEAN | 必填；默认true | 是否启用；关掉不删除历史项目关联。 |

**读写与约束：** 项目category_id指向这里，分类与项目business_type要一致，避免生活服务误开放预约。

### service_item 服务项目表

一行是一个实际售卖/展示的项目，例如肩背舒缓。详情、价格、时长和是否能预约均由这里配置，是最先需要看懂的核心表之一。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| code | VARCHAR(64) | 必填、唯一 | 项目稳定标识，例如shoulder-back-relax，配置迁移时按它关联。 |
| category_id | BIGINT | 必填；外键→service_category.id | 属于哪一个分类。 |
| business_type | VARCHAR(32) | 必填 | wellness可配置预约，life_service只展示价目。 |
| name | VARCHAR(100) | 必填 | 项目名称，例如肩背舒缓；正式上线前与妈妈确认。 |
| summary | VARCHAR(255) | 可空 | 列表用的简短说明，不放整个长详情。 |
| price_cent | INT | 必填；非负 | 标价，99元为9900；没有在线支付含义。 |
| duration_minutes | INT | 条件必填 | 允许预约的养生项目必须填服务分钟数，例如45；未配置或生活价目可为空。 |
| booking_enabled | BOOLEAN | 必填；默认false | 是否允许新线上预约。生活服务必须false。 |
| published | BOOLEAN | 必填；默认false | 是否上架并公开。上架和允许预约是两个开关。 |
| sort_order | INT | 必填；默认0 | 项目在列表的顺序。 |
| recommended | BOOLEAN | 必填；默认false | 是否进入首页推荐，仍需已上架。 |
| detail_html | MEDIUMTEXT | 可空 | 清洗后的图文详情，媒体使用稳定引用，不存图片二进制。 |
| scenes_text | TEXT | 可空 | 适合的日常放松场景，不作疾病诊断/疗效承诺。 |
| precautions_text | TEXT | 可空 | 注意事项和不宜服务情况提示。 |
| review_count | INT | 必填；默认0，预留 | 未来服务评价条数，MVP不提供评价入口。 |
| rating_sum | INT | 必填；默认0，预留 | 未来评分之和；不是直接存平均分，评分尺度启用时再确定。 |
| like_count | INT | 必填；默认0，预留 | 未来项目点赞数；当前不提供操作。 |
| favorite_count | INT | 必填；默认0，预留 | 未来项目收藏数；当前不提供操作。 |

**读写与约束：** 开启预约需已上架、合法时长和可用人员。刮痧/拔罐为wellness，理发/洗头等为life_service。索引(business_type,published,sort_order)。预约量/完成量从appointment聚合，不另维护两套计数。未来每条评论需独立表和content字段，不能只在项目放一个review_content覆盖所有评论；当前不建评价表/API。

### staff 服务人员表

一行是门店的一位服务人员，当前只有妈妈一位主要人员。它保存公开介绍，不是员工考勤、设备操作或排班系统。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| code | VARCHAR(64) | 必填、唯一 | 稳定人员标识，例如main-practitioner，用于配置复用。 |
| name | VARCHAR(100) | 必填 | 展示称呼，例如示例服务人员，不使用未经确认的医师称谓。 |
| introduction | TEXT | 可空 | 人员简介。 |
| active | BOOLEAN | 必填；默认true | 是否允许参与新的预约；停用不删除旧预约的人员快照。 |
| sort_order | INT | 必填；默认0 | 人员展示顺序，当前单人意义不大。 |

**读写与约束：** 头像通过media_usage关联。一个可用人员自动选择，不展示无意义单人选择页；同时两个项目仍允许由现场协作处理，不加同人员只能一单的约束。

### service_staff 项目与人员关联表

一行表示“这位人员可以做这个项目”。同一人员可做多个项目，项目也可对应多个人员，所以需要一张连接表。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| service_id | BIGINT | 必填；外键→service_item.id | 被关联的服务项目。 |
| staff_id | BIGINT | 必填；外键→staff.id | 能够做这个项目的人员。 |

**读写与约束：** 复合主键(service_id,staff_id)，不再加自增id。同一组合不能重复。这只是资格关联，不包含班次、床位或并发限制；当前每个可预约项目连到同一位有效人员。

## 账号和会话表

保存内部账号、独立后台账号、会话和敏感操作确认。

### app_user 微信用户表

一行代表一个小程序内部账号。这个账号先由微信身份识别，预约联系电话是后来关联的资料；不同账号即便填同一个号码，也不是同一个用户。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| identity_provider | VARCHAR(16) | 必填；WECHAT或DEV | 区分真实微信用户和隔离开发演示账号；生产禁用DEV登录。 |
| wx_app_id | VARCHAR(64) | 条件必填；可空 | 属于哪个小程序。真实有效微信账号必填，注销后清空，DEV不需要。 |
| wx_open_id | VARCHAR(128) | 条件必填；可空 | 微信服务端返回的该小程序内身份，不由客户端自报；注销后清空。 |
| dev_fixture_code | VARCHAR(64) | 可空、唯一 | 演示账号标识，如demo-customer，只用于开发样例，不是生产密码。 |
| nickname | VARCHAR(50) | 可空 | 用户自选昵称，可不填；不是强制姓名/家人档案。 |
| booking_phone | VARCHAR(32) | 可空；微信新预约前必填 | 每账号一份当前预约联系电话，可由本人修改；不是账号主键，也不要求跨账号唯一。 |
| phone_source | VARCHAR(16) | 可空 | MANUAL手填或WECHAT快捷获取，区分取得方式；手填不证明号码归属。 |
| role | VARCHAR(16) | 必填；默认CUSTOMER | CUSTOMER顾客、OPERATOR运营、ADMIN管理员，由授权管理而非用户自己选择。 |
| status | VARCHAR(16) | 必填；默认ACTIVE | ACTIVE有效、DISABLED停用、CLOSED注销。账号状态与预约限制是两回事。 |
| agreement_revision | VARCHAR(32) | 真实注册条件必填 | 当时确认的用户协议版本，关联legal_document的USER_AGREEMENT版本含义。 |
| privacy_revision | VARCHAR(32) | 真实注册条件必填 | 当时确认/告知的隐私文本版本，不代表同意所有未来用途。 |

**读写与约束：** 唯一(identity_provider,wx_app_id,wx_open_id)，身份按区分大小写标识比较；真实有效微信账号不允许微信身份缺一半。2026-11-12已确认允许本人设置和修改账号联系电话：保存时锁用户行，与创建预约协调；同号重试幂等，不同号码更新账号当前值，仅影响之后新建的预约，不改已有预约的booking_phone_snapshot。本轮先手填，微信快捷填写后续迭代；不按号码合并身份或开通登录。注销清空身份与号码，旧行成为无身份墓碑，新登录创建新账号。

### admin_account 独立管理后台账号表

一行是一个后台用户名/密码账号。它与微信账号分开，避免把顾客微信登录接口变成后台密码入口。MVP后台账号使用固定ADMIN权限。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| username | VARCHAR(64) | 必填、唯一 | 后台登录名，按统一规范保存；不是顾客手机号。 |
| password_hash | VARCHAR(255) | 必填 | 密码经专门密码哈希算法处理后的结果；不存明文，也不用普通SHA-256代替密码哈希。 |
| must_change_password | BOOLEAN | 必填；初始true | 初始化/重置密码后要求首次登录改密，改完变false。 |
| status | VARCHAR(16) | 必填；初始ACTIVE | ACTIVE可用、DISABLED停用；停用撤销会话。 |
| linked_user_id | BIGINT | 可空；外键→app_user.id | 可选关联管理员自己的微信账号，不是默认把所有顾客与后台关联。 |

**读写与约束：** 创建/改密/停用由管理流程审计，防止停用最后可用管理员。关联微信账号注销时停用关联后台账号、撤销会话；未关联的其他后台管理员不受影响。密码哈希算法及参数在实现时选定，不新增短信/双因素流程。

### auth_session 登录会话表

一行代表一次登录产生的一张“有期限通行证”。同一账号手机/电脑多次登录可有多行，退出只撤销当前会话，注销撤销全部。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| app_user_id | BIGINT | 可空；外键→app_user.id | 微信/开发用户登录时的会话所有者。 |
| admin_account_id | BIGINT | 可空；外键→admin_account.id | 后台密码登录时的会话所有者，与app_user_id二选一。 |
| access_token_hash | BINARY(32) | 必填、唯一 | 客户端拿随机Bearer令牌；数据库仅存令牌哈希，用于查询与撤销，不存完整令牌。 |
| expires_at | DATETIME(6) | 必填；UTC | 会话到期时间，草案默认登录后7天，待审核且可配置。 |
| revoked_at | DATETIME(6) | 可空；UTC | 退出、停用或注销时填撤销时间；填了就立即失效。 |
| last_seen_at | DATETIME(6) | 可空；UTC | 最近使用时间，用于观察会话，不必每个请求都同步写库。 |

**读写与约束：** 两个所有者必须且只能填一个；索引(app_user_id,expires_at)、(admin_account_id,expires_at)。认证需检查未撤销、未到期以及账号当前状态/权限，不能只看token存在。MVP无刷新令牌链，过期重新登录；Redis不保存唯一认证数据。

### account_action_proof 敏感操作身份确认表

一行是一次重新确认身份后发出的短期凭据。普通登录能看预约，但注销前还要确认“现在本人确实要求注销”，所以它与登录会话分开。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| user_id | BIGINT | 必填；外键→app_user.id | 凭据属于哪个微信账号。 |
| session_id | BIGINT | 必填；外键→auth_session.id | 本次重新验证使用的会话，必须属于同一用户。 |
| purpose | VARCHAR(32) | 必填；ACCOUNT_CLOSURE | 只用于账号注销，不能拿注销凭据完成其他敏感动作。 |
| proof_hash | BINARY(32) | 必填、唯一 | 短期凭据的哈希，原始proof_token只交给客户端，不进日志。 |
| expires_at | DATETIME(6) | 必填；UTC | 默认5分钟有效期，属于待审核技术默认值。 |
| consumed_at | DATETIME(6) | 可空；UTC | 成功使用后填写，一次性消费，不能重复拿它注销另一个账号。 |

**读写与约束：** 后端用新微信code核对当前AppID/OpenID再发凭据，不能让客户端声明“已验证”。验证归属、用途、会话、有效期并在事务内标记消费；注销后清理关联凭据。

## 预约与限制表

保存预约主记录、变化历史、并发协调、防重结果与限制来源。

### appointment 预约主表

一行就是一笔预约，不是一个15分钟格子。顾客提交后立即确认，门店取消、签到或完成修改这一行；改约也修改原预约，不另造一笔申请计数。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| public_no | VARCHAR(40) | 必填、唯一 | 展示给用户/门店的预约编号，由服务端生成，不含手机号或OpenID。 |
| booked_by_user_id | BIGINT | 可空；外键→app_user.id | 谁发起预约；正常创建必须有用户，注销匿名化后置空。 |
| service_id | BIGINT | 必填；外键→service_item.id | 预约哪个项目；项目下架不删除历史关联。 |
| staff_id | BIGINT | 必填；外键→staff.id | 安排的服务人员；单人时后端自动选择。 |
| service_name_snapshot | VARCHAR(100) | 必填 | 预约时项目名称副本，项目改名不追溯改旧单。 |
| staff_name_snapshot | VARCHAR(100) | 必填 | 预约时人员称呼副本，用于旧记录展示。 |
| price_cent_snapshot | INT | 必填；非负 | 当时价格，99元为9900；不是支付金额记录。 |
| duration_minutes_snapshot | INT | 必填 | 当时实际服务时长，如45，不含缓冲。 |
| buffer_minutes_snapshot | INT | 必填 | 当时内部缓冲，如15，后续改规则不偷偷改原占位。 |
| store_snapshot | JSON | 必填 | 当时门店名称、地址及对外电话等白名单字段；不存顾客资料或密钥。 |
| booking_phone_snapshot | VARCHAR(32) | 正常创建必填；匿名化后可空 | 服务端从app_user.booking_phone复制，客户端不能单次换号码。 |
| note | VARCHAR(500) | 可空 | 到店说明，如妈妈到店、由我接电话；注销清理可识别备注。 |
| local_date | DATE | 必填 | 门店本地营业日，日期锁和当日工作台按它定位。 |
| start_at | DATETIME(6) | 必填；UTC | 实际服务开始时间。 |
| service_end_at | DATETIME(6) | 必填；UTC | 顾客看到的实际服务结束时间=start_at+服务分钟数。 |
| occupied_end_at | DATETIME(6) | 必填；UTC | 容量占位结束=service_end_at+缓冲分钟数；不作为顾客服务时长。 |
| status | VARCHAR(32) | 必填；初始PENDING | 当前业务状态，含义见后面的状态表；不能客户端任意修改。 |
| reschedule_count | TINYINT | 必填；默认0 | 成功改约次数，目前最多1；失败不增加。 |
| checked_in_at | DATETIME(6) | 可空；UTC | 运营实际执行签到的时间，未签到为空。 |
| completed_at | DATETIME(6) | 可空；UTC | 人工标记完成的时间，不必等于计划service_end_at。 |
| cancelled_at | DATETIME(6) | 可空；UTC | 真实取消操作时间，滚动窗口按这个时间算。 |
| cancel_reason_code | VARCHAR(32) | 可空 | 取消原因分类，如TIME_CONFLICT、PLAN_CHANGED、WRONG_SELECTION、OTHER。 |
| cancel_reason_text | VARCHAR(500) | 可空 | 补充原因；不直接把私人自由文本放入公开日志。 |
| is_late_cancel | BOOLEAN | 必填；默认false | 这次顾客取消是否为临期；状态仍是CANCELLED，不另造状态。 |
| late_cancel_exempted | BOOLEAN | 必填；默认false | 管理员是否豁免临期计次；不把已取消预约重新恢复。 |
| cancelled_by | VARCHAR(16) | 可空 | CUSTOMER顾客取消或STORE门店取消；门店取消不处罚顾客。 |
| rule_snapshot | JSON | 必填 | 这笔预约采用的固定规则，例如缓冲、取消阈值、配置版本。 |
| cancel_rule_snapshot | JSON | 可空 | 取消时生效的阈值、统计窗口、次数、限制天数、判定时间与结果。 |

**读写与约束：** start_at < service_end_at <= occupied_end_at。仅PENDING、CONFIRMED、IN_SERVICE按计划区间占位；不判断具体床位/设备。索引(local_date,status,start_at)、(booked_by_user_id,start_at,id)、(service_id,status)、(status,start_at)、(status,service_end_at)。预计字段由后端算，客户端只提交项目、开始时间、版本和备注。改约仅换时间，沿用原价格、服务时长及缓冲快照；已确认预约进入临期范围后关闭线上改约，阈值复用临期取消配置。原创建请求辨认依据须保留。当前实现见本文开头的预约事件字段。

### appointment_date_lock 营业日期锁表

一行对应一个营业日，例如2026-10-10，作用类似当天预约写入的“排队钥匙”。它没有床位数、剩余库存或项目列表，只让同一天的并发修改按序检查容量。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| local_date | DATE | 必填；主键 | 门店本地日期；这里用日期本身当主键，不再建id。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 这个协调记录什么时候建立，业务通常不需要显示。 |

**读写与约束：** 先确保日期行存在，再在事务内锁定。跨日改约按日期升序锁旧、新两行。取消、调度、运营状态也走同一规则；不能只有提交API加锁。日期行体积很小可保留，不在预约进行时删除。它不是预先生成每天所有时间库存。

### appointment_event 预约变化历史表

一行是某笔预约的一次变化，例如门店取消、顾客告知或后续改约。主表回答“现在怎样”，历史表回答“之前发生过什么”。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| appointment_id | BIGINT | 必填；外键→appointment.id | 这条变化属于哪笔预约。 |
| event_type | VARCHAR(32) | 必填 | 变化动作，如CREATE、CONFIRM、RESCHEDULE、CANCEL、VERIFY_NO_SHOW、EXEMPT_LATE_CANCEL。 |
| from_status | VARCHAR(32) | 可空 | 变化前状态；初次创建没有前状态。 |
| to_status | VARCHAR(32) | 必填 | 变化后状态；改约可从PENDING回到PENDING，因此还需要event_type。 |
| actor_user_id | BIGINT | 可空；外键→app_user.id | 顾客/微信运营执行时记录操作者；注销后清理归属。 |
| actor_admin_id | BIGINT | 可空；外键→admin_account.id | 后台管理员执行时的操作者。 |
| occurred_at | DATETIME(6) | 必填；UTC | 本次实际发生时间，本表用它作为事件时间。 |
| reason_code | VARCHAR(32) | 可空 | 拒绝/取消/豁免等动作的原因分类。 |
| reason_text | VARCHAR(500) | 可空 | 必要说明，受权限及注销清理规则保护。 |
| before_data | JSON | 可空 | 白名单变更前值，改约时记录原区间；不整行复制号码和备注。 |
| after_data | JSON | 必填 | 白名单变更后值，例如新时间、临期判定、version。 |
| request_id | VARCHAR(64) | 必填 | 与接口日志关联的请求编号；系统任务也生成追踪编号。 |
| appointment_version | INT | 必填 | 这次变化完成后appointment.version的值，不是本历史行独立version。 |

**读写与约束：** 唯一(appointment_id,appointment_version)，一笔有效变更只写一条历史。系统动作actor两列均空，人工动作二选一。普通业务追加不改旧事件，但个人资料删除仍需清理历史中的识别信息；运营私密备注不自动给顾客。

### booking_restriction 线上预约限制表

一行代表一个限制来源，例如某预约被人工确认爽约。一个用户可同时有多个来源；解除了其中一个，不应自动解除别的有效限制。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| user_id | BIGINT | 可空；外键→app_user.id | 正常限制属于哪个用户；注销保留记录解除用户关联。 |
| source_type | VARCHAR(32) | 必填 | NO_SHOW爽约、LATE_CANCEL临期取消、RETAINED注销后最小保留条目。 |
| source_appointment_id | BIGINT | 可空；外键→appointment.id | 是哪笔预约触发；正常来源需要，注销保留后清空。 |
| starts_at | DATETIME(6) | 正常限制必填；保留条目可空 | 本次限制开始时间，不凭一个永久布尔值限制用户。 |
| expires_at | DATETIME(6) | 必填；UTC | 限制自然结束时间，初始规则为触发后7天。 |
| released_at | DATETIME(6) | 可空；UTC | 管理员或规则更正提前解除的时间；为空不一定有效，还要检查到期。 |
| release_reason | VARCHAR(500) | 可空；人工解除必须填 | 提前解除/更正的原因，写脱敏审计；注销清理自由文本。 |
| retained_identity_hmac | BINARY(32) | 可空 | 注销后为了防止剩余限制被绕过的带密钥身份摘要；不存原OpenID/手机号。 |

**读写与约束：** 唯一(source_appointment_id,source_type)防同事件重复处罚；索引(user_id,expires_at)、(retained_identity_hmac,expires_at)。有效限制为未提前解除且在有效期内，多来源显示最晚到期时间。管理员不能靠改用户phone解除限制。注销保留只需摘要与期限等最小协调信息，不恢复来源历史，到期删除摘要；它仍是受保护数据，不称完全匿名。

### idempotency_record 重复提交防重表

一行保存“这位用户的这一次操作已经得到什么结果”。顾客点击提交后网络断了，再用同一个key重试，后端找到原结果，不再建一笔预约。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| user_id | BIGINT | 必填；外键→app_user.id | 是谁的这次请求；注销时删除记录。 |
| scope | VARCHAR(160) | 必填 | 操作范围，如appointment.create或appointment:编号:reschedule，避免不同动作混用结果。 |
| idempotency_key | VARCHAR(64) | 必填 | 前端为一次动作生成的随机标识，重试沿用，换动作重新生成。 |
| request_hash | BINARY(32) | 必填 | 规范化业务参数的SHA-256摘要；同key换时间/备注能发现不同请求。 |
| resource_type | VARCHAR(32) | 必填 | 结果关联类型，如APPOINTMENT、FEEDBACK。 |
| resource_id | BIGINT | 必填 | 已成功创建/修改的业务行编号；多类型关联由业务校验，不是假装有通用数据库外键。 |
| result_code | VARCHAR(64) | 必填 | 已提交的业务结果类型，如APPOINTMENT_CREATED，供重试响应使用。 |
| safe_result | JSON | 必填 | 可安全重放的结果，如资源编号、结果状态；不保存完整电话号码、令牌或大段备注。 |
| expires_at | DATETIME(6) | 必填；UTC | 保留防重结果的期限，清理后不承诺无限久的旧key重放。 |

**读写与约束：** 唯一(user_id,scope,idempotency_key)。防重记录与预约/反馈在同一事务提交，成功结果不能先写。重复成功重试先读原结果，再GET当前状态，不因原单已取消就重新创建。未成功回滚没有成功记录，允许同key重试。保存期限在实现中按预约生命周期和重试窗口落实，不新增永久历史承诺。

### 预约状态如何理解

| 状态值 | 展示 | 占位 | 合法下一步 |
| --- | --- | --- | --- |
| CONFIRMED | 已确认 | 是 | 签到、开始前取消/改约；开始后可补记完成，服务结束且未签到可人工标爽约。 |
| IN_SERVICE | 服务中 | 是 | 人工完成。 |
| COMPLETED | 已完成 | 否 | 普通操作结束。 |
| CANCELLED | 已取消 | 否 | 普通操作结束；管理员可豁免临期属性。 |
| NO_SHOW | 已爽约 | 否 | 管理员可更正为COMPLETED并解除来源限制。 |

“改约”“临期取消”“已结束列表”不是新状态。服务提前完成会释放计划占位；现场超时/第三床排队由门店人工处理，MVP不做动态床位调度。


### 营业时间与占位时间例子

每日07:30—21:30连续营业，不设置固定午休或晚饭禁约；中午12点不再是阻断边界。实际要休息时通过store_closure临时暂停新预约，不能自动取消已约好的服务。

45分钟项目在11:15开始：service_end_at对应本地12:00，occupied_end_at对应12:15。这一段在营业时间内，可以预约。20:30开始同项目：21:15服务结束、21:30缓冲结束，也可以预约。20:45开始则占用至21:45，超过关门时间，不生成候选。不再叠加额外30分钟弹性。

顾客页面只显示实际起止时间，内部容量按[start_at,occupied_end_at)算。“左闭右开”可理解为上一段在09:30结束，下一段09:30开始，边界不算重叠。

限制来源、取消规则的详细判定沿用原方案：临期窗口为(cancelled_at - window_days, cancelled_at]，只计顾客主动、原CONFIRMED判定为临期、未豁免的取消。每次真实临期事件若窗口计数达阈值，可创建该事件来源的限制；重复请求不新增次数。豁免后按各来源生成时的规则快照重验其当时窗口，必要时解除相关临期限制作，爽约更正只解除该预约的NO_SHOW来源。

## 图片与科普表

保存图片元信息、引用、文章分类和可审核的稿件版本。

### media_asset 媒体文件信息表

一行代表一份图片文件的元信息。图片本身在磁盘或OSS/COS，数据库这行只告诉系统“文件在哪里、是什么、能否公开、谁上传”。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| object_key | VARCHAR(512) | 必填、唯一 | 存储内相对键，例如public/services/abc.webp，不是完整域名或服务器绝对路径。 |
| storage_driver | VARCHAR(32) | 必填 | LOCAL / OSS / COS等适配器名称，文件模块据此读写，不让文章业务依赖厂商SDK。 |
| mime_type | VARCHAR(100) | 必填 | 后端识别的实际文件类型，例如image/webp，不能只信任扩展名。 |
| byte_size | BIGINT | 必填；非负 | 文件大小，单位字节，后台显示/上传上限检查使用。 |
| width | INT | 必填；正数 | 图片宽度像素，用于图片展示及像素上限校验。 |
| height | INT | 必填；正数 | 图片高度像素；与width一起描述尺寸。 |
| sha256 | BINARY(32) | 必填 | 文件内容摘要，用于上传/迁移校验，不是加密后的文件。 |
| visibility | VARCHAR(16) | 必填 | PUBLIC可以用于公开页面，PRIVATE只通过后台授权读取。 |
| status | VARCHAR(16) | 必填；READY | READY可以引用，DELETING已进入删除流程、不能再新增引用。 |
| uploaded_by_user_id | BIGINT | 可空；外键→app_user.id | 小程序运营上传者；注销时移除个人关联。 |
| uploaded_by_admin_id | BIGINT | 可空；外键→admin_account.id | 独立后台上传者，与用户上传者二选一。 |
| uploaded_at | DATETIME(6) | 必填；UTC | 上传成功/登记时间；本表用它代替同义created_at。 |

**读写与约束：** 不存图片二进制/Base64。文件上传成功才登记READY；文件清理是可失败的外部操作，删除标记与引用检查要在数据库内协调。当前首发JPEG/PNG/WebP、单图默认5MiB的已审规则及实际最小表见顶部图片结构；此处仍为原完整参考。私有资质原件不挂到公开静态目录，另上传脱敏公开图。

### media_usage 媒体使用位置表

一行记录一张图片被放在某个业务对象的某个位置。例如同一张图可用作服务封面和文章插图，对应两条引用，用于显示与防止误删文件。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| media_id | BIGINT | 必填；外键→media_asset.id | 使用哪份文件。 |
| owner_type | VARCHAR(32) | 必填 | 归属类型：store、service、staff、article_version。 |
| owner_code | VARCHAR(64) | 必填 | 对象稳定code，例如项目shoulder-back-relax或某文章版本code，不用硬编码数据库id迁移。 |
| usage_role | VARCHAR(32) | 必填 | 用途，例如EXTERIOR外观、ENVIRONMENT环境、POSTER海报、CREDENTIAL_PUBLIC公开资质、CREDENTIAL_ORIGINAL私有原件、GALLERY项目图、AVATAR人员头像、BODY正文图。 |
| position | INT | 必填；非负 | 该用途里的显示序号，多海报分别为0、1、2。 |
| caption | VARCHAR(255) | 可空 | 图片说明，如门店外观；不是图片文件名。 |
| published | BOOLEAN | 必填；默认false | 此使用位置是否允许公示；还要同时检查媒体PUBLIC及所属内容已发布。 |

**读写与约束：** 唯一(owner_type,owner_code,usage_role,position)。owner_code指多种表，因此完整归属由业务事务验证，不存在通用外键自动检查。绑定和删除锁同一媒体行；检查草稿/审核/公开全部引用，以及default_share_media_id、文章封面等直接外键，不能只查这一张表。CREDENTIAL_ORIGINAL始终非公开，不能靠published=true绕过visibility。

### article_category 科普文章分类表

一行是一类科普内容，例如日常养护。它与服务分类分开：文章和服务不必有一模一样的分类体系。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| code | VARCHAR(64) | 必填、唯一 | 分类稳定标识，例如daily-care。 |
| name | VARCHAR(100) | 必填 | 用户看到的分类名称。 |
| sort_order | INT | 必填；默认0 | 分类入口显示顺序。 |
| active | BOOLEAN | 必填；默认true | 是否启用。 |

**读写与约束：** 公开API只返回有已发布文章的有效分类，避免空分类入口。文章版本category_id引用这里，下架分类不自动删除文章历史。

### article 文章主表

一行是一篇文章的长期身份，包括分享路径和“现在公开哪一版”的指针。正文放article_version，不直接放这里，这样编辑草稿不会把未审核内容泄漏给读者。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| code | VARCHAR(64) | 必填、唯一 | 文章稳定标识，也是分享路径参数；不含用户身份、手机号或密钥。 |
| owner_user_id | BIGINT | 可空；外键→app_user.id | 文章归属的微信运营账号，正常归属与后台账号二选一，注销后可清空。 |
| owner_admin_id | BIGINT | 可空；外键→admin_account.id | 文章归属的独立后台账号，不按author_display文字判断权限。 |
| current_edit_version_id | BIGINT | 可空；外键→article_version.id | 当前工作草稿/编辑版本，正常建稿后设置；指向本文章版本。 |
| published_version_id | BIGINT | 可空；外键→article_version.id | 公开页面读取的已审核版本，首次发布前为空。 |
| status | VARCHAR(16) | 必填；UNPUBLISHED | UNPUBLISHED未发布、PUBLISHED公开、OFFLINE下架；这不是某个草稿的审核状态。 |
| first_published_at | DATETIME(6) | 可空；UTC | 这篇文章第一次公开时间，用于运营记录。 |
| last_published_at | DATETIME(6) | 可空；UTC | 最近一次发布新版本时间，反映对外内容更新时间。 |
| view_count | BIGINT | 必填；默认0 | 按约定去重累计的阅读量，不是精确自然人数。 |
| like_count | INT | 必填；默认0，预留 | 未来点赞量，MVP不提供点赞API。 |
| favorite_count | INT | 必填；默认0，预留 | 未来收藏量，MVP不提供收藏API。 |

**读写与约束：** 公开详情只认status=PUBLISHED与published_version_id，不读取current_edit_version_id。归属判断与显示作者分开。初次建表有循环外键，可先建表再添加版本指针外键；业务服务核对版本属于本文章。

### article_version 文章稿件版本表

一行是一篇文章的一版稿件。版本1已公开时，可以新增版本2草稿；读者仍读版本1，版本2审核通过才切换发布指针。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| article_id | BIGINT | 必填；外键→article.id | 本版属于哪篇文章。 |
| code | VARCHAR(64) | 必填、唯一 | 本版稳定标识，用于media_usage.owner_code；补全原稿中版本媒体引用需要的技术标识，不改变发布流程。 |
| revision | INT | 必填；从1递增 | 稿件版本序号，如第2版；区别于防止编辑覆盖的行version。 |
| category_id | BIGINT | 必填；外键→article_category.id | 本版文章归在哪个科普分类，草稿改分类不影响旧公开版。 |
| title | VARCHAR(200) | 必填 | 本版标题，公开版与草稿标题可不同。 |
| summary | VARCHAR(500) | 可空 | 列表摘要，不用把正文全部传到列表。 |
| body_html | MEDIUMTEXT | 必填 | 清洗后的富文本正文，允许安全段落/图片，不允许脚本、危险协议或事件属性。 |
| author_display | VARCHAR(100) | 必填 | 对外发布主体/作者称呼，默认可用门店；不是权限凭据。 |
| created_by_user_id | BIGINT | 可空；外键→app_user.id | 这版实际编辑者的微信账号。 |
| created_by_admin_id | BIGINT | 可空；外键→admin_account.id | 这版实际编辑者的后台账号，与上一列二选一。 |
| tags | JSON | 必填；应用默认[] | 简短字符串标签数组，例如[日常养护,季节生活]，有数量/长度限制。 |
| cover_media_id | BIGINT | 可空；外键→media_asset.id | 列表封面，发布前要求是可公开媒体。 |
| share_title | VARCHAR(200) | 可空 | 微信分享卡片标题，空时用本版title。 |
| share_media_id | BIGINT | 可空；外键→media_asset.id | 分享图，空时回退封面，再回退门店默认图。 |
| related_service_codes | JSON | 必填；应用默认[] | 相关养生项目稳定code数组，公开响应过滤已下架项目。 |
| related_article_codes | JSON | 必填；应用默认[] | 相关阅读稳定code数组，不允许泄漏草稿文章。 |
| review_status | VARCHAR(16) | 必填；DRAFT | DRAFT草稿、IN_REVIEW待审、APPROVED通过、REJECTED退回。 |
| submitted_at | DATETIME(6) | 可空；UTC | 提交审核时间，提交后本版冻结，不偷偷覆盖待审内容。 |
| reviewed_at | DATETIME(6) | 可空；UTC | 管理员作出审核决定的时间。 |
| reviewed_by_user_id | BIGINT | 可空；外键→app_user.id | 微信ADMIN审核时记录，不允许OPERATOR自行审核。 |
| reviewed_by_admin_id | BIGINT | 可空；外键→admin_account.id | 独立后台ADMIN审核时记录，与上一列二选一。 |
| review_reason | VARCHAR(500) | 可空；退回需理由 | 解释退回/审核意见，不是公开正文。 |

**读写与约束：** 唯一(article_id,revision)，另有code唯一。保存/提交/发布都清洗HTML并检查媒体公开性；正文以media_id稳定引用，响应时生成当前域名URL，不写死临时签名URL。每个版本（含草稿）都登记图片引用。运营只能提交自己稿件，管理员可审自己稿件但仍记审计；无文章评论/点赞/收藏。

## 运营记录表

保存顾客意见、操作审计和任务运行情况。

### feedback 文字意见反馈表

一行是顾客的一次意见反馈，不是聊天记录或在线问诊。允许回访才复制账号号码，不再填写一套新联系方式。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| updated_at | DATETIME(6) | 必填；写入/修改时填UTC | 最后修改本行的时间，便于后台同步及排查。 |
| version | INT | 必填；默认1 | 本行编辑版本，编辑或状态动作后递增，旧版本不能覆盖新值；独立访问计数不作为编辑动作。 |
| user_id | BIGINT | 可空；外键→app_user.id | 提交账号；正常创建必须登录，后续个人数据清理可删除记录/关联。 |
| content | VARCHAR(500) | 正常存在的记录必填 | trim后1—500字符的反馈正文，例如时间选择不方便。注销时删除该反馈正文/记录。 |
| callback_allowed | BOOLEAN | 必填；默认false | 顾客主动允许电话回访才true，不能后台替用户默认开启。 |
| callback_phone_snapshot | VARCHAR(32) | 可空；同意回访时必填 | 仅callback_allowed=true时从已绑定账号复制，否则保持NULL。 |
| status | VARCHAR(16) | 必填；PENDING | PENDING待处理、HANDLED已处理；不表示向用户发送了回复。 |
| handled_at | DATETIME(6) | 可空；UTC | 管理员标记处理的时间。 |
| handled_by_admin_id | BIGINT | 可空；外键→admin_account.id | 独立后台处理者；若是微信ADMIN则使用下面的用户列。 |
| handled_by_user_id | BIGINT | 可空；外键→app_user.id | 补齐同一ADMIN微信/后台均可处理的操作者来源；业务权限不新增。 |
| handling_note | VARCHAR(500) | 可空 | 后台处理说明，不推送用户、不生成在线会话。 |

**读写与约束：** 处理人两列二选一，正常待处理均空。允许回访但未绑定号码时提示补齐，未绑定也可提交不回访的文字反馈。MVP无图片、顾客反馈历史或在线回复接口；用户注销清理反馈自由文本和号码。

### audit_log 关键操作审计表

一行回答“谁、何时、对什么对象、做了什么、结果如何”。它用于管理排查，预约用户看到的变化历史仍取appointment_event，两者不能互相替代。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| actor_user_id | BIGINT | 可空；外键→app_user.id | 顾客/微信运营操作者；失败登录/系统动作可能没有用户。 |
| actor_admin_id | BIGINT | 可空；外键→admin_account.id | 独立后台操作者，与user来源不可同时填。 |
| action | VARCHAR(64) | 必填 | 动作名称，如BOOKING_CONFIRM、RESTRICTION_RELEASE、CONFIG_UPDATE、USER_CLOSE。 |
| resource_type | VARCHAR(32) | 必填 | 对象类别，如APPOINTMENT、SERVICE、ARTICLE、USER。 |
| resource_id | BIGINT | 可空 | 对象内部编号；跨类型归属由业务校验，失败登录可无对象。 |
| result | VARCHAR(16) | 必填 | SUCCESS / FAILURE，失败记录不能冒充成功事务提交。 |
| request_id | VARCHAR(64) | 必填 | 与请求日志串联排查，例如同一次预约操作的追踪编号。 |
| summary | JSON | 必填；白名单内容 | 必要的脱敏摘要，如状态从PENDING到CONFIRMED、版本从1到2；不原样塞请求体。 |

**读写与约束：** 索引(resource_type,resource_id,created_at)、(created_at)。不记录密码、完整token、微信code/Secret、完整手机号。业务成功审计与业务事务一起提交；失败安全事件可在回滚后单独记录。普通操作只追加，个人资料删除仍可进行受控清理。

### scheduler_run 定时任务运行记录表

一行是某任务的一次批处理运行，用于知道有没有执行、失败多少。它不是调度器本身，表里有记录也不能证明每笔预约都正确处理。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| job_name | VARCHAR(64) | 必填 | 任务名，例如advance_appointment_states、cleanup_retained_restrictions。 |
| started_at | DATETIME(6) | 必填；UTC | 此次任务开始时间；本表用它作运行创建时间。 |
| finished_at | DATETIME(6) | 可空；UTC | 结束时间，正在运行/异常中断可为空。 |
| success_count | INT | 必填；默认0 | 这次成功处理对象数量，例如失效预约3笔。 |
| failure_count | INT | 必填；默认0 | 失败处理对象数量，重试不重复处罚。 |
| status | VARCHAR(16) | 必填；RUNNING | RUNNING运行中、SUCCESS完成、PARTIAL部分失败、FAILED失败。 |
| error_code | VARCHAR(64) | 可空 | 无个人信息的异常分类；不把异常栈和原始手机号存这里。 |

**读写与约束：** 任务每分钟扫描状态到期、限制到期和清理条目，重跑依靠数据库条件保证安全。Redis锁只减少重复调度；日志帮助报警，不是唯一业务事实。

## 轻量统计表

保存按日去重的访问记录，不参与预约容量或处罚判断。

### daily_activity 每日活跃去重表

一行代表某天某账号或某匿名访客出现过。不是每次点击一行，而是同一天重复出现合并，供后台观察DAU。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| local_date | DATE | 必填 | 按门店时区算哪一天活跃。 |
| actor_kind | VARCHAR(16) | 必填 | USER登录账号或ANONYMOUS匿名客户端，两种口径分别显示。 |
| actor_hash | BINARY(32) | 必填 | 服务端根据用户编号或随机访客ID生成的带密钥摘要，配合日期去重，不使用电话/设备指纹。 |
| user_id | BIGINT | 可空；外键→app_user.id | USER记录可关联账号，ANONYMOUS为空；注销清理个人去重记录。 |
| first_seen_at | DATETIME(6) | 必填；UTC | 这天第一次出现的时间。 |
| last_seen_at | DATETIME(6) | 必填；UTC | 这天最近一次出现时间，重复访问更新它，不加第二行。 |

**读写与约束：** 唯一(local_date,actor_kind,actor_hash)。换设备/清除随机ID或匿名后登录会影响去重，因此不称精确自然人数；登录与匿名分开统计。30天明细保留为待审核建议，上线前需明确告知和清理；未具备条件可关闭匿名统计。

### content_daily_view 每天内容访问去重表

一行代表某访客某天看过某篇文章/某个服务详情。日活看“今天谁来过”，本表看“今天哪些内容被看过”，目的不同。

| 字段 | 类型 | 空值或默认值 | 含义和使用例 |
| --- | --- | --- | --- |
| id | BIGINT | 必填；自增主键 | 这一行的内部编号，数据库生成；API按字符串返回。 |
| created_at | DATETIME(6) | 必填；创建时填UTC | 首次写入这一行的时间，不是预约开始/文章发布时间。 |
| local_date | DATE | 必填 | 门店本地阅读日期。 |
| content_type | VARCHAR(16) | 必填 | ARTICLE文章或SERVICE服务详情。 |
| content_id | BIGINT | 必填 | article.id或service_item.id，类型不同不能直接建一个跨表外键，由业务校验。 |
| viewer_hash | BINARY(32) | 必填 | 访问者去重摘要，不存原始电话、OpenID或随机客户端ID。 |

**读写与约束：** 唯一(local_date,content_type,content_id,viewer_hash)。同人同内容每天最多增加一次阅读/详情访问，首次ARTICLE登记与article.view_count增加在同事务完成；换设备可再次计数，仍是近似访问量。明细清理前应保留需要的匿名日聚合，不能删掉明细后再声称能重建历史每日曲线；明细期限和聚合方案实现前确认。

## 用一笔预约串起这些表

下面都是模拟数据，金额为“分”，时间展示为门店本地时间，实际DATETIME列写UTC。

| 操作 | 读哪些数据 | 写哪些数据 | 你应该看到的结果 |
| --- | --- | --- | --- |
| 顾客微信登录 | 后端向微信交换身份，查app_user。 | 首次创建app_user，写auth_session。 | 得到内部user_id=101，尚无手机号。 |
| 首次关联号码 | 当前用户行和有效会话。 | app_user.booking_phone、phone_source。 | 号码只是账号联系资料，不变成user_id。 |
| 浏览肩背舒缓 | service_item.id=1，price_cent=9900，duration_minutes=45。 | 可登记服务详情访问。 | 显示99元、45分钟，图片来自媒体体系。 |
| 选择11:15 | opening_period、booking_rule、store_closure、已有预约。 | 预览不写预约、不扣库存。 | 显示11:15—12:00，内部占位到12:15。 |
| 提交申请 | 锁日期/用户，再读项目、号码、规则和占用区间。 | appointment、appointment_event、idempotency_record。 | 新预约确认并占用原时间区间。 |
| 门店取消 | 事务锁内核验角色、预约状态和时间。 | 预约变为已取消，同事务保存原因和告知事件。 | 顾客刷新看到取消原因。 |
| 到店签到、服务完成 | 当前预约及权限。 | IN_SERVICE，再COMPLETED；各写一次历史。 | 完成量按最终状态计算，无线上付款步骤。 |
| 网络重复提交 | 用户、scope、同一个key的防重记录。 | 已成功则不重复写业务。 | 返回原预约编号，不生成第二笔。 |

为什么项目和预约都存名称/价格？service_item是“当前菜单”，appointment里的_snapshot是“这次下单时的菜单副本”。业务引用service_id保留追踪，历史展示不能只临时联表读最新价格。

## 图片和稿件如何存储

当前首发图片已选阿里云OSS，文件不放源码目录、不存数据库二进制。此处media_asset及media_usage仍是完整参考，并非本轮已定的表结构；最小字段随图片方案审核。数据库只维护文件定位、归属和引用，Bucket/Key命名规范统一见[架构文件存储](system-architecture-design.md#文件存储)，本文件不另维护一套命名表；私有原件不得公开，公开资质图须脱敏。

本地模式迁移必须同时复制图片文件和数据库。切到OSS/COS时也要实际复制文件并校验，不是只改storage_driver就自动搬好。数据库备份不包含媒体文件。

文章本体article负责长期身份，article_version负责正文和审核。编辑草稿时不改公开指针；通过后在同一事务切换published_version_id。正文图片以稳定media_id引用，所有版本都登记引用；被草稿、待审或已发布内容使用的文件都不能直接删除。

媒体绑定/解绑和删除都锁媒体行。删除先将未引用文件设DELETING，阻止新引用，再执行存储删除；外部文件删除失败保留可重试状态，不承诺跨MySQL与OSS有一个共同数据库事务。

## 哪些字段会一起改变

| 操作 | 要一起处理的内容 |
| --- | --- |
| 创建预约 | 容量检查、主记录、初始历史、防重结果。 |
| 成功改约 | 旧/新日期锁、占用区间、快照、次数、PENDING状态、历史；失败全部回滚。 |
| 顾客临期取消 | CANCELLED、原因/时间/临期标记、规则快照、窗口计次、来源限制、历史/审计。 |
| 爽约核实/更正 | 预约真实状态、来源限制和历史/审计，不牵连其他来源。 |
| 发布新文章版本 | 审核状态、公开指针、公开时间和媒体可公示校验。 |
| 注销账号 | 会话撤销、身份清空、预约/反馈/日志副本处理、未到期限制最小保留。 |

## 注销数据处理

事务内先锁用户行、再次校验会话和身份确认凭证，并确认没有PENDING、CONFIRMED、IN_SERVICE预约。与该用户的新预约、反馈提交及限制写入统一使用用户锁，防止边注销边写入。

确认允许注销后，执行以下处理：

- 撤销全部用户会话及关联后台会话，一次性凭证失效；删除幂等结果、个人日活和内容访问去重明细，只保留非识别性聚合计数。
- 清空微信身份、昵称、手机号、开发标识，移除运营角色；旧用户行保留为无身份墓碑，历史预约booked_by_user_id置空，重新登录创建新user_id。
- 清除预约联系电话、备注、自由文本原因及事件/审计中的相关可识别信息；只保留状态、项目、金额、时间等非识别统计。不是只清用户表。
- 删除该用户反馈正文及回访号码，不在后台保留原文；保留匿名处理数量可用聚合数据。
- 清除其限制原因自由文本和来源关联。对未到期限制只保留HMAC(独立密钥,AppID+OpenID)与expires_at，注销后不保留原OpenID或电话，也不恢复旧历史。
- 删除操作记录中的该用户标识、旧会话关联，以及媒体上传者、文章归属/编辑者/审核者等个人关联；运营作者显示通用发布主体，移除其私人作者资料。对公开文稿中的人为填入个人信息，上线前需明确复核流程。

HMAC标识仍按受保护的最小数据管理，不称为完全匿名。再次登录时只匹配未到期限制，给新用户继续保留剩余限制时间；期限届满删除标识。密钥不可公开或随意轮换，否则会失去匹配能力。备份恢复后也必须重放注销/清理结果，不能把已删个人资料重新对外提供；备份保留与清理期限在上线隐私方案中明确。


## 预约事务与容量算法

### 统一加锁顺序

所有影响容量的路径——提交、改约、取消、门店状态操作、调度、爽约更正——都走同一预约服务，不能只在提交API加锁。

1. 开启独立业务事务。先对booking_rule单例取得共享锁；配置修改取得排他锁。
2. 按本地日期升序确保date_lock行存在，再SELECT ... FOR UPDATE。不能仅锁不存在的日期行来假设实现了互斥。
3. 锁相关用户行，检查其会话、账号状态、限制和手机号；多用户按ID顺序。
4. 锁预约及读取重叠占位；重新核对状态、version、项目和配置，最后取服务端当前时间判定边界。
5. 写预约、事件、限制、幂等结果和脱敏审计，全部提交或全部回滚。

先于事务读取的预约日期仅用于找到锁；锁内必须重读，日期/version已改变时回滚并按最新日期有限重试。跨日改约同时锁旧、新日期，再计算新容量时排除原预约。所有检查都在持锁后重新执行，防止第一次检查通过而等待锁时已过开始时间。

注销只锁用户再处理已结束历史，不去反向获取日期锁。提交在获得用户锁后重新验证身份，因此注销完成后等待中的旧请求不能生成新预约。反馈与用户资料写入也要锁用户并重验会话。

MySQL锁定读取必须处于事务中，FOR UPDATE用于读取并锁住当前记录，不能靠普通SELECT先计数后写入保障并发；关键容量读取不使用SKIP LOCKED。依据见[MySQL锁定读取文档](https://dev.mysql.com/doc/refman/8.4/en/innodb-locking-reads.html)。SQLAlchemy业务服务使用独立Session事务，不复用鉴权阶段已自动开启且带旧读取视图的事务，提交/异常回滚由统一边界管理，见[SQLAlchemy事务文档](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html)。

### 容量校验

候选为[start_at,occupied_end_at)，重叠条件为existing.start_at < candidate.occupied_end_at且existing.occupied_end_at > candidate.start_at。

查出重叠记录后按边界扫描或15分钟段逐段计数，确保加上候选后任意段都不超过online_capacity。不能简单用“与候选重叠的预约条数<2”：两笔已有预约即使各自与候选重叠，也可能彼此不重叠。

例如已有A占用08:00—09:00、B占用09:00—10:00，候选占用08:30—09:30：候选加A或B的峰值都是2，允许。若第三笔也占用09:00—09:30，则相应段峰值3，拒绝。相邻结束与开始相同的时间不重叠。

可选时间GET只做预览，POST必须重验。同key重试先返回原结果，不重新依据剩余容量判断原提交是否成功；新key是新动作。遇到死锁/锁等待进行有限重试，仍失败返回可重试错误，不伪造成功。

### 状态任务与取消

- 每分钟扫描PENDING，到start_at转EXPIRED；CONFIRMED未签到不自动转换状态。任务滞后不授权逾期确认或签到，操作接口仍检查当前时间。
- CONFIRMED或IN_SERVICE达到开始时间可由店家按实际情况完成；仅CONFIRMED且未签到达到原service_end_at后可人工标NO_SHOW，不额外等30分钟。复用预约锁重验，结果、来源及对应限制一起提交或回滚；终态不重复操作。容量始终按原占用区间计算。
- 取消提交时重验状态和当前时间。PENDING不计临期；CONFIRMED在开始前且剩余不足120分钟才计临期；恰好120分钟为正常。开始后禁止顾客在线取消。
- 窗口计数及创建限制锁同一用户，避免同用户两笔并发取消漏计；管理员豁免/解除同样串行处理。
- 改约最多一次成功，原子更新时间并保持已确认；新时间失败时旧占位完整保留。


## 统计口径与预留字段

预约申请量从成功创建的appointment统计，改约/重试不多算一笔。完成量按最终COMPLETED统计，取消不计入完成；爽约更正为完成后自然体现。

文章阅读按同一访客、同一文章、同一门店本地日最多一次，新增去重记录和view_count增加在一个事务里完成。日活登录与匿名分别去重，它们都不是预约容量事实。

review_count、rating_sum、like_count、favorite_count只预留位置；不等于已经支持评论、点赞或收藏。未来服务评价要独立存多条内容及用户关系，文章不提供评论。

## 尚待审核的技术细节

| 项目 | 当前草案 | 为什么单独标注 |
| --- | --- | --- |
| 会话与身份凭据期限 | 登录态7天，注销确认凭据5分钟。 | 是工程默认值，不是你已经确认的营业规则。 |
| 改约使用的快照 | 已确认沿用原价格、服务时长及缓冲，只换时间。 | 规则已同步PRD，实际接口按原预约时长及缓冲计算，不重新推导价格或时长。 |
| 统计明细期限 | 日活建议30天，访问明细清理与历史聚合一起落实。 | 隐私告知、保留期限和趋势显示范围需对齐。 |
| 上传上限 | 图片默认10MB，实际格式与像素上限另校验。 | 上线可按服务器资源调整。 |
| 补齐的技术字段 | article_version.code、feedback.handled_by_user_id，以及具体长度/默认值/索引。 | 解释原有媒体稳定引用和微信ADMIN处理所需的记录，不新增用户入口。 |
| 实现方式 | 已按用户确认使用aiomysql、SQLAlchemy AsyncSession与异步数据库调用链。 | 每个请求独立会话，不在事件循环直接调用同步数据库驱动；具体吞吐量仍需实测。 |

数据库用InnoDB、utf8mb4。业务引用有真实外键时建立外键，多类型引用需明确应用校验；唯一/范围/二选一约束在SQL和模型中落实。建表使用初始化SQL，旧库变更保留单独的更新SQL，并同步SQLAlchemy映射；数据库工具可用于执行已审核的SQL，不在生产库随意试改。

## SQL初始化、模拟数据和实施顺序

按当前功能编写初始化SQL并同步模型，不提前创建本参考中的全部表。新部署导入初始化SQL；已有数据的库先备份，再执行该版本的更新SQL并核对结果，不删表重建。文章发布指针等循环引用可在对应功能实现时先建表再补外键，并校验指向本文章的版本。

| 阶段 | 实施内容 | 验证重点 |
| --- | --- | --- |
| 1 | 项目骨架、配置、门店/项目、媒体、初始化SQL与种子数据。 | 空库SQL导入成功，配置可替换，生活服务不可预约。 |
| 2 | 用户/会话、首次号码关联、预约表、日期锁、历史与幂等。 | 提交、确认、签到、完成，真实MySQL并发不超2。 |
| 3 | 取消、改约、限制、Scheduler、注销。 | 时间边界、跨日原子性、处罚防重、全部敏感副本清理。 |
| 4 | 文章版本审核、反馈、运营后台、统计与部署。 | 草稿不泄漏、媒体不可越权、后台权限和备份恢复。 |

种子数据与通用代码分开，明确标为演示；门店品牌、项目价格/时长、营业时段和文案通过种子或后台替换。配置导出仅包含门店、项目、人员、媒体文件和可选已发布内容，不导出顾客、预约、反馈、会话或审计；不能把原数据库整库复制作为“另一家门店初始化”。

已确认架构中的Redis与Docker Compose保持不变；本设计不把Redis作为容量、身份或幂等的唯一依赖，首轮业务测试可以先围绕MySQL开展。不因为此文件默认替用户删掉Redis或重新决定部署方式。

## 待编码验收

这些是待实现测试，不是已通过测试结果：

- 同一时段3个账号并发提交，最多2个成功；交错区间可利用剩余容量，不误判整段满额。
- 同一key重试不重复创建；同key换时间报冲突；改约失败保留原预约，两个跨日改约无锁顺序反转。
- 并发取消同用户两笔预约，临期窗口累计与限制正确；恰好2小时、开始时刻、窗口边界结果明确。
- Scheduler重复运行不重复写历史/限制，不因未签到自动转换状态或标爽约。
- 配置暂停与预约同时发生时不使用半更新参数；已有预约快照不变。
- 注销与提交/反馈并发时旧会话不能继续写；清理号码、备注、反馈正文及日志副本，再登录不恢复旧历史。
- 已发布文章修改草稿后公开内容不变；私有原件不能通过公开接口/静态路径访问；仍有引用的图片不可删除。

## 变更记录

| 日期 | 内容 |
| --- | --- |
| 2026-10-09 | 首版工程数据设计，采用单门店配置、单一手机号、区间预约+日期锁，补齐文章版本、媒体引用和注销数据处理。 |
| 2026-10-09 | 营业时间调整为每日07:30—21:30连续区间，取消固定午休/晚饭阻断及额外30分钟弹性，按需临时暂停；15分钟缓冲和线上容量2保持不变。 |
| 2026-10-09 | 扩写字段讲解版：28张表分别介绍一行含义、用途、每个字段类型/空值/示例、读写和约束，新增术语说明与完整预约数据流，业务范围不扩展。 |

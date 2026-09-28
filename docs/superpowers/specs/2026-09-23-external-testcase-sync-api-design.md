# 项目/库/版本级外部测试用例只读同步 API 设计

**状态：已获批准；已在 `feature/external-testcase-api` 实施。**
**日期：2026-09-23。**
**替代：**[2026-09-21 外部测试用例只读 API 草案](2026-09-21-external-testcase-readonly-api-development.md)。

## 1. 目标与边界

为外部系统定时同步测试用例并制作报表提供独立的只读 REST API；外部 AI Agent 也可以作为受限的只读调用方使用同一协议，但首版按定时同步场景优化。调用范围必须明确到“项目 → 基线库或执行库 → 具体版本”；一个请求不得混合不同项目或版本的数据。首次同步拉取当前完整数据，之后使用游标拉取变更。分页只限制单次响应大小，不限制最终可取到的数据总量，也不截断用例正文。

同步范围包含项目和版本标识、项目级用例类型、用例全部业务字段、用例当前状态、当前负责人、成员评论及变更记录。附件及其元数据、文件 URL 和文件本体均不在范围内。外部 API 不提供创建、修改、删除、导入、分配、结果写回、用户管理、系统配置或 AI 能力。

“负责人执行情况”的含义是：按用例当前 `assigned_to` 汇总其当前 `status`。系统目前没有结构化的实际执行人和执行时间字段，因此该 API 不声称回答“实际是谁操作的”或还原历史每日通过率。

## 2. 方案选择与整体架构

选择“首次全量 + 后续增量”的拉取方案。每次全量重建实现简单，但会反复传输全部正文；Webhook 推送时效更高，却增加外部系统接收、验签和重试要求。定时同步更适合由调用方保存游标、主动拉取变更。游标和删除记录的交互参考 [Microsoft Graph delta 查询](https://learn.microsoft.com/en-us/graph/api/listitem-delta?view=graph-rest-1.0)，此处是本系统自己的协议，不复用 Graph 的 URL 或令牌格式。

```text
外部报表系统
  → API Key + 项目白名单
  → /api/external/v1/projects（发现可访问项目）
  → 项目 / 库类型 / 版本（确定同步范围）
  → 首次分页全量 → 保存同步游标
  → 定时增量拉取 → 本地报表数据
  → 按负责人查询当前执行汇总、按状态查询明细
```

新建独立的 `external_api` 模块，不能把现有 `/api/` 的可写 `ModelViewSet`、后台 JWT 或内部 AI Tool 直接开放出去。外部路径仅支持 `GET`；其他方法返回 `405`。

## 3. 范围与标识

根路径为 `/api/external/v1/`。库类型只接受 `case_library`（基线库）和 `dev_library`（执行库）。项目、库类型和版本同时出现在版本级路径中；服务端核对版本确实属于该项目及库。版本名称仅供展示和发现，后续请求使用稳定的 `version_id`；同名版本可通过库类型和 ID 区分。

`GET /projects` 只列出 API Key 获授权的项目。调用方逐个项目读取两个库的版本列表，再逐个版本同步；不存在“无项目参数返回全库数据”的接口。项目级类型配置由单独的项目路径读取。

现有模型允许用例尚未归属任何版本。为避免漏数，提供独立的 `/projects/{project_id}/unversioned/...` 范围；这类用例的 `library` 和 `version_id` 为 `null`，不得伪装成基线库或执行库用例，也不计入某版本的执行统计。

## 4. 接口清单

下表中的 `{scope}` 表示 `/projects/{project_id}/libraries/{library}/versions/{version_id}`。所有路径均以 `/api/external/v1` 为前缀。

| 方法与路径 | 用途 |
|---|---|
| `GET /projects` | 列出 Key 有权访问的项目摘要。 |
| `GET /projects/{project_id}/case-types` | 返回该项目的用例类型，包括已停用但仍用于历史用例的类型。 |
| `GET /projects/{project_id}/libraries/{library}/versions` | 列出指定库的版本及其状态、日期、用例数量。 |
| `GET {scope}/testcases` | 分页返回该版本的完整用例业务数据；支持受控筛选。 |
| `GET {scope}/testcases/{case_id}` | 返回单条用例详情；ID 必须属于路径指定范围。 |
| `GET {scope}/comments` | 分页返回该版本用例的评论，包含 `testcase_id`。 |
| `GET {scope}/logs` | 分页返回该版本用例的变更记录，包含 `testcase_id`。 |
| `GET {scope}/statistics` | 按状态、优先级、类型、模块汇总当前未删除用例。 |
| `GET {scope}/assignee-summary` | 仅执行库可用，按当前负责人汇总当前执行状态。 |
| `GET {scope}/sync` | 首次全量和后续增量的统一分页入口。 |
| `GET /projects/{project_id}/unversioned/testcases` | 分页返回未归版本的完整用例。 |
| `GET /projects/{project_id}/unversioned/comments` | 分页返回未归版本用例的评论。 |
| `GET /projects/{project_id}/unversioned/logs` | 分页返回未归版本用例的变更记录。 |
| `GET /projects/{project_id}/unversioned/statistics` | 返回未归版本用例的数量与维度分布。 |
| `GET /projects/{project_id}/unversioned/sync` | 同步未归版本用例及其评论、日志变更。 |

同步客户端先读取 `/projects`、版本列表及项目类型配置，再为每个版本及未归版本范围分别维护一个同步游标。每轮同步重新读取项目、版本和类型列表，并将列表视为授权范围及元数据的权威快照：失去授权或已删除的项目、版本必须从外部副本清除。

## 5. 返回字段与筛选

### 5.1 项目、版本与类型

- 项目：`id`、`code`、`name`、`status`、`updated_at`。
- 版本：`id`、`project_id`、`name`、`category`、`description`、`status`、`start_date`、`release_date`、`created_at`、`updated_at`、`testcase_count`；数量只计未删除用例。
- 项目用例类型：`id`、`project_id`、`code`、`name`、`description`、`is_enabled`、`is_default`、`sort_order`、`updated_at`。

### 5.2 用例

每条用例返回：`id`、`project_id`、`project_name`、`library`、`version_id`、`version_name`、`module`、`test_item`、`title`、`preconditions`、`steps`、`test_data`、`expected`、`priority`、`type_code`、`type_name`、`status`、`assignee`、`created_by`、`updated_by`、`created_at`、`updated_at`。`type_name` 从所属项目的类型配置解析；即使类型已停用，历史用例仍保留其代码和名称。外部副本应以项目类型列表中的 `code → name` 映射作为展示名的权威来源；类型更名后刷新该列表即可更新报表，不依赖所有用例重新产生变更事件。

`assignee`、`created_by`、`updated_by` 仅包含 `{id, display_name}`，可为 `null`；当前系统以用户名作为 `display_name`，不返回邮箱、密码、账号角色、JWT 版本或其他用户管理字段。状态值为 `pass`、`fail`、`pending`、`na`；优先级为 `P0` 至 `P3`。时间统一使用带时区的 ISO 8601 UTC 格式。

版本用例列表允许 `status`（可用逗号分隔多个合法值）、`assignee_id`、`priority`、`type_code`、`module` 和 `execution_state` 筛选。`execution_state=completed` 等价于状态 `pass/fail/na`，`execution_state=pending` 等价于 `pending`；只在执行库路径上接受。未知字段、非法枚举或冲突筛选返回 `400`。用于构建完整副本的 `/sync` 不接受这些业务筛选，防止遗漏数据。

### 5.3 评论、日志与删除

评论返回 `id`、`testcase_id`、`author: {id, display_name}`、`content`、`created_at`、`updated_at`。日志返回 `id`、`testcase_id`、`operator: {id, display_name}`、`action`、`content`、`created_at`。两类接口均可选 `testcase_id` 精确筛选；批量同步时可不传，以版本范围分页读取。

普通列表不返回已软删除用例。增量同步通过 `delete` 事件返回资源类型、ID、所属范围和删除时间，供外部副本删除。若用例恢复则发出 `upsert`。用例跨版本或跨库移动时，旧范围收到 `delete`，新范围收到 `upsert`；评论和日志随所属用例变更范围。删除父用例时，客户端应级联清理其评论和日志，服务端变更流也应覆盖单独删除的评论。

## 6. 负责人执行统计

`GET {scope}/assignee-summary` 只允许 `library=dev_library`。可选 `module`、`type_code` 过滤，但始终限于路径中的单个项目和版本。以当前未删除用例的 `assigned_to` 分组：

| 字段 | 定义 |
|---|---|
| `total` | 该负责人当前负责的用例总数。 |
| `pass`、`fail`、`pending`、`na` | 各当前状态的数量，四者之和等于 `total`。 |
| `completed` | `pass + fail + na`；`na` 表示已处理为不适用。 |
| `completion_rate` | `completed / total`，无用例时为 `null`。 |
| `pass_rate` | `pass / (pass + fail)`，没有通过或失败记录时为 `null`。 |

比率为 0–1 的小数，保留四位；报表负责格式化为百分比。`assignee=null` 是“未分配”分组，不算任何人的执行量。仅有项目成员身份但从未被分配用例的人不自动标为“未执行”，避免把“没分到任务”误解为“有任务未执行”。“谁没执行”可查询负责人分组的 `pending` 数量，再调用 `GET {scope}/testcases?assignee_id=...&execution_state=pending` 查看具体用例；“谁执行了哪些”用 `execution_state=completed` 查看。这里的“执行了”仍只表示当前负责人名下用例已有结果，不代表实际操作者。

基线库版本的 `/statistics` 可返回用例数量与维度分布，但不提供 `/assignee-summary`；请求该路径返回 `400 unsupported_library_for_assignee_summary`。

`GET {scope}/statistics` 接受单个 `group_by=status|priority|type|module`；未提供时返回当前范围的用例总数。统计始终只包含未删除用例，不能越过路径中的项目和版本聚合。

## 7. 分页和同步协议

普通列表默认 `page_size=20`，最大 `100`。以不可变的实体 ID 做稳定排序，并使用不透明的 `next_cursor` 分页；客户端必须取到 `next_cursor=null` 才算该列表读取完毕。用例详情字段不做字符截断，响应中也不出现附件字段。响应包含 `scope`、`data`、`next_cursor` 和 `request_id`。

`GET {scope}/sync` 不传 `cursor` 时开始首次全量：以当前变更流水的高水位建立同步轮次，按稳定的实体类型与 ID 顺序分页输出 `upsert` 事件，覆盖用例、评论和日志。并发写入若发生在全量期间，必须能由高水位之后的增量事件补齐，不能因为翻页丢失。每页只返回 `next_cursor` 或最终的 `sync_cursor`；调用方完成本页落库后才能持久化对应游标。首次全量完成后应立即用返回的 `sync_cursor` 再拉取一轮增量，消化全量期间发生的变更，再将报表数据标记为同步完成。

之后调用 `GET {scope}/sync?cursor=<sync_cursor>` 拉取自上次成功轮次以来的变化。返回事件含 `event_id`、`entity`（`testcase`/`comment`/`log`）、`operation`（`upsert`/`delete`）、`id`、`occurred_at`，以及 `upsert` 的完整 `data` 或 `delete` 的最小墓碑。事件按稳定的递增序列分页；同一事件可重放，客户端必须按 `entity + id` 幂等覆盖或删除。若返回 `next_cursor`，继续拉取；只有轮次末页的 `sync_cursor` 才可作为下次定时任务的起点。

同步游标绑定 API Key、项目、库、版本、响应协议版本及分页设置，不能拿一个版本的游标请求另一个版本。游标有效期初始设置为 30 天，可配置；过期或变更流水不足时返回 `410 sync_cursor_expired`，客户端清空该范围副本并重新全量同步。为确保所有修改都可捕获，需要新增结构化变更流水；现有 `TestCase.updated_at` 不会覆盖评论的全部变更，现有自由文本 `TestCaseLog` 也不足以充当可靠的增量游标。批量导入、批量更新、复制、删除、恢复、评论编辑等写入路径均须在同一事务中记录对应事件。

## 8. 示例：查询某项目执行库 v2.0.0

以下是调用流程，名称和 ID 仅作协议示例，不代表本地或远端真实数据。

1. `GET /api/external/v1/projects`，以项目 `code` 或 `name` 找到“智能焊接系统”的 `project_id`。
2. `GET /api/external/v1/projects/{project_id}/libraries/dev_library/versions`，找到名称为 `v2.0.0` 的 `version_id`；如果不存在，返回空列表而不是猜测基线库或其他版本。
3. `GET /api/external/v1/projects/{project_id}/libraries/dev_library/versions/{version_id}/assignee-summary`，获得各当前负责人和未分配分组的总数、通过、失败、待执行、不适用与比率。
4. `GET /api/external/v1/projects/{project_id}/libraries/dev_library/versions/{version_id}/testcases?assignee_id={user_id}&execution_state=pending`，获得该负责人未执行的具体用例；改为 `completed` 查询已处理的具体用例。

汇总响应示例：

```json
{
  "scope": {
    "project_id": 100,
    "library": "dev_library",
    "version_id": 200,
    "version_name": "v2.0.0"
  },
  "data": [
    {
      "assignee": {"id": 8, "display_name": "示例负责人"},
      "total": 10,
      "pass": 5,
      "fail": 1,
      "pending": 3,
      "na": 1,
      "completed": 7,
      "completion_rate": 0.7,
      "pass_rate": 0.8333
    }
  ],
  "request_id": "req_example"
}
```

## 9. 鉴权、授权与错误

管理员在系统内部创建、停用和轮换外部 API Key。明文只在创建时展示一次，服务端只保存不可逆哈希及非敏感前缀；Key 具备启用状态、有效期、项目白名单、创建人及最近使用时间。外部调用使用 `Authorization: Bearer <API Key>`，不接受后台 JWT。每个包含项目、版本或用例 ID 的路径都重新校验对象所属范围；不能仅因调用方提供了一个合法项目 ID 就信任其余 ID。对象级授权是外部 API 的基本防线，可参考 [OWASP API1:2023](https://api-security.owasp.org/editions/2023/en/0xa1-broken-object-level-authorization/)。

生产环境只经 HTTPS 暴露；默认每 Key 每分钟 60 次请求，配额可配置，并返回 `429` 与 `Retry-After`。返回 `Cache-Control: no-store`。审计记录 Key 前缀、请求 ID、路径、方法、项目/版本 ID、状态码、耗时和时间，不保存 Key 明文、用例正文或评论正文。

错误格式统一为：

```json
{
  "error": {"code": "resource_not_found", "message": "找不到该版本。"},
  "request_id": "req_example"
}
```

`400` 用于参数或库类型错误，`401` 用于 Key 缺失、无效、停用或过期，`403` 用于项目不在 Key 白名单，`404` 用于授权范围内资源不存在或 ID 不匹配，`410` 用于同步游标过期，`429` 用于限流，`500` 不泄露内部路径、数据库信息或异常堆栈。未知或不允许的查询参数返回 `400`。生产服务应关闭调试错误页面。

## 10. 实现边界与验收

先实现 Key/白名单和独立认证、权限，再实现项目/版本/类型发现与完整只读查询，随后实现变更流水及同步协议，最后实现统计、审计、OpenAPI 文档和联调。每一步都不改变现有前端使用的 `/api/` 契约。

验收至少覆盖：

- 有效 Key 只能读取获授权项目；跨项目、跨库、跨版本、跨用例 ID 均不能越权。
- 首次全量分页可取回范围内全部未删除用例及关联评论、日志，正文不截断且不含任何附件信息。
- 用例新增、字段或状态修改、负责人变更、软删除、恢复、跨版本移动、评论编辑/删除和批量操作均产生正确增量事件；重试不会导致漏数或重复最终状态。
- 项目或版本从授权范围消失时，调用方可据权威列表清理对应副本；未归版本用例不会丢失。
- 负责人统计四种状态之和等于总数，完成率及通过率按本设计计算，未分配单列，基线库不返回负责人执行汇总。
- Key 停用、过期、越权、非法参数、游标过期、限流及非 `GET` 方法返回约定错误；日志与响应不包含敏感内容。
- 发布独立的外部 OpenAPI 文档及成功、空数据、错误和完整同步示例；文档明确 API 尚不能提供实际执行人或历史每日执行趋势。

## 11. 非目标

不实现实际执行人/执行时间追踪，不提供用例历史每日状态快照、附件、Webhook、写回或外部 AI 问答接口。若未来需要“谁亲自执行”和趋势报表，应另设计结构化执行记录，而不是从当前负责人或自由文本日志推断。

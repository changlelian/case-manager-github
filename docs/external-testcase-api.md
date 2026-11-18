# 外部测试用例只读同步 API

此接口供外部系统定时同步、制作报表，也可供受限 AI Agent 查询。它与系统内部的 `/api/` JWT 接口隔离；外部 Key 只能读取获授权的项目，不能创建或修改用例。请求不混合项目、基线库/执行库或版本。附件、附件元数据及文件 URL 均不返回。

## 部署与开通

部署新代码后，先在后端运行 `python manage.py migrate`。生产环境设置独立、持久的 `DJANGO_SECRET_KEY`、`DJANGO_DEBUG=false` 和 `DJANGO_ALLOWED_HOSTS=你的域名`，只通过 HTTPS 暴露接口；不要把 API Key 放在 URL、日志或浏览器前端。未配置域名时只允许本机访问，配置公网域名却未设置密钥时服务会拒绝启动。Key 明文仅在创建或轮换的响应中出现一次，应放进外部同步服务的密钥管理系统。部署在多实例时，各实例必须使用同一个 `DJANGO_SECRET_KEY`，否则游标会失效。

系统管理员使用现有后台 JWT 创建 Key：

```http
POST /api/external-admin/v1/keys
Authorization: Bearer <后台管理员 JWT>
Content-Type: application/json

{"name":"报表系统","project_ids":[100],"expires_at":"2027-01-01T00:00:00Z"}
```

返回 `201`，包含 `id`、`prefix`、授权项目、有效期以及只展示一次的 `token`。`GET /api/external-admin/v1/keys` 列出 Key 元数据，不返回明文或哈希；`POST /api/external-admin/v1/keys/{id}/rotate` 使旧 Key 立即失效并返回新明文；`POST /api/external-admin/v1/keys/{id}/deactivate` 停用。上述管理接口仅管理员可用，不属于外部只读 API。

外部系统随后统一使用：

```http
Authorization: Bearer <外部 API Key>
```

后台 JWT 不能调用外部接口；外部 Key 也不能调用后台管理接口。外部 OpenAPI 文档位于 `/api/external/docs/`，JSON 规范位于 `/api/external/schema/?format=json`。

## 查询项目与版本

所有下列路径均以 `/api/external/v1` 为前缀，无末尾斜杠：

| 路径 | 返回内容 |
| --- | --- |
| `GET /projects` | Key 获授权的项目，含 ID、编码、名称、状态、更新时间。 |
| `GET /projects/{project_id}/case-types` | 项目类型配置，含停用的历史类型。 |
| `GET /projects/{project_id}/libraries/{library}/versions` | 指定库的版本及未删除用例数。 |
| `GET {scope}/testcases`、`GET {scope}/testcases/{case_id}` | 完整用例列表、单条详情。 |
| `GET {scope}/comments`、`GET {scope}/logs` | 用例评论、变更记录。 |
| `GET {scope}/statistics` | 总量或按状态、优先级、类型、模块汇总。 |
| `GET {scope}/assignee-summary` | 仅执行库：按当前负责人汇总状态。 |
| `GET {scope}/sync` | 首次全量及后续增量事件。 |
| `GET /projects/{project_id}/unversioned/{testcases\|comments\|logs\|statistics\|sync}` | 未归版本的独立同步范围。 |

`{scope}` 为 `/projects/{project_id}/libraries/{library}/versions/{version_id}`。`library` 只能是 `case_library`（基线库）或 `dev_library`（执行库）。版本名称供发现和展示，后续以版本 ID 查询。用例详情中的 `project_id`、`project_name`、`library`、`version_id`、`version_name` 明确标识归属。单条详情路径也必须带正确项目、库和版本；不能只凭用例 ID 跨项目反查。

例如查询“智能焊接系统”执行库 `v2.0.0`：

1. 调用 `/projects`，由项目编码或名称找到 `project_id`。
2. 调用 `/projects/{project_id}/libraries/dev_library/versions`，由名称找到 `version_id`。
3. 调用 `{scope}/assignee-summary` 查看每名当前负责人的总数、通过、失败、待执行、不适用及比率。
4. 调用 `{scope}/testcases?assignee_id=8&execution_state=pending` 查看该负责人待执行用例；将 `pending` 改为 `completed` 查看已处理用例。

用例列表保留完整的 `module`、`test_item`、`title`、`preconditions`、`steps`、`test_data`、`expected`、`priority`、`type_code`、`type_name`、`execution_method`、`status`、`assignee`、`created_by`、`updated_by` 和创建/更新时间；长正文不做字符截断。`execution_method` 为 `manual`（人工）或 `automated`（自动化），历史用例默认人工。用户字段只有 `{id, display_name}`，可为空。状态为 `pass`、`fail`、`pending`、`na`；优先级为 `P0` 至 `P3`。时间为带时区的 UTC ISO 8601 字符串。

已有外部同步副本若需为全部历史用例补齐 `execution_method`，部署此字段后应对每个范围重新执行一次全量同步；数据库迁移不会为未修改的历史用例逐条生成增量事件。

## 筛选、统计与分页

`testcases` 支持 `status`（可用逗号分隔）、`assignee_id`、`priority`、`type_code`、`execution_method`、`module`。执行库还支持 `execution_state=completed|pending`；`completed` 对应 `pass/fail/na`，`pending` 对应 `pending`。评论和日志可用 `testcase_id` 精确筛选；该用例若不在当前范围，返回 `404`。`statistics` 的 `group_by` 为 `status|priority|type|module`；不传时返回总数。

普通列表默认每页 20 条，`page_size` 为 1–100。响应有 `data`、`next_cursor`、`request_id`，版本级响应另有 `scope`。将 `next_cursor` 原样带入同一接口的下一次请求，保持相同筛选及 `page_size`；直到 `next_cursor=null` 才算读取完毕。分页只限制单次响应条数，不限制最终可读取的总量。

执行库负责人汇总中的 `total = pass + fail + pending + na`；`completed = pass + fail + na`；`completion_rate = completed / total`；`pass_rate = pass / (pass + fail)`，无分母时为 `null`。比率为 0–1 小数。未分配用例单独返回 `assignee=null`。这里的“谁执行了”仅表示**当前负责人名下用例已有结果**；系统没有结构化的实际执行人或执行时间，不能据此认定谁亲自操作，也不能还原历史每天的通过率。基线库不支持负责人执行汇总。

## 首次全量与后续增量

每个项目、库、版本（以及未归版本）分别保存一个游标，不能混用。首次请求：

```http
GET /api/external/v1/projects/100/libraries/dev_library/versions/200/sync?page_size=100
Authorization: Bearer <外部 API Key>
```

全量结果依次给出 `testcase`、`comment`、`log` 的 `upsert` 事件；每页只有 `next_cursor`，最后一页只有 `sync_cursor`。客户端先将本页事件落库，成功后才保存游标。全量完成后立即带最终 `sync_cursor` 再调用同一接口，消化全量过程中发生的写入，再将副本标记为同步完成。之后定时使用最新 `sync_cursor` 拉增量，直至再次得到最终 `sync_cursor`。

增量事件示例：

```json
{
  "scope": {"project_id": 100, "library": "dev_library", "version_id": 200, "version_name": "v2.0.0"},
  "data": [
    {"event_id": 42, "entity": "testcase", "operation": "upsert", "id": 501, "occurred_at": "2026-09-28T00:00:00Z", "data": {"id": 501, "project_id": 100, "version_id": 200, "title": "示例用例"}},
    {"event_id": 43, "entity": "comment", "operation": "delete", "id": 701, "occurred_at": "2026-09-28T00:00:01Z", "tombstone": {"id": 701, "project_id": 100, "library": "dev_library", "version_id": 200, "deleted_at": "2026-09-28T00:00:01Z"}}
  ],
  "sync_cursor": "<不透明游标>",
  "request_id": "req_example"
}
```

示例中的用例 `data` 为简写；真实 `upsert` 包含完整业务字段。`delete` 时按 `entity + id` 删除本地副本；删除父用例时还应级联删除它的评论和日志。跨版本移动会在旧范围发 `delete`、新范围发 `upsert`。事件可能重放，消费端必须幂等处理。同一轮翻页保持 `page_size` 不变。游标与 Key、范围和页大小绑定，有效期默认 30 天；过期返回 `410 sync_cursor_expired`，外部系统须清空该范围副本并重新全量同步。

每轮任务都要重新读取获授权项目、版本和项目类型列表。它们是授权及元数据的权威快照：项目失去授权或版本被删除时，应清理外部相应副本；类型更名后更新 `code → name` 映射，不必等待每条用例产生事件。

## 错误与运维

错误统一包含 `error.code`、`error.message` 和 `request_id`。缺失、无效、停用或过期 Key 为 `401`；项目不在白名单为 `403`；范围内找不到资源为 `404`；非法参数/游标范围不符为 `400`；不支持的方法为 `405`；过期同步游标为 `410`；每 Key 默认每分钟 60 次，超限返回 `429` 和 `Retry-After`。响应均为 `Cache-Control: no-store`。审计仅记录 Key 前缀、请求 ID、路径、方法、项目/版本、状态码、耗时和时间，不记录 Key 明文或用例正文。

可通过服务端设置 `EXTERNAL_API_RATE_LIMIT_PER_MINUTE` 和 `EXTERNAL_SYNC_CURSOR_MAX_AGE_SECONDS` 调整限流与游标有效期。同步事件保存在数据库中；备份和恢复时应连同业务数据一起保存 `external_api` 表。建议每天在低峰期运行 `python manage.py cleanup_external_api`：默认保留事件 31 天、审计 90 天、限流桶 2 天。事件保留期必须长于游标有效期；清理使旧游标缺失事件时返回 `410`。服务端测试命令为：

```text
python manage.py test accounts orgs projects testcases system_settings notifications ai_assistant external_api
```

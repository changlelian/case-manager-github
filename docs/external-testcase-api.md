# API 文档

通过外部 API 查询获授权项目的测试用例、评论、变更记录和统计，也可以将数据持续同步到报表系统。查询按项目、库和版本划分。接口只读，用例正文完整返回，附件不在返回范围内。

## 快速开始

### 准备平台地址和 Key

从平台管理员处获取测试用例平台地址和一把已授权所需项目的外部 API Key。每次请求都将 Key 放入 `Authorization` 请求头，格式为 `Bearer <外部 API Key>`。请将 Key 保存在服务端的密钥管理系统或环境变量中。

### 发出第一个请求

在 PowerShell 里运行下列命令。平台地址填写你访问系统时的地址，例如 `https://test.example.com`。

```powershell
$platform = (Read-Host '输入平台地址').TrimEnd('/')
$api = "$platform/api/external/v1"
$secret = Read-Host '输入外部 API Key' -AsSecureString
$key = [System.Net.NetworkCredential]::new('', $secret).Password
$headers = @{ Authorization = "Bearer $key" }
$projects = Invoke-RestMethod -Uri "$api/projects" -Headers $headers
$projects.data | Select-Object id, code, name
```

返回的 `data` 是 Key 获得授权的项目。记下目标项目的 `id`，后续用它查版本和用例。返回 `401` 时，先检查请求头是否使用外部 API Key，以及 Key 是否已过期或停用。

## 查询用例与统计

### 找到版本并读取用例

每个用例列表请求都需要明确范围。`case_library` 表示基线库，`dev_library` 表示执行库。版本名称用于查找，调用用例接口时使用版本 ID。继续在同一 PowerShell 窗口执行。

```powershell
$projectId = [int](Read-Host '输入项目 ID')
$library = Read-Host '输入库标识 case_library 或 dev_library'
$libraryPath = "$api/projects/$projectId/libraries/$library"
$versions = Invoke-RestMethod -Uri "$libraryPath/versions" -Headers $headers
$versions.data | Select-Object id, name, testcase_count

$versionId = [int](Read-Host '输入版本 ID')
$scope = "$libraryPath/versions/$versionId"
$page = Invoke-RestMethod -Uri "$scope/testcases?page_size=100" -Headers $headers
$page.data | Select-Object id, title, status
```

`testcase_count` 是该版本未删除的用例数。查单条用例时，将用例 ID 加到 `/testcases/` 后面，并保留上面的项目、库和版本路径。

### 筛选与翻页

| 参数 | 用法 |
| --- | --- |
| `status` | `pass` 通过、`fail` 失败、`pending` 待执行、`na` 不适用。多个状态以逗号分隔。 |
| `assignee_id` | 按当前负责人的 ID 筛选。 |
| `execution_state` | 仅执行库支持。`pending` 查询待执行，`completed` 查询 `pass`、`fail` 和 `na`。 |
| `priority`、`type_code`、`module` | 按 P0–P3、项目用例类型代码或模块筛选。 |
| `execution_method` | `manual` 为人工，`automated` 为自动化。 |

普通列表默认每页 20 条，`page_size` 可设为 1–100。把上一页的 `next_cursor` 作为下一次请求的 `cursor`，保持请求路径、筛选和页大小一致。`next_cursor` 为 `null` 时，列表已读完。

```powershell
if ($page.next_cursor) {
    $cursor = [Uri]::EscapeDataString($page.next_cursor)
    $page = Invoke-RestMethod -Uri "$scope/testcases?page_size=100&cursor=$cursor" -Headers $headers
    $page.data | Select-Object id, title, status
}
```

### 查看执行结果

`statistics?group_by=status` 按状态汇总，也可以按 `priority`、`type` 或 `module` 分组。省略 `group_by` 时只看总数。要按当前负责人查看执行库结果，请在 `$library` 为 `dev_library` 时调用 `assignee-summary`。

```powershell
Invoke-RestMethod -Uri "$scope/statistics?group_by=status" -Headers $headers
# 以下请求适用于执行库
Invoke-RestMethod -Uri "$scope/assignee-summary" -Headers $headers
```

完成率是通过、失败和不适用之和除以总数，通过率是通过数除以通过和失败之和。比率是 0–1 的小数，分母为零时返回 `null`。未分配用例归入 `assignee=null`。统计按当前负责人归组，实际操作人、执行时间和历史每日通过率无法根据这份汇总确定。

## 同步到本地

### 首次全量同步

每个项目、库和版本分别同步并保存游标，未归版本也有独立范围。首次调用 `/sync` 时省略 `cursor`，建议将页大小设为 100。

```powershell
$syncPage = Invoke-RestMethod -Uri "$scope/sync?page_size=100" -Headers $headers
```

1. 按返回顺序写入用例、评论和变更记录。每页数据落库成功后再记录游标。
2. 响应带 `next_cursor` 时，用它作为下一次请求的 `cursor`。同一轮保持 `page_size` 一致。
3. 响应带 `sync_cursor` 时，全量分页完成。立即用该游标再拉一轮增量，补齐全量期间发生的变更，再对外标记同步完成。

### 持续同步增量

按计划将上次成功保存的 `sync_cursor` 传入同一接口，继续翻页至获得新的 `sync_cursor`。`upsert` 按 `entity + id` 新增或更新本地副本，`delete` 按相同主键删除。删除用例时一起清理它的评论与变更记录。跨版本移动会在旧范围发送删除、新范围发送写入。重试可能重复收到事件，请让消费逻辑可以安全地重复执行。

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
      "event_id": 43,
      "entity": "comment",
      "operation": "delete",
      "id": 701,
      "occurred_at": "2026-09-28T00:00:01Z",
      "tombstone": {
        "id": 701,
        "project_id": 100,
        "library": "dev_library",
        "version_id": 200,
        "deleted_at": "2026-09-28T00:00:01Z"
      }
    }
  ],
  "sync_cursor": "<本轮结束后的游标>",
  "request_id": "req_example"
}
```

游标绑定 Key、范围和页大小，默认有效期 30 天。收到 `410 sync_cursor_expired` 时，重建对应范围的副本。每轮同步重新读取授权项目、版本和项目类型列表，以处理授权撤回、版本删除和类型更名。旧副本若要补齐全部历史用例的 `execution_method`，需要重新全量同步。

## 接口参考

### 路径

以下接口均使用 `GET`，统一加前缀 `/api/external/v1`，末尾无需斜杠。`{scope}` 为 `/projects/{project_id}/libraries/{library}/versions/{version_id}`。

| 路径 | 返回内容 |
| --- | --- |
| `/projects` | 已授权项目。 |
| `/projects/{project_id}/case-types` | 项目的用例类型，含停用的历史类型。 |
| `/projects/{project_id}/libraries/{library}/versions` | 指定库的版本及未删除用例数。 |
| `{scope}/testcases`、`{scope}/testcases/{case_id}` | 用例列表、单条详情。 |
| `{scope}/comments`、`{scope}/logs` | 用例评论、变更记录，可用 `testcase_id` 精确筛选。 |
| `{scope}/statistics` | 用例总数和分组统计。 |
| `{scope}/assignee-summary` | 执行库当前负责人汇总，可用 `module`、`type_code` 筛选。 |
| `{scope}/sync` | 全量和增量同步。 |
| `/projects/{project_id}/unversioned/` 加资源名 | 未归版本用例，支持 `testcases`、`comments`、`logs`、`statistics` 和 `sync`。 |

### 返回字段

用例归属由 `project_id`、`project_name`、`library`、`version_id` 和 `version_name` 标识。正文包含 `module`、`test_item`、`title`、`preconditions`、`steps`、`test_data` 和 `expected`。执行和追踪字段包含 `priority`、`type_code`、`type_name`、`execution_method`、`status`、`assignee`、`created_by`、`updated_by`、`created_at` 和 `updated_at`。用户字段为 `{id, display_name}` 或 `null`，时间戳采用 UTC ISO 8601。

可在本页的 **OpenAPI 调试** 查看完整参数和响应结构。JSON 规范路径为 `/api/external/schema/?format=json`。

## 排查请求错误

响应中的 `error.code` 和 `error.message` 用于判断原因，向管理员反馈时附上 `request_id` 即可。

| 状态 | 怎么处理 |
| --- | --- |
| `400` | 检查参数取值，确认游标对应同一路径、筛选和页大小。 |
| `401` | 检查是否使用外部 API Key，确认授权头格式及 Key 状态。 |
| `403` | 请管理员核对这把 Key 已授权的项目。 |
| `404` | 核对项目、库、版本和用例 ID 的归属关系。 |
| `405` | 外部读取接口使用 `GET`。 |
| `410` | 同步游标过期，重新执行该范围的全量同步。 |
| `429` | 按 `Retry-After` 等待后重试。默认每把 Key 每分钟 60 次。 |

## 部署与开通

### 管理员签发和维护 Key

用后台管理员 JWT 调用 Key 管理接口。将 `project_ids` 改为接入方实际需要的项目 ID，`expires_at` 可以省略。

```http
POST /api/external-admin/v1/keys
Authorization: Bearer <后台管理员 JWT>
Content-Type: application/json

{"name":"报表系统","project_ids":[100],"expires_at":"2027-01-01T00:00:00Z"}
```

创建成功返回 `201`，将响应中的 `token` 交付给接入方保存。Key 明文仅在创建或轮换时返回一次。后台管理员 JWT 用于管理 Key，接入方使用外部 Key 查询。

| 操作 | 请求 |
| --- | --- |
| 查看 Key 元数据 | `GET /api/external-admin/v1/keys` |
| 轮换 Key，立即使旧凭证失效 | `POST /api/external-admin/v1/keys/{id}/rotate` |
| 停用 Key | `POST /api/external-admin/v1/keys/{id}/deactivate` |

### 服务端部署与运维

部署后在后端目录运行迁移。

```powershell
python manage.py migrate
```

生产环境使用 HTTPS，配置持久的 `DJANGO_SECRET_KEY`、`DJANGO_DEBUG=false` 和 `DJANGO_ALLOWED_HOSTS`。多实例共享同一个密钥以保证游标可用。备份和恢复时将 `external_api` 表与业务数据一起处理。响应使用 `Cache-Control: no-store`，审计按 Key 前缀和请求 ID 追踪，请保持代理日志中的 `Authorization` 脱敏。

可通过 `EXTERNAL_API_RATE_LIMIT_PER_MINUTE` 和 `EXTERNAL_SYNC_CURSOR_MAX_AGE_SECONDS` 调整限流和游标有效期。建议在低峰期运行以下清理命令。默认保留同步事件 31 天、审计 90 天、限流桶 2 天，事件保留期须长于游标有效期。

```powershell
python manage.py cleanup_external_api
```

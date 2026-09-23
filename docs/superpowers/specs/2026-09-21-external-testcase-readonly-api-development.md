# 外部测试用例只读 API 开发文档

**状态：历史草案，已由 [项目/库/版本级外部同步 API 设计](2026-09-23-external-testcase-sync-api-design.md) 取代；请以新设计为实施依据。**
**适用版本：v3.0.0 之后。**

## 1. 目标与边界

为外部系统和外部 AI Agent 提供一套独立的 REST API，用于查询测试用例相关数据。该 API 不复用现有后台的可写接口，也不接受后台登录 Token。

范围仅包含：项目、基线库与执行库版本、测试用例、执行情况、版本用例数量、用例统计、变更记录、成员备注和附件元数据。

明确不包含：创建、修改、删除、导入、分配、执行结果写回、项目配置、用户管理、通知、模型配置、Skill 管理，以及附件文件下载。

## 2. 总体架构

```text
外部系统 / 外部 Agent
        |
        | Authorization: Bearer <external read-only API key>
        v
/api/external/v1/*
        |
        +-- API Key 鉴权、启用状态、速率限制
        +-- 项目白名单授权
        +-- 查询参数校验、分页限制
        +-- 测试用例域只读查询服务
        +-- 调用审计
        v
项目 / 版本 / 测试用例 / 用例日志 / 成员备注 / 附件元数据
```

外部 API 应新建独立 Django app 或独立的 `external_api` 模块，使用专用认证类和权限类；不得将现有 `ModelViewSet` 直接暴露给外部调用方。

## 3. 鉴权与项目授权

### 3.1 API Key

- 外部调用使用 `Authorization: Bearer <API Key>`。
- Key 仅用于外部只读 API，不可访问后台、AI 管理或现有普通 REST 接口。
- 明文 Key 只在创建时返回一次；数据库只保存不可逆哈希值与固定前缀。
- Key 应具备名称、启用状态、过期时间、最后使用时间、所属项目白名单和创建人。
- Key 的创建、停用、轮换由管理员在系统内部完成，不提供外部管理接口。

建议数据模型：

| 字段 | 说明 |
|---|---|
| `name` | 调用方名称，例如“质量数据平台” |
| `key_prefix` | 用于识别和审计的非敏感前缀 |
| `key_hash` | API Key 哈希值 |
| `is_active` | 是否可调用 |
| `expires_at` | 可选过期时间 |
| `projects` | 可访问项目的多对多白名单 |
| `created_by` / `created_at` | 内部管理审计字段 |
| `last_used_at` | 最近一次成功调用时间 |

### 3.2 授权规则

- Key 未提供、无效、已停用或已过期：返回 `401`。
- 请求的项目不在 Key 白名单中：返回 `403`。
- 版本、用例、日志、备注和附件均必须反向校验其所属项目是否已授权。
- 已软删除的测试用例始终不对外返回。
- 查询不到已授权资源返回 `404`；禁止以错误差异探测未授权资源是否存在。

## 4. 通用约定

### 4.1 API 根路径与版本

所有接口以 `/api/external/v1/` 为根路径。未来出现不兼容变更时新增 `v2`，不在 `v1` 上破坏调用方。

### 4.2 分页与筛选

- 列表接口默认 `page=1`、`page_size=20`，最大 `page_size=100`。
- 只接受白名单中的筛选字段与枚举值；未知字段或非法值返回 `400`。
- 所有时间使用 ISO 8601、UTC 格式，例如 `2026-09-21T08:30:00Z`。
- 仅允许按白名单字段排序，默认按 `updated_at` 倒序。

### 4.3 成功响应

分页响应：

```json
{
  "data": [],
  "pagination": {
    "page": 1,
    "page_size": 20,
    "total": 0,
    "total_pages": 0
  },
  "request_id": "req_01J..."
}
```

非分页响应：

```json
{
  "data": {},
  "request_id": "req_01J..."
}
```

### 4.4 失败响应

```json
{
  "error": {
    "code": "project_not_authorized",
    "message": "当前 API Key 无权访问该项目。"
  },
  "request_id": "req_01J..."
}
```

| HTTP 状态 | 错误码示例 | 含义 |
|---|---|---|
| `400` | `invalid_parameter` | 参数、枚举或分页值非法 |
| `401` | `invalid_api_key` | Key 缺失、无效、停用或过期 |
| `403` | `project_not_authorized` | Key 无权访问请求项目 |
| `404` | `resource_not_found` | 在当前授权范围内不存在资源 |
| `429` | `rate_limit_exceeded` | 超过速率限制 |
| `500` | `internal_error` | 服务端异常，不泄露堆栈或内部路径 |

## 5. 接口清单

### 5.1 项目与版本

| 方法 | 路径 | 查询参数 | 返回内容 |
|---|---|---|---|
| `GET` | `/projects` | `status`, `page`, `page_size` | 已授权项目的 `id`、`code`、`name`、`status`、`updated_at` |
| `GET` | `/projects/{project_id}/versions` | `category`, `status`, `page`, `page_size` | 项目版本的 `id`、`name`、`category`、`status`、日期和 `updated_at` |

`category` 仅允许：`case_library`（基线库）和 `dev_library`（执行库）。

### 5.2 测试用例

| 方法 | 路径 | 查询参数 | 返回内容 |
|---|---|---|---|
| `GET` | `/testcases` | `project_id`, `version_id`, `module`, `status`, `assigned_to_id`, `priority`, `type`, `keyword`, `updated_after`, `updated_before`, `page`, `page_size` | 用例摘要列表 |
| `GET` | `/testcases/{testcase_id}` | 无 | 用例完整详情 |

列表摘要包含：用例 ID、项目/版本标识及名称、模块、测试项、标题、优先级、类型、执行状态、负责人 ID/展示名、创建和更新时间。

单条详情额外包含：前置条件、步骤、测试数据、预期结果以及附件元数据摘要。不得返回创建人、更新人、负责人等用户的邮箱、账号、角色或其他隐私字段。

### 5.3 执行库与执行统计

| 方法 | 路径 | 查询参数 | 返回内容 |
|---|---|---|---|
| `GET` | `/execution/testcases` | `project_id`, `version_id`, `module`, `status`, `assigned_to_id`, `keyword`, `page`, `page_size` | 执行库用例及其负责人、执行状态 |
| `GET` | `/execution/summary` | `project_id`, `version_id`, `module`, `assigned_to_id`, `group_by` | 执行总数与分组统计 |

`/execution/testcases` 必须只返回 `dev_library`（执行库）版本的用例。`/execution/summary` 的 `group_by` 仅允许 `status`、`module`、`assignee`、`version` 之一；未提供时返回总体汇总。

汇总至少包含：`total`、`assigned`、`unassigned`、`pass`、`fail`、`pending`、`na`。

### 5.4 数量与维度统计

| 方法 | 路径 | 查询参数 | 返回内容 |
|---|---|---|---|
| `GET` | `/versions/case-counts` | `project_id`, `version_id`, `category`, `page`, `page_size` | 各版本的用例数量及版本归属 |
| `GET` | `/testcases/statistics` | `project_id`, `version_id`, `dimension` | 用例聚合统计 |

`dimension` 仅允许：`status`、`priority`、`type`、`module`、`assignee`、`version`。统计必须基于 API Key 的项目白名单，不允许全局无授权聚合。

### 5.5 用例关联记录

| 方法 | 路径 | 查询参数 | 返回内容 |
|---|---|---|---|
| `GET` | `/testcases/{testcase_id}/logs` | `page`, `page_size` | 创建、更新、删除等变更记录 |
| `GET` | `/testcases/{testcase_id}/comments` | `page`, `page_size` | 成员备注/评论的作者展示名、内容和时间 |
| `GET` | `/testcases/{testcase_id}/attachments` | `page`, `page_size` | 附件 ID、名称、大小和上传时间 |

附件接口不返回物理存储路径、文件 URL、签名 URL 或下载内容。后续若确有受控下载需求，应另行设计短时效签名下载接口。

## 6. 数据校验与安全要求

- `version_id` 与 `project_id` 同时提供时，后端必须校验版本属于该项目。
- 用例 ID 路径查询、日志、评论和附件查询必须先完成所属项目授权校验。
- `keyword` 只用于标题、模块和测试项的受控模糊匹配；不允许 SQL 片段或任意字段搜索。
- 使用 Django ORM 参数化查询，禁止拼接原生 SQL。
- 响应不得包含 API Key、Token、密码、模型配置、数据库路径、文件系统路径、异常堆栈。
- 使用固定且可配置的限流策略；初始值为每 Key 每分钟 `60` 次。
- 生产环境强制 HTTPS，并在响应中设置 `Cache-Control: no-store`。

## 7. 调用审计与可观测性

每次请求写入审计记录：Key 标识、请求 ID、接口路径、方法、项目 ID（如有）、状态码、耗时、来源 IP 哈希和调用时间。

审计记录不得保存 API Key 明文、完整 Authorization 请求头、用例正文、评论正文或附件内容。服务日志同样不得记录敏感数据。

应提供内部管理员查看的调用审计页面或查询接口，但它不属于外部 API 范围。

## 8. 测试验收

### 8.1 自动化测试

- 有效 Key 可读取已授权项目及其用例。
- 无 Key、错误 Key、停用 Key、过期 Key 返回 `401`。
- 跨项目、跨版本、跨用例资源访问返回统一的安全错误响应。
- 每个外部路径只允许 `GET`，`POST`、`PUT`、`PATCH`、`DELETE` 返回 `405`。
- 验证分页上限、筛选字段、枚举值、时间格式和排序白名单。
- 验证执行库接口不能返回基线库数据。
- 验证附件接口不返回下载 URL 或实际文件内容。
- 验证响应中没有用户敏感资料、AI 配置和服务端异常信息。
- 验证限流和审计字段正确写入。

### 8.2 接口契约

- 使用 OpenAPI/Swagger 输出外部 API 独立文档。
- 为每个接口提供成功、空数据、未授权、无权限、非法参数和限流示例。
- 在接口变更时以 URL 大版本保证兼容性。

## 9. 上线顺序

1. 创建 API Key、项目授权与调用审计的数据模型和迁移。
2. 实现独立认证、权限、限流和统一错误响应。
3. 实现项目/版本、用例详情与列表接口。
4. 实现执行统计、用例聚合统计和关联记录接口。
5. 完成权限、脱敏、限流、审计和只读性测试。
6. 发布 OpenAPI 文档并创建首个测试用 API Key。
7. 由外部调用方完成联调后再启用生产 Key。

## 10. 非目标

- 不将当前内部 AI Tool 或 AI Skill 直接作为外部 API 暴露。
- 不允许外部 API 调用触发模型回答、任务分配、通知、导出或写回。
- 不允许 API Key 继承管理员、项目成员或后台用户的登录权限。
- 不提供无项目白名单的全库读取 Key。

# MCP 文档

将测试用例平台连接到支持 MCP 的 AI 客户端后，可以用自然语言查询获授权的项目、用例正文、评论、变更记录和统计。工具只读，查询需要明确项目、库和版本。

## 开始接入

### 准备连接信息

向平台管理员申请一把专用于该 AI 客户端的外部 API Key，只授权需要查询的项目。客户端须支持 **Streamable HTTP** 和自定义 HTTP 请求头。服务通过 Key 鉴权，无需 OAuth 登录。

在客户端的 MCP 服务设置中填写下列字段。可复制本页的「本站 MCP 地址」。独立部署时，使用管理员提供的完整地址。

| 配置项 | 如何填写 |
| --- | --- |
| 服务名称 | 测试用例平台，名称可自定义。 |
| 传输方式 | Streamable HTTP。 |
| 服务地址 | 完整的 `/mcp` URL，例如 `https://test.example.com/mcp`。 |
| 请求头名称 | `Authorization`。 |
| 请求头值 | `Bearer <外部 API Key>`，Bearer 与 Key 之间保留一个空格。 |

```text
Authorization: Bearer <外部 API Key>
```

把 Key 填在客户端的请求头或密钥配置中。管理员签发、轮换或停用 Key 的方式见 [API 文档中的部署与开通](../docs/external-testcase-api.md#部署与开通)。

### 验证连接

保存后查看客户端的工具列表。出现 `list_projects`、`list_versions` 和 `list_testcases` 表示已连接。可以发送「列出我有权访问的测试项目」，确认能读到授权项目。

若要在 PowerShell 中独立验证工具列表，运行以下命令。地址填写完整的 `/mcp` URL。

```powershell
$mcpUrl = Read-Host '输入完整 MCP 地址'
$secret = Read-Host '输入外部 API Key' -AsSecureString
$key = [System.Net.NetworkCredential]::new('', $secret).Password
$headers = @{
    Authorization = "Bearer $key"
    Accept = 'application/json, text/event-stream'
    'MCP-Protocol-Version' = '2025-06-18'
}
$body = '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
$result = Invoke-RestMethod -Uri $mcpUrl -Method Post -Headers $headers -ContentType 'application/json' -Body $body
$result.result.tools | Select-Object name, description
```

## 按任务查询

### 查某个版本的用例

在提问中写明项目名、库、版本名和筛选条件。将示例里的项目及版本换成平台中的实际名称。

```text
查询智能焊接系统执行库 v2.0.0 中所有待执行的 P0 用例，列出用例 ID、模块和标题。请读取所有分页。
```

客户端可先用 `list_projects` 确认 `project_id`，再用 `list_versions` 找到 `version_id`，最后调用 `list_testcases`。工具调用参数示例如下，其中 ID 需要替换。

```json
{
  "project_id": 100,
  "library": "dev_library",
  "version_id": 200,
  "execution_state": "pending",
  "priority": "P0",
  "page_size": 100
}
```

`case_library` 表示基线库，`dev_library` 表示执行库。列表默认每页 20 条，可设置 1–100 条。读取完整结果时，保留原有筛选和页大小，把 `next_cursor` 传回 `cursor`，直至 `next_cursor` 为 `null`。

### 查看执行进度

```text
统计智能焊接系统执行库 v2.0.0 的当前负责人执行进度，列出各人的通过、失败、待执行、不适用用例数和完成率。
```

`get_assignee_summary` 传入 `project_id` 和 `version_id`，库固定为执行库。汇总按当前负责人归组，实际操作人和执行时间无法从这份结果确定。

## 工具参考

| 工具 | 用途与关键参数 |
| --- | --- |
| `list_projects` | 发现当前 Key 授权的项目。 |
| `list_case_types` | 按 `project_id` 查询用例类型，含停用的历史类型。 |
| `list_versions` | 按 `project_id`、`library` 查版本和用例数。 |
| `list_testcases` | 查用例列表。可按状态、当前负责人、优先级、类型、执行方式和模块筛选。 |
| `get_testcase` | 查一条用例正文，需要 `project_id`、`library`、`version_id` 和 `case_id`。 |
| `list_comments`、`list_logs` | 查评论和变更记录，可用 `testcase_id` 筛选。 |
| `get_statistics` | 查用例总数，可按状态、优先级、类型或模块分组。 |
| `get_assignee_summary` | 查执行库当前负责人汇总，可按 `module`、`type_code` 筛选。 |

`list_testcases`、评论、日志和统计可以同时省略 `library`、`version_id`，查询未归版本用例。用例正文完整返回，附件不在返回范围内。需要定时同步外部数据时，参见 [API 文档中的同步说明](../docs/external-testcase-api.md#同步到本地)。

## 排查连接问题

| 现象 | 怎么处理 |
| --- | --- |
| `401` 或 `external_api_key_required` | 检查客户端是否为 MCP 请求传递了 `Authorization`，并确认外部 Key 有效。 |
| `403` | 若查询某个项目时出现，联系管理员核对 Key 的项目授权。 |
| `404` | 核对服务地址末尾的 `/mcp`，查询用例时再核对项目、库和版本的归属。 |
| `429` | 稍后重试。每次工具调用包含 Key 验证和实际查询，各会计入外部 API 限流。 |
| `503 upstream_unavailable` | 请管理员确认 MCP 服务能访问外部 API，且 Django 后端已完成迁移。 |
| 响应是网页，或者提示飞书登录 | 核对域名、端口和 `/mcp` 代理是否指向本平台 MCP 服务。 |

## 部署

已拿到能访问的 MCP 地址时，可直接按本页「开始接入」配置。以下仅用于管理员部署服务。

### 独立 HTTPS 部署

在仓库根目录创建独立 Python 环境并启动 MCP。以下示例用于 Linux，Windows 局域网可使用[一键启动脚本](../docs/mcp-windows-lan-deployment.md)。

```bash
python -m venv .venv-mcp
.venv-mcp/bin/pip install -r mcp_bridge/requirements.txt
TESTCASE_API_BASE_URL=http://127.0.0.1:8000/api/external/v1 \
MCP_PUBLIC_HOST=mcp.example.com \
.venv-mcp/bin/python -m mcp_bridge.server
```

部署到同一台机器时，API 默认地址为 `http://127.0.0.1:8000/api/external/v1`，MCP 默认监听 `127.0.0.1:8001`。当上游 API 在另一台机器时使用 HTTPS，监听地址和端口可用 `MCP_BIND_HOST`、`MCP_PORT` 调整。客户端统一走 HTTPS 反向代理。

在 Nginx 的 HTTPS 站点中将 `/mcp` 代理到 MCP 服务，并转发 `Host` 和 `Authorization`。示例适用于默认 HTTPS 端口。

```nginx
location = /mcp {
    proxy_pass http://127.0.0.1:8001/mcp;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header Authorization $http_authorization;
    proxy_buffering off;
}
```

`MCP_PUBLIC_HOST` 填入口的 Host，含非默认端口时须与代理转发的 Host 一致。可信局域网的私有 IP 使用 HTTP 时，还需显式设置与之匹配的 `MCP_PUBLIC_ORIGIN`。代理日志应避免记录 `Authorization`。

### 服务端自检

```bash
.venv-mcp/bin/python -m unittest mcp_bridge.tests -v
```

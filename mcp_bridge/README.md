# 测试用例平台 MCP Server

这个独立服务把现有的[外部只读 API](../docs/external-testcase-api.md)提供给远程 AI Agent。它不连接业务数据库，也不修改现有页面、AI 助手或业务接口。每个 Agent 使用自己的一把项目级外部 API Key；服务在每次 MCP 请求时向外部 API 验证 Key，并将同一把 Key 传给实际查询。因此项目授权、停用/过期、审计和限流仍由现有 API 决定。

## 能力范围

| MCP 工具 | 内容 |
| --- | --- |
| `list_projects`、`list_case_types`、`list_versions` | 发现授权项目、项目用例类型、基线库/执行库版本。 |
| `list_testcases`、`get_testcase` | 按项目、库、版本读取完整用例；支持状态、负责人、优先级、类型、执行方式、模块筛选。 |
| `list_comments`、`list_logs` | 查询评论和变更记录。 |
| `get_statistics`、`get_assignee_summary` | 用例分组统计、执行库按当前负责人汇总。 |

`list_testcases`、评论、日志及发现类工具都返回现有 API 的 `next_cursor`。Agent 传回同一筛选条件和 `cursor`，直到 `next_cursor` 为 `null`，即可读完所有页。单条用例正文不会由 MCP 服务裁剪；附件不返回。`get_assignee_summary` 中的“负责人”是当前负责人，不代表实际操作人。

## 部署

若平台部署在 Windows 局域网地址 `http://192.168.16.194:5173/`，可直接使用[Windows 局域网部署说明与一键启动脚本](../docs/mcp-windows-lan-deployment.md)，通过同一地址的 `/mcp` 接入。以下是独立 HTTPS 入口的通用部署方式。

在仓库根目录使用独立 Python 环境安装，避免改动 Django 后端依赖：

```bash
python -m venv .venv
.venv/bin/pip install -r mcp_bridge/requirements.txt
TESTCASE_API_BASE_URL=http://127.0.0.1:8000/api/external/v1 \
MCP_PUBLIC_HOST=mcp.example.com \
.venv/bin/python -m mcp_bridge.server
```

Windows 将 `.venv/bin/` 换成 `.venv\Scripts\`，并按 PowerShell 语法设置环境变量。`TESTCASE_API_BASE_URL` 默认指向本机 `http://127.0.0.1:8000/api/external/v1`；若后端位于其他机器，必须使用 HTTPS。MCP 服务默认仅监听 `127.0.0.1:8001`，可用 `MCP_BIND_HOST`、`MCP_PORT` 修改。公网入口应由现有反向代理提供 HTTPS，不要直接对外开放 8001 端口。

反向代理需原样转发 `Host` 和 `Authorization` 请求头，并将 `/mcp` 转发至 `http://127.0.0.1:8001/mcp`。例如 Nginx 的 HTTPS 站点内：

```nginx
location = /mcp {
    proxy_pass http://127.0.0.1:8001/mcp;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header Authorization $http_authorization;
    proxy_buffering off;
}
```

将 `MCP_PUBLIC_HOST` 设为 HTTPS 入口的域名（不带协议和路径）；SDK 会仅接受配置的域名和本机 Host。若代理的 `Host` 含端口，配置值也须与其一致。可信局域网内使用私有 IP 的 HTTP 地址时，还须显式设置 `MCP_PUBLIC_ORIGIN=http://私有IP:端口`；公网 IP 的 HTTP Origin 会被拒绝。反向代理日志不要记录 `Authorization`。MCP 传输为 Streamable HTTP，地址如 `https://mcp.example.com/mcp`。

## Agent 接入

按[外部 API 文档](../docs/external-testcase-api.md#部署与开通)为每个 Agent 分别创建 Key，并只授权所需项目。在支持自定义 HTTP 请求头的 MCP 客户端中配置：

```text
URL: https://mcp.example.com/mcp
Authorization: Bearer <该 Agent 的外部 API Key>
```

此接入方式使用现有 API Key，不提供 OAuth 登录流程；客户端必须支持为远程 MCP 请求设置 `Authorization` 请求头。不要将 Key 放在 URL、提示词或前端代码中。Key 被停用或轮换后，下一次 MCP 请求即会重新验证。

可用以下协议请求检查工具是否可见：

```bash
curl https://mcp.example.com/mcp \
  -H 'Authorization: Bearer <外部 API Key>' \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H 'MCP-Protocol-Version: 2025-06-18' \
  --data '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

每次 MCP 工具调用包含一次 Key 验证和一次实际外部 API 查询，会消耗约两次现有 API 限流额度；可按实际并发调整后端 `EXTERNAL_API_RATE_LIMIT_PER_MINUTE`。服务端不缓存 Key 或业务结果。

本地验证：`python -m unittest mcp_bridge.tests -v`。

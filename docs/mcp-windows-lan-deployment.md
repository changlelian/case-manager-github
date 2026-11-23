# Windows 局域网部署 MCP（192.168.16.194:5173）

本说明适用于测试用例平台已经在 Windows 服务器 `192.168.16.194` 运行、前端使用 Vite `5173`、Django 后端使用本机 `8000` 的情况。MCP 独立运行在本机 `8011`，由 Vite 将 `/mcp` 转发过去。原有页面和 `/api` 路由照常使用。

| 用途 | 地址 |
| --- | --- |
| 平台页面 | `http://192.168.16.194:5173/` |
| MCP（Streamable HTTP） | `http://192.168.16.194:5173/mcp` |
| MCP 服务本机地址 | `http://127.0.0.1:8011/mcp` |

`8001` 在这台服务器上已被其他服务占用，因此脚本使用 `8011`。MCP 不使用飞书登录，身份凭证是项目级外部 API Key。`5173` 上的 `/mcp` 是协议接口，不是浏览器页面。

## 一、更新代码与准备环境

1. 将包含 `frontend/vite.config.js`、`mcp_bridge/`、`start_mcp_lan.bat` 和 `start_all_with_mcp.bat` 的代码更新到服务器。命令在**仓库根目录**执行。
2. 服务器应已安装 Python、Node.js，并能正常启动现有后端和前端。首次部署 v3.2.0 时，在后端执行 `python manage.py migrate`；已有后端虚拟环境时使用该环境的 Python。
3. 若前端尚未安装依赖，在 `frontend` 目录运行 `npm install`。
4. **重启当前 Vite 前端进程一次**，让新增的 `/mcp` 代理规则生效。旧进程继续运行时，`/mcp` 可能返回前端 HTML 页面。

脚本会自行创建专用的 `.venv-mcp` 并安装 `mcp_bridge/requirements.txt`。它不会保存或生成 API Key。

## 二、一键启动

- **前后端已在运行：**双击仓库根目录的 `start_mcp_lan.bat`，只启动 MCP。首次启动会安装依赖，需能访问 Python 包源。
- **前后端均已停止：**双击 `start_all_with_mcp.bat`。它调用现有 `start_project.bat`，分别打开后端和前端窗口，再在当前窗口启动 MCP。

全量启动脚本同时为后端设置 `FRONTEND_URL=http://192.168.16.194:5173`，供通知里的用例 ID 链接使用。若只启动 `start_project.bat`，请在启动后端前自行设置 `FRONTEND_URL`；修改服务器地址后也要同步修改此值。

保持这些命令窗口打开；关闭 MCP 窗口会停止 MCP 服务。不要在前后端已经运行时再次双击全量启动脚本，以免端口重复。若服务器的 IP 或端口改变，修改 `start_mcp_lan.bat` 内的 `MCP_PUBLIC_HOST`、`MCP_PUBLIC_ORIGIN`，以及 `frontend/vite.config.js` 中的 MCP 代理目标；改完后重启相应进程。

脚本使用的设置如下：

```text
TESTCASE_API_BASE_URL=http://127.0.0.1:8000/api/external/v1
MCP_BIND_HOST=127.0.0.1
MCP_PORT=8011
MCP_PUBLIC_HOST=192.168.16.194:5173
MCP_PUBLIC_ORIGIN=http://192.168.16.194:5173
```

MCP 仅监听服务器本机；局域网访问统一经过现有的 `5173` 端口。无需开放 `8011` 防火墙入站端口。

## 三、创建 Agent 专用 API Key

管理员先调用 `POST /api/auth/token/` 获取后台 JWT，再用该 JWT 创建外部 Key：

```http
POST /api/external-admin/v1/keys
Authorization: Bearer <管理员 JWT>
Content-Type: application/json

{"name":"MCP Agent","project_ids":[实际项目 ID]}
```

在服务器本机请求时，以上路径前加 `http://127.0.0.1:8000`。`project_ids` 用服务器上真实存在且需要授权的项目 ID。响应里的 `token` 只出现一次，单独保存；后台登录 JWT 不能代替这个 Key。管理接口和轮换方式见[外部 API 文档](external-testcase-api.md#部署与开通)。

## 四、验证与接入

在服务器 PowerShell 中执行：

```powershell
curl.exe -i http://127.0.0.1:8011/mcp
curl.exe -i http://192.168.16.194:5173/mcp
```

两者不带 Key 时都应返回 `401`，响应中有 `external_api_key_required`。随后在支持自定义请求头的 MCP 客户端中配置：

```text
传输：Streamable HTTP
URL：http://192.168.16.194:5173/mcp
Authorization：Bearer <Agent 的外部 API Key>
```

可用以下 PowerShell 请求验证工具列表（不要把真实 Key 写进脚本或提交到 Git）：

```powershell
$key = Read-Host '输入外部 API Key'
$headers = @{
    Authorization = "Bearer $key"
    Accept = 'application/json, text/event-stream'
    'MCP-Protocol-Version' = '2025-06-18'
}
$body = '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
Invoke-RestMethod -Uri 'http://192.168.16.194:5173/mcp' -Method Post `
    -Headers $headers -ContentType 'application/json' -Body $body
```

成功时响应包含 `list_projects`、`list_versions`、`list_testcases` 等工具。若返回 `upstream_unavailable`，检查 Django 的 `127.0.0.1:8000` 及数据库迁移；若返回前端 HTML，重启 Vite；若返回“请先使用飞书登录”，说明请求到了其他服务，不是本项目 MCP。

## 使用范围

此配置通过 **HTTP 在可信局域网内传输 API Key**，适合当前局域网部署。若 AI Agent 在公网或其他网络，私有地址 `192.168.16.194` 无法直接访问；应改用可到达的域名、受信任的 HTTPS 证书和反向代理，并按 [MCP 通用部署说明](../mcp_bridge/README.md#部署)配置。不要把 `8011` 直接暴露到公网。

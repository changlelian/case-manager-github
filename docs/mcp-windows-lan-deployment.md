# Windows 局域网部署 MCP

在 Windows 上把现有 Vite 前端作为统一入口时，可以使用仓库的启动脚本。下表用 `192.168.16.194` 举例，服务器地址变化后请替换为实际地址。

| 用途 | 示例地址 |
| --- | --- |
| 平台页面 | `http://192.168.16.194:5173/` |
| MCP 客户端连接 | `http://192.168.16.194:5173/mcp` |
| MCP 在服务器上的监听 | `http://127.0.0.1:8011/mcp` |

## 准备和启动

1. 确认 Windows 服务器装有 Python 和 Node.js，并能正常运行前端和 Django 后端。部署更新后，先到后端目录执行 `python manage.py migrate`，再重启前端使 `/mcp` 代理规则生效。
2. 在仓库根目录运行适合当前状态的脚本。首次启动会创建 `.venv-mcp` 并安装依赖。
3. 保持 MCP 命令窗口打开。从客户端连接时填写前端地址的 `/mcp` 路径。

| 当前状态 | 运行脚本 |
| --- | --- |
| 前端和后端都在运行 | `start_mcp_lan.bat` |
| 前端和后端都已停止 | `start_all_with_mcp.bat` |

```powershell
# 前端和后端都在运行时，从仓库根目录执行这一条
.\start_mcp_lan.bat
```

```powershell
# 要从头启动前端、后端和 MCP 时，改用这一条
.\start_all_with_mcp.bat
```

全量启动脚本会设置通知链接使用的 `FRONTEND_URL`。如果服务器地址变更，也要更新这个设置。

## 核对地址和转发

服务器 IP 或端口变化时，调整 `start_mcp_lan.bat` 的 Host 与 Origin，并同步更新 `frontend/vite.config.js` 的 MCP 代理目标。当前脚本配置如下。

```text
TESTCASE_API_BASE_URL=http://127.0.0.1:8000/api/external/v1
MCP_BIND_HOST=127.0.0.1
MCP_PORT=8011
MCP_PUBLIC_HOST=192.168.16.194:5173
MCP_PUBLIC_ORIGIN=http://192.168.16.194:5173
```

重启相关进程后，从服务器执行下面的命令。不带 Key 时，两处返回 `401 external_api_key_required` 说明请求已到达 MCP。需要验证鉴权和工具列表时，按 [验证连接](../mcp_bridge/README.md#验证连接) 操作。

```powershell
curl.exe -i http://127.0.0.1:8011/mcp
curl.exe -i http://192.168.16.194:5173/mcp
```

`8011` 只需在服务器本机监听。HTTP 方式适用于可信局域网，跨网络访问时按 [MCP 部署说明](../mcp_bridge/README.md#部署) 配置可达的 HTTPS 地址。

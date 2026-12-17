"""Remote, read-only MCP adapter for the existing external test case API."""

import contextvars
import ipaddress
import os
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlparse

import httpx
import uvicorn
from mcp.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import Tool
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.routing import Route


_token = contextvars.ContextVar("mcp_external_api_key")
_LIBRARIES = ["case_library", "dev_library"]


def _api_base_url() -> str:
    value = os.getenv("TESTCASE_API_BASE_URL", "http://127.0.0.1:8000/api/external/v1").rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.query or parsed.fragment:
        raise ValueError("TESTCASE_API_BASE_URL must be an absolute HTTP(S) URL")
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Remote TESTCASE_API_BASE_URL must use HTTPS")
    return value


def _public_origin(public_host: str) -> str | None:
    """Allow an explicit HTTP origin only for a configured private LAN IP."""
    configured = os.getenv("MCP_PUBLIC_ORIGIN", "").strip()
    if not configured:
        return f"https://{public_host}" if public_host else None
    parsed = urlparse(configured)
    if (not public_host or parsed.netloc.lower() != public_host.lower()
            or parsed.scheme not in {"http", "https"}
            or parsed.path or parsed.params or parsed.query or parsed.fragment
            or parsed.username or parsed.password):
        raise ValueError("MCP_PUBLIC_ORIGIN must match MCP_PUBLIC_HOST without a path")
    if parsed.scheme == "http":
        try:
            address = ipaddress.ip_address(parsed.hostname or "")
        except ValueError as exc:
            raise ValueError("HTTP MCP_PUBLIC_ORIGIN requires a private LAN IP") from exc
        if not address.is_private:
            raise ValueError("HTTP MCP_PUBLIC_ORIGIN requires a private LAN IP")
    return configured


class ExternalAPIError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(f"{code}: {message} (HTTP {status})")
        self.status = status
        self.code = code


async def _get(path: str, params: dict[str, Any] | None = None, *, token: str | None = None) -> dict[str, Any]:
    key = token if token is not None else _token.get()
    async with httpx.AsyncClient(timeout=30, follow_redirects=False, trust_env=False) as client:
        response = await client.get(
            f"{_api_base_url()}/{path.lstrip('/')}",
            params={name: value for name, value in (params or {}).items() if value is not None},
            headers={"Authorization": f"Bearer {key}"},
        )
    if response.status_code != 200:
        try:
            error = response.json().get("error", {})
            code = error.get("code", "upstream_error")
            message = error.get("message", "查询失败")
        except (ValueError, AttributeError):
            code, message = "upstream_error", "查询失败"
        raise ExternalAPIError(response.status_code, code, message)
    return response.json()


def _scope(args: dict[str, Any]) -> str:
    project_id = args["project_id"]
    library, version_id = args.get("library"), args.get("version_id")
    if (library is None) != (version_id is None):
        raise ValueError("library 和 version_id 须同时提供，或同时省略")
    if library is None:
        return f"projects/{project_id}/unversioned"
    return f"projects/{project_id}/libraries/{library}/versions/{version_id}"


def _page(args: dict[str, Any]) -> dict[str, Any]:
    return {"page_size": args.get("page_size", 20), "cursor": args.get("cursor")}


def _named_page(args: dict[str, Any]) -> dict[str, Any]:
    return {**_page(args), "name": args.get("name"), "status": args.get("status")}


_ID = {"type": "integer", "minimum": 1}
_LIBRARY = {"type": "string", "enum": _LIBRARIES}
_PAGE = {"page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20}, "cursor": {"type": "string"}}
_SCOPE = {"project_id": _ID, "library": _LIBRARY, "version_id": _ID}
_NAME = {"type": "string", "description": "按名称进行包含匹配"}


def _tool(name: str, description: str, properties: dict[str, Any], required: list[str]) -> Tool:
    return Tool(name=name, description=description, inputSchema={
        "type": "object", "properties": properties, "required": required,
        "additionalProperties": False,
    })


TOOLS = [
    _tool("list_projects", "按名称或状态列出 API Key 获授权的项目。",
          {"name": _NAME, "status": {"type": "string", "enum": ["active", "archived"]}, **_PAGE}, []),
    _tool("get_project", "查看项目详情、负责人、所属部门和项目日期。", {"project_id": _ID}, ["project_id"]),
    _tool("list_project_members", "查看指定项目的成员 ID 和显示名称。", {"project_id": _ID, **_PAGE}, ["project_id"]),
    _tool("list_case_types", "列出用例类型，含停用类型。省略 project_id 时返回全部获授权项目的类型。",
          {"project_id": _ID, **_PAGE}, []),
    _tool("get_case_type", "查看指定项目的用例类型详情。",
          {"project_id": _ID, "case_type_id": _ID}, ["project_id", "case_type_id"]),
    _tool("list_versions", "按项目、库、名称或状态查询获得授权的版本。case_library 为基线库，dev_library 为执行库。",
          {"project_id": _ID, "library": _LIBRARY, "name": _NAME,
           "status": {"type": "string", "enum": ["planned", "active", "released", "archived"]}, **_PAGE}, []),
    _tool("get_version", "查看版本详情和当前用例数。", _SCOPE, ["project_id", "library", "version_id"]),
    _tool("get_library_totals", "查全部、基线库、执行库和未归版本的有效用例数量。可限定一个获授权项目。",
          {"project_id": _ID}, []),
    _tool("list_testcases", "按项目、库和版本列出完整用例。省略库和版本可查询未归版本用例；使用 next_cursor 读取全部页。",
          {**_SCOPE, "title": {"type": "string"}, "test_item": {"type": "string"},
           "status": {"type": "string"}, "assignee_id": _ID,
           "execution_state": {"type": "string", "enum": ["completed", "pending"]},
           "execution_method": {"type": "string", "enum": ["manual", "automated"]},
           "priority": {"type": "string", "enum": ["P0", "P1", "P2", "P3"]},
           "type_code": {"type": "string"}, "module": {"type": "string"}, **_PAGE}, ["project_id"]),
    _tool("get_testcase", "查看完整用例详情。查询未归版本用例时同时省略库和版本。",
          {**_SCOPE, "case_id": _ID}, ["project_id", "case_id"]),
    _tool("list_testcase_attachments", "查用例附件编号、名称、大小和上传时间。",
          {**_SCOPE, "case_id": _ID, **_PAGE}, ["project_id", "case_id"]),
    _tool("read_testcase_attachment", "读取附件的一段 Base64 内容。根据 next_offset 继续，直到为 null。",
          {**_SCOPE, "case_id": _ID, "attachment_id": _ID, "offset": {"type": "integer", "minimum": 0},
           "limit": {"type": "integer", "minimum": 1, "maximum": 32768}}, ["project_id", "case_id", "attachment_id"]),
    _tool("list_comments", "读取用例评论。可指定 testcase_id；列表使用 next_cursor 翻页。",
          {**_SCOPE, "testcase_id": _ID, **_PAGE}, ["project_id"]),
    _tool("list_logs", "读取用例变更记录。可指定 testcase_id；列表使用 next_cursor 翻页。",
          {**_SCOPE, "testcase_id": _ID, **_PAGE}, ["project_id"]),
    _tool("get_statistics", "统计项目指定库版本或未归版本的用例总量，可按状态、优先级、类型、模块分组。",
          {**_SCOPE, "group_by": {"type": "string", "enum": ["status", "priority", "type", "module"]}}, ["project_id"]),
    _tool("get_module_statistics", "按模块查询分配情况、执行状态计数和当前负责人名单。", _SCOPE, ["project_id"]),
    _tool("get_assignee_summary", "执行库按当前负责人统计通过、失败、待执行、不适用及完成率。当前负责人不等于实际操作人。",
          {"project_id": _ID, "version_id": _ID, "module": {"type": "string"}, "type_code": {"type": "string"},
           "priority": {"type": "string", "enum": ["P0", "P1", "P2", "P3"]}},
          ["project_id", "version_id"]),
    _tool("sync_testcases", "按范围读取全量或增量用例、备注和变更记录。cursor 可传 next_cursor 或 sync_cursor。",
          {**_SCOPE, **_PAGE}, ["project_id"]),
]


async def _call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    project_id = args.get("project_id")
    project_path = f"projects/{project_id}"
    if name == "list_projects":
        return await _get("projects", _named_page(args))
    if name == "get_project":
        return await _get(project_path)
    if name == "list_project_members":
        return await _get(f"{project_path}/members", _page(args))
    if name == "list_case_types":
        path = f"{project_path}/case-types" if project_id is not None else "case-types"
        return await _get(path, _page(args))
    if name == "get_case_type":
        return await _get(f"{project_path}/case-types/{args['case_type_id']}")
    if name == "list_versions":
        library = args.get("library")
        if project_id is not None and library is not None:
            return await _get(f"{project_path}/libraries/{library}/versions", _named_page(args))
        return await _get("versions", {**_named_page(args), "project_id": project_id, "library": library})
    if name == "get_version":
        return await _get(_scope(args))
    if name == "get_library_totals":
        return await _get(f"{project_path}/library-totals" if project_id is not None else "library-totals")
    if name == "get_module_statistics":
        return await _get(f"{_scope(args)}/module-statistics")
    if name == "sync_testcases":
        return await _get(f"{_scope(args)}/sync", _page(args))
    if name in {"list_testcase_attachments", "read_testcase_attachment"}:
        path = f"{_scope(args)}/testcases/{args['case_id']}/attachments"
        if name == "list_testcase_attachments":
            return await _get(path, _page(args))
        return await _get(f"{path}/{args['attachment_id']}/content", {
            "offset": args.get("offset"), "limit": args.get("limit"),
        })
    if name == "get_assignee_summary":
        path = f"projects/{args['project_id']}/libraries/dev_library/versions/{args['version_id']}/assignee-summary"
        return await _get(path, {key: args.get(key) for key in ("module", "type_code", "priority")})
    if name in {"list_testcases", "get_testcase", "list_comments", "list_logs", "get_statistics"}:
        base = _scope(args)
        if name == "get_testcase":
            return await _get(f"{base}/testcases/{args['case_id']}")
        if name == "get_statistics":
            return await _get(f"{base}/statistics", {"group_by": args.get("group_by")})
        if name == "list_testcases":
            params = {**_page(args), **{key: args.get(key) for key in (
                "title", "test_item", "status", "assignee_id", "execution_state", "execution_method",
                "priority", "type_code", "module")}}
            return await _get(f"{base}/testcases", params)
        resource = "comments" if name == "list_comments" else "logs"
        return await _get(f"{base}/{resource}", {**_page(args), "testcase_id": args.get("testcase_id")})
    raise ValueError("未知工具")


class APIKeyMiddleware:
    """Authenticate every MCP HTTP request with the caller's own API Key."""

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        authorization = headers.getlist("authorization")
        parts = authorization[0].split() if len(authorization) == 1 else []
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
            await JSONResponse({"error": "external_api_key_required"}, status_code=401,
                               headers={"Cache-Control": "no-store"})(scope, receive, send)
            return
        key = parts[1]
        try:
            # The existing API checks revocation, expiry and rate limits. No positive cache.
            await _get("projects", {"page_size": 1}, token=key)
        except ExternalAPIError as exc:
            status = exc.status if exc.status in {401, 429} else 503
            await JSONResponse({"error": exc.code if status != 503 else "upstream_unavailable"},
                               status_code=status, headers={"Cache-Control": "no-store"})(scope, receive, send)
            return
        except (httpx.HTTPError, ValueError):
            await JSONResponse({"error": "upstream_unavailable"}, status_code=503,
                               headers={"Cache-Control": "no-store"})(scope, receive, send)
            return
        context_token = _token.set(key)
        try:
            await self.app(scope, receive, send)
        finally:
            _token.reset(context_token)


class MCPHTTPApp:
    def __init__(self, manager: StreamableHTTPSessionManager):
        self.manager = manager

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        await self.manager.handle_request(scope, receive, send)


def create_app() -> APIKeyMiddleware:
    _api_base_url()  # Reject unsafe upstream settings at startup.
    public_host = os.getenv("MCP_PUBLIC_HOST", "").strip()
    if public_host and ("/" in public_host or "://" in public_host):
        raise ValueError("MCP_PUBLIC_HOST must be a hostname without scheme or path")
    hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    origins = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]
    if public_host:
        hosts.append(public_host)
    public_origin = _public_origin(public_host)
    if public_origin:
        origins.append(public_origin)
    server = Server("测试用例平台", instructions="只读查询。先列项目与版本，再按明确范围查询；列表沿 next_cursor 翻页直到为空。")

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        return TOOLS

    @server.call_tool()
    async def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return await _call_tool(name, arguments)

    manager = StreamableHTTPSessionManager(
        app=server, stateless=True, json_response=True,
        security_settings=TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins),
    )

    @asynccontextmanager
    async def lifespan(_app: Starlette):
        async with manager.run():
            yield

    starlette_app = Starlette(routes=[Route("/mcp", endpoint=MCPHTTPApp(manager))], lifespan=lifespan)
    return APIKeyMiddleware(starlette_app)


app = create_app()


if __name__ == "__main__":
    uvicorn.run(app, host=os.getenv("MCP_BIND_HOST", "127.0.0.1"),
                port=int(os.getenv("MCP_PORT", "8001")), proxy_headers=False)

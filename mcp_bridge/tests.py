"""Protocol and isolation checks for the independent MCP adapter."""

import asyncio
import os
import socket
import unittest
from unittest.mock import AsyncMock, patch

import httpx
import uvicorn

from mcp_bridge import server as bridge


class MCPBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_unauthenticated_discovery_is_rejected(self):
        app = bridge.create_app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
            response = await client.post("http://localhost/mcp", json={"jsonrpc": "2.0", "method": "tools/list", "id": 1})
        self.assertEqual(response.status_code, 401)

    async def test_distinct_keys_scope_tools_and_preserve_cursor(self):
        async def fake_get(path, params=None, *, token=None):
            key = token or bridge._token.get()
            if key == "revoked":
                raise bridge.ExternalAPIError(401, "authentication_failed", "失效")
            project_id = 1 if key == "agent-one" else 2
            if path == "projects":
                return {"data": [{"id": project_id}], "next_cursor": None}
            if path != f"projects/{project_id}" and not path.startswith(f"projects/{project_id}/"):
                raise bridge.ExternalAPIError(403, "project_forbidden", "无权限")
            return {"data": [{"id": 500, "title": "完整用例内容"}], "next_cursor": "second-page", "query": params}

        app = bridge.create_app()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        web = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                                            log_level="error", access_log=False))
        server_task = asyncio.create_task(web.serve())

        async def wait_for_start():
            while not web.started:
                if server_task.done():
                    raise RuntimeError("MCP server failed to start")
                await asyncio.sleep(0.02)

        await asyncio.wait_for(wait_for_start(), 5)

        async def query(key, project_id):
            headers = {"Authorization": f"Bearer {key}", "Accept": "application/json, text/event-stream",
                       "MCP-Protocol-Version": "2025-06-18"}
            async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
                async def rpc(method, params=None, request_id=1):
                    response = await client.post(f"http://127.0.0.1:{port}/mcp", headers=headers,
                        json={"jsonrpc": "2.0", "method": method, "params": params or {}, "id": request_id})
                    self.assertEqual(response.status_code, 200, response.text)
                    return response.json()["result"]

                tools = await rpc("tools/list")
                self.assertTrue({
                    "get_project", "list_project_members", "get_version", "get_case_type",
                    "get_library_totals", "get_module_statistics", "sync_testcases",
                    "list_testcase_attachments", "read_testcase_attachment",
                }.issubset({tool["name"] for tool in tools["tools"]}))
                projects = await rpc("tools/call", {"name": "list_projects", "arguments": {}}, 2)
                self.assertEqual(projects["structuredContent"]["data"][0]["id"], project_id)
                cases = await rpc("tools/call", {"name": "list_testcases", "arguments": {"project_id": project_id,
                    "library": "dev_library", "version_id": 10, "page_size": 20, "cursor": "first-page"}}, 3)
                self.assertFalse(cases["isError"])
                self.assertEqual(cases["structuredContent"]["next_cursor"], "second-page")
                self.assertEqual(cases["structuredContent"]["query"]["cursor"], "first-page")
                detail = await rpc("tools/call", {"name": "get_project", "arguments": {"project_id": project_id}}, 5)
                self.assertFalse(detail["isError"])
                denied = await rpc("tools/call", {"name": "get_statistics", "arguments": {"project_id": 3}}, 4)
                self.assertTrue(denied["isError"])

        try:
            with patch.object(bridge, "_get", side_effect=fake_get):
                await query("agent-one", 1)
                await query("agent-two", 2)
                async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
                    rejected = await client.post(f"http://127.0.0.1:{port}/mcp", headers={"Authorization": "Bearer revoked"},
                                                 json={"jsonrpc": "2.0", "method": "tools/list", "id": 1})
                self.assertEqual(rejected.status_code, 401)
        finally:
            web.should_exit = True
            await asyncio.wait_for(server_task, 5)

    async def test_management_queries_forward_their_scopes_and_cursor(self):
        project = {"project_id": 1}
        scope = {**project, "library": "dev_library", "version_id": 10}
        version_path = "projects/1/libraries/dev_library/versions/10"
        calls = [
            ("list_versions", {**project, "name": "1.0"}, "versions", {"project_id": 1, "name": "1.0", "page_size": 20}),
            ("get_project", project, "projects/1", {}),
            ("list_project_members", {**project, "cursor": "page"}, "projects/1/members", {"page_size": 20, "cursor": "page"}),
            ("list_case_types", {}, "case-types", {"page_size": 20}),
            ("get_case_type", {**project, "case_type_id": 7}, "projects/1/case-types/7", {}),
            ("get_version", scope, version_path, {}),
            ("get_library_totals", {}, "library-totals", {}),
            ("get_library_totals", project, "projects/1/library-totals", {}),
            ("get_module_statistics", scope, f"{version_path}/module-statistics", {}),
            ("sync_testcases", {**scope, "cursor": "delta"}, f"{version_path}/sync", {"page_size": 20, "cursor": "delta"}),
            ("get_testcase", {**project, "case_id": 5}, "projects/1/unversioned/testcases/5", {}),
            ("list_testcase_attachments", {**scope, "case_id": 5}, f"{version_path}/testcases/5/attachments", {"page_size": 20}),
            ("read_testcase_attachment", {**scope, "case_id": 5, "attachment_id": 8, "offset": 32},
             f"{version_path}/testcases/5/attachments/8/content", {"offset": 32}),
        ]
        for tool, args, path, query in calls:
            with self.subTest(tool=tool), patch.object(bridge, "_get", new_callable=AsyncMock) as get:
                await bridge._call_tool(tool, args)
                get.assert_awaited_once()
                actual_path, *actual_params = get.await_args.args
                self.assertEqual(actual_path, path)
                params = actual_params[0] if actual_params else {}
                self.assertEqual({key: value for key, value in params.items() if value is not None}, query)

    def test_scope_requires_matching_library_and_version(self):
        with self.assertRaises(ValueError):
            bridge._scope({"project_id": 1, "library": "dev_library"})
        self.assertEqual(bridge._scope({"project_id": 1}), "projects/1/unversioned")

    def test_public_origin_allows_explicit_private_lan_http_only(self):
        with patch.dict(os.environ, {"MCP_PUBLIC_ORIGIN": "http://192.168.16.194:5173"}):
            self.assertEqual(bridge._public_origin("192.168.16.194:5173"),
                             "http://192.168.16.194:5173")
            with self.assertRaises(ValueError):
                bridge._public_origin("different.example.com")
        with patch.dict(os.environ, {"MCP_PUBLIC_ORIGIN": "http://8.8.8.8:5173"}):
            with self.assertRaises(ValueError):
                bridge._public_origin("8.8.8.8:5173")
        with patch.dict(os.environ, {"MCP_PUBLIC_ORIGIN": "http://192.168.16.194:5173/mcp"}):
            with self.assertRaises(ValueError):
                bridge._public_origin("192.168.16.194:5173")


if __name__ == "__main__":
    unittest.main()

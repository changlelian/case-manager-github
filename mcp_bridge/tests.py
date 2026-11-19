"""Protocol and isolation checks for the independent MCP adapter."""

import asyncio
import os
import socket
import unittest
from unittest.mock import patch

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
            if f"projects/{project_id}/" not in path:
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
                self.assertEqual(len(tools["tools"]), 9)
                projects = await rpc("tools/call", {"name": "list_projects", "arguments": {}}, 2)
                self.assertEqual(projects["structuredContent"]["data"][0]["id"], project_id)
                cases = await rpc("tools/call", {"name": "list_testcases", "arguments": {"project_id": project_id,
                    "library": "dev_library", "version_id": 10, "page_size": 20, "cursor": "first-page"}}, 3)
                self.assertFalse(cases["isError"])
                self.assertEqual(cases["structuredContent"]["next_cursor"], "second-page")
                self.assertEqual(cases["structuredContent"]["query"]["cursor"], "first-page")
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

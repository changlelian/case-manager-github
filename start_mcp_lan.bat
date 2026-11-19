@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "MCP_PY=%~dp0.venv-mcp\Scripts\python.exe"
if not exist "%MCP_PY%" (
    echo Creating a dedicated MCP Python environment...
    where py >nul 2>nul
    if errorlevel 1 (
        python -m venv .venv-mcp
    ) else (
        py -3 -m venv .venv-mcp
    )
    if errorlevel 1 goto :fail
)

echo Installing MCP dependencies...
"%MCP_PY%" -m pip install --disable-pip-version-check -r "mcp_bridge\requirements.txt"
if errorlevel 1 goto :fail

set "TESTCASE_API_BASE_URL=http://127.0.0.1:8000/api/external/v1"
set "MCP_BIND_HOST=127.0.0.1"
set "MCP_PORT=8011"
set "MCP_PUBLIC_HOST=192.168.16.194:5173"
set "MCP_PUBLIC_ORIGIN=http://192.168.16.194:5173"

echo MCP service: http://127.0.0.1:8011/mcp
echo LAN address through Vite: http://192.168.16.194:5173/mcp
echo Keep this window open while using MCP.
"%MCP_PY%" -m mcp_bridge.server
if errorlevel 1 goto :fail
exit /b 0

:fail
echo MCP failed to start. Check Python, dependencies and port 8011.
pause
exit /b 1

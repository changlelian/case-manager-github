@echo off
setlocal EnableExtensions
cd /d "%~dp0"

if not defined FRONTEND_URL set "FRONTEND_URL=http://192.168.16.194:5173"

echo Starting backend and frontend in separate windows...
call "%~dp0start_project.bat"
if errorlevel 1 goto :fail

echo Starting MCP in this window...
call "%~dp0start_mcp_lan.bat"
exit /b %errorlevel%

:fail
echo Failed to start the platform. Check the backend and frontend prerequisites.
pause
exit /b 1

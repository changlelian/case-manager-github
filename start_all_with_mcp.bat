@echo off
setlocal EnableExtensions
cd /d "%~dp0"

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

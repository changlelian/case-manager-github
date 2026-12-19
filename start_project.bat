@echo off
cd /d "%~dp0"
echo Starting Test Manager Project...

REM Check if venv exists
if exist ".\venv\Scripts\python.exe" (
    echo Using Virtual Environment...
    start "Backend Server" cmd /k ".\venv\Scripts\python backend\manage.py runserver"
) else (
    echo Virtual Environment not found. Using global python...
    start "Backend Server" cmd /k "cd backend && python manage.py runserver"
)

if exist ".runtime\Redis-8.12.2-Windows-x64-msys2\redis-server.exe" start "Redis" cmd /c start_cache.bat
start "Model Gateway" cmd /k start_gateway.bat
start "Frontend Server" cmd /k "cd frontend && npm run dev"

echo Services started in new windows.

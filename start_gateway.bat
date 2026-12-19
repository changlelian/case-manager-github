@echo off
cd /d "%~dp0"
setlocal
set "PY=python"
if exist "venv\Scripts\python.exe" set "PY=venv\Scripts\python.exe"
"%PY%" -m uvicorn vision_gateway:app --app-dir backend --host 127.0.0.1 --port 8001 --workers 1 --no-access-log

@echo off
cd /d "%~dp0"
setlocal
set "PY=python"
if exist "venv\Scripts\python.exe" set "PY=venv\Scripts\python.exe"
"%PY%" backend\windows_cache.py %*

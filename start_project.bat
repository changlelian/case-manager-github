@echo off
echo Starting Test Manager Project...

REM Check if venv exists
if exist ".\venv\Scripts\python.exe" (
    echo Using Virtual Environment...
    start "Backend Server" cmd /k ".\venv\Scripts\python backend\manage.py runserver"
) else (
    echo Virtual Environment not found. Using global python...
    start "Backend Server" cmd /k "cd backend && python manage.py runserver"
)

start "Frontend Server" cmd /k "cd frontend && npm run dev"

echo Services started in new windows.

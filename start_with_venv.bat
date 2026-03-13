@echo off
echo Starting Test Manager Project with Virtual Environment...

start "Backend Server" cmd /k ".\venv\Scripts\python backend\manage.py runserver"
start "Frontend Server" cmd /k "cd frontend && npm run dev"

echo Services started in new windows.

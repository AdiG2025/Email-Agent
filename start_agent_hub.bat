@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
start "" /b cmd /c "timeout /t 5 /nobreak >nul && start http://127.0.0.1:8000"
uvicorn main:app
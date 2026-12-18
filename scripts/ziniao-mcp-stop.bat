@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
set "PORT=17777"

cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Python .venv not found in this folder.
    pause
    exit /b 0
)

call ".venv\Scripts\python.exe" "scripts\ziniao_mcp_launcher.py" stop --port %PORT%
pause

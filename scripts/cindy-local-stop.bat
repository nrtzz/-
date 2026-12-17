@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
set "PORT=7777"

cd /d "%~dp0.."

if not exist ".venv\Scripts\vibe-seller.exe" (
    echo [INFO] Vibe Seller is not installed in this folder yet.
    pause
    exit /b 0
)

call ".venv\Scripts\vibe-seller.exe" stop --port %PORT%
pause

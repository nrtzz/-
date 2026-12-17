@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
set "PYTHONUTF8=1"
set "PORT=7777"

cd /d "%~dp0.."

if not exist ".venv\Scripts\vibe-seller.exe" (
    echo [INFO] First-time setup needed. Launching cindy-local-setup.bat ...
    call "%~dp0cindy-local-setup.bat"
    exit /b !errorlevel!
)

set "HOST=127.0.0.1"
set "BACKEND_PORT=%PORT%"
set "MAX_AGENT_CONCURRENCY=4"
set "VIBE_BROWSER_IDLE_S=1800"

call ".venv\Scripts\python.exe" "scripts\cindy_local_setup.py" wait --port %PORT% --timeout 1 >nul 2>&1
if !errorlevel! equ 0 (
    echo [OK] Local Vibe Seller is already running on http://127.0.0.1:%PORT%.
) else (
    echo [Start] Starting local Vibe Seller on http://127.0.0.1:%PORT% ...
    call ".venv\Scripts\vibe-seller.exe" start --host 127.0.0.1 --port %PORT%
    if !errorlevel! neq 0 (
        echo [ERROR] Failed to start Vibe Seller.
        pause
        exit /b 1
    )
    call ".venv\Scripts\python.exe" "scripts\cindy_local_setup.py" wait --port %PORT% --timeout 30
    if !errorlevel! neq 0 (
        pause
        exit /b 1
    )
)

call ".venv\Scripts\python.exe" "scripts\cindy_local_setup.py" card --port %PORT%
pause

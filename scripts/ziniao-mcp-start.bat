@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
set "PYTHONUTF8=1"
set "PORT=17777"

cd /d "%~dp0.."

echo.
echo ================================================================
echo   Cindy Direct Ziniao MCP - Local Launcher (127.0.0.1:%PORT%)
echo   Uses Cindy's OWN model (zero second AI, zero MCP token).
echo ================================================================
echo.

:: ---- Step 1: Lightweight Python venv (NO Node.js, NO Codex, NO frontend build) ----
if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating lightweight Python virtual environment...
    where uv >nul 2>&1
    if !errorlevel! equ 0 (
        call uv venv .venv --python 3.12 >nul 2>&1
        if !errorlevel! neq 0 call uv venv .venv
        if !errorlevel! neq 0 (
            echo [ERROR] Failed to create .venv via uv.
            pause
            exit /b 1
        )
        call uv pip install --python ".venv\Scripts\python.exe" -r requirements-ziniao-mcp.txt
        if !errorlevel! neq 0 (
            echo [INFO] Retrying with Tsinghua PyPI mirror...
            call uv pip install --python ".venv\Scripts\python.exe" -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements-ziniao-mcp.txt
        )
    ) else (
        where py >nul 2>&1
        if !errorlevel! equ 0 (
            call py -3 -m venv .venv
        ) else (
            where python >nul 2>&1
            if !errorlevel! equ 0 (
                call python -m venv .venv
            ) else (
                echo [ERROR] Python 3.11+ or uv not found.
                echo Install Python 3.12 ^(https://www.python.org/^) or uv ^(https://docs.astral.sh/uv/^) and re-run.
                pause
                exit /b 1
            )
        )
        if !errorlevel! neq 0 (
            echo [ERROR] Failed to create .venv.
            pause
            exit /b 1
        )
        call ".venv\Scripts\python.exe" -m pip install -r requirements-ziniao-mcp.txt
        if !errorlevel! neq 0 (
            echo [INFO] Retrying with Tsinghua PyPI mirror...
            call ".venv\Scripts\python.exe" -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements-ziniao-mcp.txt
        )
    )
    if !errorlevel! neq 0 (
        echo [ERROR] Failed to install Python dependencies.
        pause
        exit /b 1
    )
) else (
    echo [1/4] Python .venv already ready.
)

:: ---- Step 2: Sync latest ziniao-cindy-ops Skill into Cindy ----
echo [2/4] Syncing latest ziniao-cindy-ops Skill for Cindy...
call ".venv\Scripts\python.exe" "scripts\ziniao_mcp_launcher.py" install-skills

:: ---- Step 3: Ensure local Ziniao account (auto-reads existing DB if present) ----
echo [3/4] Checking local Ziniao account...
call ".venv\Scripts\python.exe" "scripts\ziniao_mcp_launcher.py" ensure-account %*
if !errorlevel! neq 0 (
    echo [ERROR] Ziniao account setup did not complete.
    pause
    exit /b 1
)

:: ---- Step 4: Start loopback MCP daemon & show 2-field Cindy card ----
echo [4/4] Starting local Ziniao MCP daemon on 127.0.0.1:%PORT% ...
call ".venv\Scripts\python.exe" "scripts\ziniao_mcp_launcher.py" start --port %PORT% --copy-url
if !errorlevel! neq 0 (
    pause
    exit /b 1
)

pause

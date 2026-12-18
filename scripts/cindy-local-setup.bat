@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
set "PYTHONUTF8=1"
set "PORT=7777"

cd /d "%~dp0.."

echo.
echo ================================================================
echo   Vibe Seller x Cindy - Local Per-Seat Setup (127.0.0.1:%PORT%)
echo   Each PC drives ONLY its own local Ziniao browser.
echo ================================================================
echo.

:: ---- Step 1: Python virtual environment ----
if not exist ".venv\Scripts\python.exe" (
    echo [Setup 1/4] Creating Python virtual environment...
    where uv >nul 2>&1
    if !errorlevel! equ 0 (
        call uv venv .venv --python 3.12 >nul 2>&1
        if !errorlevel! neq 0 (
            call uv venv .venv
        )
        if !errorlevel! neq 0 (
            echo [ERROR] Failed to create .venv via uv.
            pause
            exit /b 1
        )
        call uv pip install --python ".venv\Scripts\python.exe" -e .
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
                echo Please install uv ^(https://docs.astral.sh/uv/^) or Python 3.12 ^(https://www.python.org/^) and re-run.
                pause
                exit /b 1
            )
        )
        if !errorlevel! neq 0 (
            echo [ERROR] Failed to create .venv.
            pause
            exit /b 1
        )
        call ".venv\Scripts\python.exe" -m pip install -e .
    )
    if !errorlevel! neq 0 (
        echo [ERROR] Failed to install Vibe Seller Python dependencies.
        pause
        exit /b 1
    )
) else if not exist ".venv\Scripts\vibe-seller.exe" (
    echo [Setup 1/4] Installing Vibe Seller CLI into .venv...
    where uv >nul 2>&1
    if !errorlevel! equ 0 (
        call uv pip install --python ".venv\Scripts\python.exe" -e .
    ) else (
        call ".venv\Scripts\python.exe" -m pip install -e .
    )
    if !errorlevel! neq 0 (
        echo [ERROR] Failed to install Vibe Seller into .venv.
        pause
        exit /b 1
    )
) else (
    echo [Setup 1/4] Python .venv already ready.
)

:: ---- Step 2: OpenAI Codex CLI (required for OpenAI Responses engine) ----
where codex >nul 2>&1
if !errorlevel! neq 0 (
    echo [Setup 2/4] Installing @openai/codex CLI...
    where npm >nul 2>&1
    if !errorlevel! neq 0 (
        echo [ERROR] Node.js / npm not found. Required to install @openai/codex.
        echo Please install Node.js LTS from https://nodejs.org/ and re-run this script.
        pause
        exit /b 1
    )
    call npm install -g @openai/codex
    if !errorlevel! neq 0 (
        echo [ERROR] Failed to install @openai/codex via npm.
        pause
        exit /b 1
    )
) else (
    echo [Setup 2/4] Codex CLI already installed.
)

:: ---- Step 3: Frontend build (needed for local Web UI to bind Ziniao) ----
if not exist "frontend\dist\index.html" (
    echo [Setup 3/4] Building local Web UI ^(first time only^)...
    where pnpm >nul 2>&1
    if !errorlevel! equ 0 (
        pushd frontend
        call pnpm install --frozen-lockfile
        if !errorlevel! equ 0 call pnpm build
        popd
    ) else (
        where npm >nul 2>&1
        if !errorlevel! equ 0 (
            pushd frontend
            call npx --yes pnpm@10 install --frozen-lockfile
            if !errorlevel! equ 0 call npx --yes pnpm@10 build
            popd
        ) else (
            echo [WARN] pnpm/npm not found; skipping Web UI build ^(MCP still works^).
        )
    )
) else (
    echo [Setup 3/4] Local Web UI already built.
)

:: ---- Step 4: Configure Company OpenAI Relay + Local Cindy Token ----
echo [Setup 4/4] Running OpenAI relay ^& Cindy token wizard...
call ".venv\Scripts\python.exe" "scripts\cindy_local_setup.py" setup --port %PORT%
if !errorlevel! neq 0 (
    echo [ERROR] Setup wizard did not complete.
    pause
    exit /b 1
)

:: ---- Start local daemon strictly on 127.0.0.1 ----
set "HOST=127.0.0.1"
set "BACKEND_PORT=%PORT%"
set "MAX_AGENT_CONCURRENCY=4"
set "VIBE_BROWSER_IDLE_S=1800"

echo.
echo [Start] Restarting local Vibe Seller on http://127.0.0.1:%PORT% ...
call ".venv\Scripts\vibe-seller.exe" stop --port %PORT% >nul 2>&1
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

call ".venv\Scripts\python.exe" "scripts\cindy_local_setup.py" card --port %PORT% --copy-token

echo Opening http://127.0.0.1:%PORT% in your browser so you can bind your own Ziniao client...
start "" "http://127.0.0.1:%PORT%"
echo.
pause

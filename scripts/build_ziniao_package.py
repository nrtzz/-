"""Build the standalone operator distribution package for Cindy Direct Ziniao MCP.

Produces a clean, tiny, zero-secret Windows folder + ZIP archive under ``dist/``
containing ONLY what operations colleagues need:
- Lightweight ``runtime/`` (only the Python modules imported by ``app.ziniao_mcp``)
- ``requirements-ziniao-mcp.txt`` (16 pure-wheel packages, no Node/Codex/Chromium)
- ``skills/ziniao-cindy-ops/SKILL.md`` (latest distilled auto-login + FBA SOP)
- Numbered double-click Windows launchers (1~5) + ``使用说明.txt``

Usage:
    python scripts/build_ziniao_package.py [--version v1.0] [--sop-url https://...]
"""

from __future__ import annotations

import argparse
import importlib
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.ziniao_mcp_launcher import (  # noqa: E402
    BUNDLED_PLAYBOOKS,
    copy_bundled_playbooks,
)

PACKAGE_DIR_NAME = 'Cindy-紫鸟直连安装包'

_BAT_SETUP = r"""@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
set "PYTHONUTF8=1"
set "PORT=17777"

cd /d "%~dp0"

echo.
echo ================================================================
echo   Cindy Direct Ziniao MCP - First-Time Setup ^(127.0.0.1:%PORT%^)
echo   Uses Cindy's OWN model ^(no AI API key, no Codex, no Token^).
echo ================================================================
echo.

:: ---- Step 1: Lightweight Python venv ----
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
                echo Please install Python 3.12 from https://www.python.org/downloads/
                echo ^(Remember to check "Add Python to PATH" during installation.^)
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

:: ---- Step 2: Auto-install latest Cindy Skill ----
echo [2/4] Installing latest ziniao-cindy-ops Skill into Cindy...
call ".venv\Scripts\python.exe" "runtime\scripts\ziniao_mcp_launcher.py" install-skills

:: ---- Step 3: Local Ziniao account ----
echo [3/4] Checking local Ziniao account...
call ".venv\Scripts\python.exe" "runtime\scripts\ziniao_mcp_launcher.py" ensure-account %*
if !errorlevel! neq 0 (
    echo [ERROR] Ziniao account setup did not complete.
    pause
    exit /b 1
)

:: ---- Step 4: Configure silent autostart & start loopback MCP daemon ----
echo [4/4] Registering silent autostart ^& starting local Ziniao MCP on 127.0.0.1:%PORT% ...
call ".venv\Scripts\python.exe" "runtime\scripts\ziniao_mcp_launcher.py" install-autostart --port %PORT%
call ".venv\Scripts\python.exe" "runtime\scripts\ziniao_mcp_launcher.py" start --port %PORT% --copy-url
if !errorlevel! neq 0 (
    pause
    exit /b 1
)

pause
"""

_BAT_START = r"""@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
set "PYTHONUTF8=1"
set "PORT=17777"

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    call "%~dp01-首次安装并启动.bat"
    exit /b !errorlevel!
)

call ".venv\Scripts\python.exe" "runtime\scripts\ziniao_mcp_launcher.py" install-skills >nul 2>&1
call ".venv\Scripts\python.exe" "runtime\scripts\ziniao_mcp_launcher.py" ensure-account
if !errorlevel! neq 0 (
    pause
    exit /b 1
)

call ".venv\Scripts\python.exe" "runtime\scripts\ziniao_mcp_launcher.py" start --port %PORT% --copy-url
pause
"""

_BAT_STOP = r"""@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
set "PORT=17777"

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Service is not installed in this folder yet.
    pause
    exit /b 0
)

call ".venv\Scripts\python.exe" "runtime\scripts\ziniao_mcp_launcher.py" stop --port %PORT%
pause
"""

_BAT_RECONFIG = r"""@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
set "PORT=17777"

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    call "%~dp01-首次安装并启动.bat" --reconfigure
    exit /b %errorlevel%
)

call ".venv\Scripts\python.exe" "runtime\scripts\ziniao_mcp_launcher.py" ensure-account --reconfigure
if %errorlevel% neq 0 (
    pause
    exit /b 1
)

call ".venv\Scripts\python.exe" "runtime\scripts\ziniao_mcp_launcher.py" stop --port %PORT% >nul 2>&1
call ".venv\Scripts\python.exe" "runtime\scripts\ziniao_mcp_launcher.py" start --port %PORT% --copy-url
pause
"""

_BAT_SYNC_SKILLS = r"""@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Copying ziniao-cindy-ops Skill directly to user profile...
    if not exist "%USERPROFILE%\.agents\skills\ziniao-cindy-ops" mkdir "%USERPROFILE%\.agents\skills\ziniao-cindy-ops"
    xcopy /E /I /Y "skills\ziniao-cindy-ops" "%USERPROFILE%\.agents\skills\ziniao-cindy-ops" >nul
    echo [OK] Skill synced to %USERPROFILE%\.agents\skills\ziniao-cindy-ops\SKILL.md
    pause
    exit /b 0
)

call ".venv\Scripts\python.exe" "runtime\scripts\ziniao_mcp_launcher.py" install-skills
echo.
echo Please open a NEW chat in Cindy so the updated skill takes effect.
pause
"""


def _collect_runtime_app_files(repo_root: Path) -> set[Path]:
    """Import ``app.ziniao_mcp`` and return the minimal set of ``app/*.py`` files."""
    for mod_name in (
        'app.ziniao_mcp.server',
        'app.ziniao_mcp.__main__',
        'app.browser.ziniao_startup',
        'scripts.ziniao_mcp_launcher',
    ):
        importlib.import_module(mod_name)

    app_root = (repo_root / 'app').resolve()
    files: set[Path] = set()
    for mod in list(sys.modules.values()):
        src = getattr(mod, '__file__', None)
        if not src:
            continue
        p = Path(src).resolve()
        try:
            rel = p.relative_to(app_root)
        except ValueError:
            continue
        if p.suffix == '.py':
            files.add(rel)
            # Ensure every parent package has its __init__.py copied.
            cur = rel.parent
            while cur != Path('.'):
                init_py = app_root / cur / '__init__.py'
                if init_py.is_file():
                    files.add(cur / '__init__.py')
                cur = cur.parent
    files.add(Path('__init__.py'))
    return files


def _render_readme(version: str, sop_url: str) -> str:
    sop_line = (
        f'详细图文 SOP（飞书云文档）：{sop_url}\n'
        if sop_url
        else '详细图文 SOP：请查阅团队飞书云文档《Cindy 直连紫鸟浏览器自动化操店使用手册》。\n'
    )
    return (
        f'==============================================================\n'
        f'  Cindy 直连紫鸟浏览器安装包 ({version})\n'
        f'  直接复用你 Cindy 里配好的模型 · 零二次配模型 · 零 Token\n'
        f'==============================================================\n\n'
        f'{sop_line}\n'
        f'【前置条件】\n'
        f'  1. 本机已安装并登录：紫鸟浏览器、Cindy 客户端\n'
        f'  2. 本机已安装：Python 3.11+（安装时勾选 Add Python to PATH）或 uv\n'
        f'     （不需要 Node.js、不需要 Codex、不需要任何 AI API Key）\n\n'
        f'【首次使用 3 步走（约 3 分钟）】\n'
        f'  第 1 步：把压缩包解压到固定文件夹（如 D:\\Cindy-紫鸟直连安装包），\n'
        f'          双击「1-首次安装并启动.bat」：\n'
        f'          - 自动装好轻量运行环境 + 自动把最新 Cindy 操店技能包（含全部 {len(BUNDLED_PLAYBOOKS)} 套平台宝藏手册：亚马逊广告/优惠券/FBA/Listing/报表/发票、Noon、千牛、评论采集）写入本机；\n'
        f'          - 按提示输入你自己的紫鸟 企业名称 / 员工账号 / 密码（仅填一次，本机加密保存）；\n'
        f'          - 自动启动本机服务 http://127.0.0.1:17777/mcp 并复制地址到剪贴板。\n\n'
        f'  第 2 步：打开 Cindy -> 设置 -> 工具 -> 外部 MCP -> 添加服务：\n'
        f'          - 名称     : ziniao\n'
        f'          - 传输类型 : HTTP\n'
        f'          - URL      : http://127.0.0.1:17777/mcp （直接 Ctrl+V）\n'
        f'          - Token    : 【留空什么都不填！】\n'
        f'          点保存即可。\n\n'
        f'  第 3 步：点击 Cindy 左上角「+ 新建」开启一个新对话，发一句测试：\n'
        f'          「帮我列出本机紫鸟里有哪些店铺」\n\n'
        f'【日常使用】\n'
        f'  - 每天开机双击「2-开机一键启动.bat」（可右键发送到桌面快捷方式）\n'
        f'  - 停止服务双击「3-停止服务.bat」\n'
        f'  - 更换紫鸟账号/密码双击「4-重新配置紫鸟账号.bat」\n'
        f'  - 后续收到新版技能包，替换 skills 目录后双击「5-更新Cindy技能包.bat」\n\n'
        f'【安全与隔离说明】\n'
        f'  - 服务仅监听你自己的电脑 127.0.0.1:17777，别人无法连你的紫鸟，你也不会连到别人；\n'
        f'  - 内置技能包强制要求：所有改价、调广告预算/出价、提交 FBA 货件及费用前必须先给你核对确认。\n'
    )


def _smoke_test_packaged_runtime(pkg_dir: Path) -> None:
    """Verify the packaged ``runtime/`` imports cleanly without repo or dist-info.

    Runs in an isolated child interpreter where ``sys.path`` contains the
    packaged ``runtime/`` directory + venv site-packages (with the full repo
    root removed) and ``importlib.metadata.version('vibe-seller')`` is forced
    to raise ``PackageNotFoundError`` — matching a colleague's standalone install.
    """
    runtime_dir = (pkg_dir / 'runtime').resolve()
    repo_resolved = str(REPO_ROOT.resolve())
    probe = (
        'import importlib.metadata as _im, pathlib, sys\n'
        f'_repo = pathlib.Path({repo_resolved!r}).resolve()\n'
        '_clean = []\n'
        'for _p in sys.path:\n'
        '    if not _p:\n'
        '        continue\n'
        '    try:\n'
        '        if pathlib.Path(_p).resolve() == _repo:\n'
        '            continue\n'
        '    except OSError:\n'
        '        pass\n'
        '    _clean.append(_p)\n'
        f'sys.path = [{str(runtime_dir)!r}] + _clean\n'
        '_orig_ver = _im.version\n'
        'def _no_vs(name):\n'
        '    if name == "vibe-seller":\n'
        '        raise _im.PackageNotFoundError(name)\n'
        '    return _orig_ver(name)\n'
        '_im.version = _no_vs\n'
        'import app.ziniao_mcp.server\n'
        'import app.ziniao_mcp.__main__\n'
        'import app.browser.ziniao_startup\n'
        'import app.telemetry\n'
        'from app.browser import ziniao, ziniao_utils\n'
        'assert app.telemetry.APP_VERSION == "0.0.0-standalone"\n'
        'spec = ziniao_utils._ziniao_win_app_spec()\n'
        'assert spec.exe_names == ("ziniao.exe",)\n'
        'assert ziniao.ZiniaoBackend\n'
        'print("RUNTIME_SMOKE_OK", app.telemetry.APP_VERSION)\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', probe],
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=30,
        cwd=str(runtime_dir),
    )
    if (
        proc.returncode != 0
        or 'RUNTIME_SMOKE_OK' not in proc.stdout
        or 'Builtin plugin failed' in proc.stderr
    ):
        raise RuntimeError(
            'Packaged runtime smoke check failed:\n'
            f'stdout: {proc.stdout}\nstderr: {proc.stderr}'
        )


def build_package(
    *,
    repo_root: Path = REPO_ROOT,
    out_dir: Path | None = None,
    version: str = 'v1.0',
    sop_url: str = '',
) -> tuple[Path, Path]:
    """Build unpacked folder and ZIP archive; return ``(folder_path, zip_path)``."""
    dist_dir = out_dir or (repo_root / 'dist')
    dist_dir.mkdir(parents=True, exist_ok=True)
    pkg_dir = dist_dir / PACKAGE_DIR_NAME
    if pkg_dir.exists():
        shutil.rmtree(pkg_dir)
    pkg_dir.mkdir(parents=True)

    # 1. Minimal runtime Python modules (zero tests/frontend/secrets).
    app_files = _collect_runtime_app_files(repo_root)
    for rel in sorted(app_files):
        src = repo_root / 'app' / rel
        dst = pkg_dir / 'runtime' / 'app' / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    launcher_dst = pkg_dir / 'runtime' / 'scripts' / 'ziniao_mcp_launcher.py'
    launcher_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(
        repo_root / 'scripts' / 'ziniao_mcp_launcher.py', launcher_dst
    )

    # 2. Minimal requirements file + Cindy non-interactive bootstrapper.
    shutil.copy2(
        repo_root / 'requirements-ziniao-mcp.txt',
        pkg_dir / 'requirements-ziniao-mcp.txt',
    )
    shutil.copy2(
        repo_root / 'scripts' / 'cindy_auto_bootstrap.ps1',
        pkg_dir / 'cindy-auto-install.ps1',
    )

    # 3. Bundled Cindy skills (latest distilled ziniao-cindy-ops + 15 curated platform playbooks).
    skill_src = repo_root / 'agent' / 'skills' / 'ziniao-cindy-ops'
    skill_dst = pkg_dir / 'skills' / 'ziniao-cindy-ops'
    shutil.copytree(skill_src, skill_dst)
    copied_pb_files = copy_bundled_playbooks(
        repo_root / 'app' / 'skills_v2',
        skill_dst / 'references' / 'playbooks',
    )
    if copied_pb_files == 0:
        raise RuntimeError(
            f'No platform playbooks copied from {repo_root / "app" / "skills_v2"}'
        )

    # 4. Numbered double-click launchers (CRLF line endings for Windows cmd.exe).
    bat_files = {
        '1-首次安装并启动.bat': _BAT_SETUP,
        '2-开机一键启动.bat': _BAT_START,
        '3-停止服务.bat': _BAT_STOP,
        '4-重新配置紫鸟账号.bat': _BAT_RECONFIG,
        '5-更新Cindy技能包.bat': _BAT_SYNC_SKILLS,
    }
    for name, body in bat_files.items():
        crlf = body.replace('\r\n', '\n').replace('\n', '\r\n')
        (pkg_dir / name).write_bytes(crlf.encode('utf-8'))

    # 5. Quick-start README.
    readme_text = _render_readme(version, sop_url)
    (pkg_dir / '使用说明.txt').write_text(readme_text, encoding='utf-8-sig')

    # 5b. Isolated standalone smoke check (no repo root, no vibe-seller dist-info).
    _smoke_test_packaged_runtime(pkg_dir)

    # 6. Create ZIP archive.
    zip_path = dist_dir / f'{PACKAGE_DIR_NAME}-{version}.zip'
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(
        zip_path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as zf:
        for file_path in sorted(pkg_dir.rglob('*')):
            if file_path.is_file():
                arcname = Path(PACKAGE_DIR_NAME) / file_path.relative_to(pkg_dir)
                zf.write(file_path, arcname.as_posix())

    return pkg_dir, zip_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Build operator distribution package for Cindy Direct Ziniao MCP.'
    )
    parser.add_argument('--version', default='v1.0')
    parser.add_argument('--sop-url', default='')
    args = parser.parse_args(argv)
    pkg_dir, zip_path = build_package(
        version=args.version, sop_url=args.sop_url
    )
    size_kb = zip_path.stat().st_size / 1024
    print(f'[OK] Folder : {pkg_dir}')
    print(f'[OK] Archive: {zip_path} ({size_kb:.1f} KB)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

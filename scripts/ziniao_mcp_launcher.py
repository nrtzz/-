"""One-click launcher and credential wizard for the local direct Ziniao MCP server.

Zero second-layer AI keys, zero Codex CLI, zero MCP tokens needed:
- Reuses existing local Vibe Seller ``ziniao_accounts`` automatically if present.
- Otherwise prompts once for local Ziniao company / username / password.
- Starts ``python -m app.ziniao_mcp --port 17777`` as a detached background daemon
  bound strictly to ``127.0.0.1`` and prints the 2-field Cindy card.
"""

from __future__ import annotations

import argparse
import asyncio
from contextlib import suppress
import getpass
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.config import LOCALHOST, VIBE_SELLER_DIR  # noqa: E402
from app.platform import (  # noqa: E402
    find_pid_listening_on_port,
    is_process_alive,
    kill_process,
)
from app.server_pid import read_server_pid  # noqa: E402
from app.ziniao_mcp.accounts import (  # noqa: E402
    DEFAULT_CLIENT_PATH,
    DEFAULT_SOCKET_PORT,
    load_ziniao_credentials_sync,
    save_ziniao_credentials_sync,
)
from app.ziniao_mcp.server import DEFAULT_PORT  # noqa: E402


def _pid_file(port: int) -> Path:
    d = VIBE_SELLER_DIR / 'pids'
    d.mkdir(parents=True, exist_ok=True)
    return d / f'ziniao_mcp_{port}.pid'


def _log_file(port: int) -> Path:
    d = VIBE_SELLER_DIR / 'logs'
    d.mkdir(parents=True, exist_ok=True)
    return d / f'ziniao_mcp_{port}.log'


def _health_check(port: int, timeout: float = 2.0) -> dict | None:
    url = f'http://{LOCALHOST}:{port}/health'
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode('utf-8'))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None
    return None


def wait_for_health(port: int, timeout_s: float = 20.0) -> dict | None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        info = _health_check(port, timeout=1.5)
        if info and info.get('ok'):
            return info
        time.sleep(0.35)
    return None


def _detach_kwargs() -> dict:
    if sys.platform == 'win32':
        create_new_group = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0x200)
        create_no_window = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
        return {'creationflags': create_new_group | create_no_window}
    return {'start_new_session': True}


def copy_to_clipboard(text: str) -> bool:
    clip = shutil.which('clip')
    if not clip:
        return False
    try:
        subprocess.run(
            [clip],
            input=text.encode('utf-8'),
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


BUNDLED_PLAYBOOKS: tuple[str, ...] = (
    'amazon-ads',
    'amazon-fba-inbound',
    'amazon-invoice',
    'amazon-listing',
    'amazon-reports',
    'amazon-shared',
    'noon-ads',
    'noon-exports',
    'noon-fbn',
    'noon-listing',
    'noon-shared',
    'qianniu-ads',
    'qianniu-listing',
    'qianniu-shared',
    'review-collect',
)


def copy_bundled_playbooks(
    skills_v2_root: Path, dest_playbooks_dir: Path
) -> int:
    """Copy curated e-commerce playbooks, renaming inner ``SKILL.md`` -> ``PLAYBOOK.md``."""
    if not skills_v2_root.is_dir():
        return 0
    copied = 0
    for name in BUNDLED_PLAYBOOKS:
        src_dir = skills_v2_root / name
        if not src_dir.is_dir():
            continue
        out_dir = dest_playbooks_dir / name
        if out_dir.exists():
            shutil.rmtree(out_dir)
        for item in src_dir.rglob('*'):
            if not item.is_file() or '__pycache__' in item.parts:
                continue
            rel = item.relative_to(src_dir)
            if rel == Path('SKILL.md'):
                rel = Path('PLAYBOOK.md')
            target = out_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            copied += 1
    return copied


def _find_skill_source(repo_root: Path = REPO_ROOT) -> Path | None:
    """Locate bundled ``ziniao-cindy-ops`` skill in either repo or packaged layout."""
    candidates = (
        repo_root / 'agent' / 'skills' / 'ziniao-cindy-ops',
        repo_root.parent / 'skills' / 'ziniao-cindy-ops',
    )
    for cand in candidates:
        if (cand / 'SKILL.md').is_file():
            return cand
    return None


def install_cindy_skills(
    *,
    repo_root: Path = REPO_ROOT,
    target_root: Path | None = None,
) -> Path | None:
    """Copy ``ziniao-cindy-ops`` skill + 15 platform playbooks into ``~/.agents/skills``."""
    src = _find_skill_source(repo_root)
    if src is None:
        print('  [WARN] 未找到内置 ziniao-cindy-ops 技能目录，跳过技能同步。')
        return None
    dest_base = target_root or (Path.home() / '.agents' / 'skills')
    dest = dest_base / 'ziniao-cindy-ops'
    dest.mkdir(parents=True, exist_ok=True)
    for item in src.rglob('*'):
        if item.is_file() and '__pycache__' not in item.parts:
            rel = item.relative_to(src)
            out = dest / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, out)

    # In source-repo mode, also copy the 15 curated playbooks from app/skills_v2.
    # In packaged-zip mode, skills/ziniao-cindy-ops/references/playbooks is already present.
    playbooks_dir = dest / 'references' / 'playbooks'
    skills_v2_dir = repo_root / 'app' / 'skills_v2'
    if not (src / 'references' / 'playbooks').is_dir() and skills_v2_dir.is_dir():
        copy_bundled_playbooks(skills_v2_dir, playbooks_dir)

    pb_count = (
        sum(1 for p in playbooks_dir.iterdir() if p.is_dir())
        if playbooks_dir.is_dir()
        else 0
    )
    skill_md = dest / 'SKILL.md'
    print(
        f'  [OK] 已自动安装/更新 Cindy 技能：ziniao-cindy-ops'
        f'（含 {pb_count} 套全平台实战参考手册）-> {skill_md}'
    )
    return skill_md


def render_direct_cindy_card(
    *, port: int = DEFAULT_PORT, repo_root: Path = REPO_ROOT
) -> str:
    mcp_url = f'http://127.0.0.1:{port}/mcp'
    installed_skill = Path.home() / '.agents' / 'skills' / 'ziniao-cindy-ops' / 'SKILL.md'
    src_skill = _find_skill_source(repo_root)
    skill_path = (
        installed_skill
        if installed_skill.is_file()
        else (
            (src_skill / 'SKILL.md')
            if src_skill
            else (repo_root / 'agent' / 'skills' / 'ziniao-cindy-ops' / 'SKILL.md')
        )
    )
    lines = [
        '',
        '=' * 66,
        '  Cindy 直连本机紫鸟 MCP 已就绪（直接用 Cindy 自己的模型！）',
        '=' * 66,
        '  打开 Cindy -> 设置 -> 工具 -> 外部 MCP -> 添加服务：',
        '    1. 名称 (Name) : ziniao',
        '    2. 传输类型    : HTTP',
        f'    3. URL         : {mcp_url}',
        '    4. Token       : 【直接留空，什么都不用填！】',
        '  保存后请点 Cindy 左上角「+ 新建」开新对话使用！',
        '-' * 66,
        f'  Cindy 操店技能包     : {skill_path}',
        '    -> 已内置紫鸟自动登录/两步验证 + 亚马逊 FBA 批量建货件规范',
        '  特点：零二次配模型 / 零 Token / 仅本机可连 / 只控你自己的紫鸟',
        '=' * 66,
        '',
    ]
    return '\n'.join(lines)


def ensure_account(*, reconfigure: bool = False) -> int:
    existing = load_ziniao_credentials_sync()
    if existing is not None and not reconfigure:
        print(
            f'  [OK] 已自动读取本机紫鸟账号：{existing.company} / '
            f'{existing.username}（来源: {existing.source}，无需重复输入）'
        )
        return 0

    print('\n[首次配置] 请输入你自己电脑的紫鸟登录信息（仅存本机加密文件，无需任何 AI API Key）')
    default_company = existing.company if existing else ''
    default_user = existing.username if existing else ''
    default_port = str(existing.socket_port if existing else DEFAULT_SOCKET_PORT)

    while True:
        company = input(
            f'  紫鸟企业名称 [{default_company or "必填"}]: '
        ).strip() or default_company
        username = input(
            f'  紫鸟员工账号 [{default_user or "必填"}]: '
        ).strip() or default_user
        password = getpass.getpass('  紫鸟登录密码（输入时不回显）: ').strip()
        if not password and existing is not None:
            password = existing.password
        port_raw = input(f'  紫鸟 WebDriver 端口 [{default_port}]: ').strip()
        try:
            socket_port = int(port_raw) if port_raw else int(default_port)
        except ValueError:
            socket_port = DEFAULT_SOCKET_PORT

        if company and username and password:
            path = save_ziniao_credentials_sync(
                company=company,
                username=username,
                password=password,
                socket_port=socket_port,
                client_path=existing.client_path
                if existing
                else DEFAULT_CLIENT_PATH,
            )
            print(f'  [OK] 已加密保存本机紫鸟账号到 {path}')
            return 0
        print('  [!] 企业名称、账号、密码均为必填，请重新输入。\n')


def start_daemon(*, port: int = DEFAULT_PORT, copy_url: bool = False) -> int:
    healthy = _health_check(port, timeout=1.0)
    if healthy and healthy.get('ok'):
        print(f'  [OK] 本机紫鸟 MCP 已在运行 (http://127.0.0.1:{port}/mcp)')
    else:
        log_path = _log_file(port)
        pid_path = _pid_file(port)
        env = os.environ.copy()
        env['PYTHONUTF8'] = '1'
        env['PYTHONPATH'] = (
            f'{REPO_ROOT}{os.pathsep}{env["PYTHONPATH"]}'
            if env.get('PYTHONPATH')
            else str(REPO_ROOT)
        )
        with open(log_path, 'ab') as log_fp:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    '-m',
                    'app.ziniao_mcp',
                    '--port',
                    str(port),
                ],
                cwd=str(REPO_ROOT),
                stdout=log_fp,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                env=env,
                **_detach_kwargs(),
            )
        pid_path.write_text(str(proc.pid), encoding='utf-8')
        info = wait_for_health(port, timeout_s=20.0)
        if not info:
            with suppress(OSError):
                pid_path.unlink(missing_ok=True)
            print(
                f'  [ERROR] 启动本机紫鸟 MCP 失败，请查看日志: {log_path}',
                file=sys.stderr,
            )
            with suppress(OSError):
                tail = log_path.read_text(encoding='utf-8', errors='replace')
                for line in tail.splitlines()[-12:]:
                    print(f'    {line}', file=sys.stderr)
            return 1
        print(f'  [OK] 本机紫鸟 MCP 启动成功 (PID {proc.pid})')

    print(render_direct_cindy_card(port=port))
    mcp_url = f'http://127.0.0.1:{port}/mcp'
    if copy_url and copy_to_clipboard(mcp_url):
        print(f'  [OK] 已自动复制 URL ({mcp_url}) 到剪贴板，直接在 Cindy 的 URL 栏 Ctrl+V 即可。')
    return 0


def stop_daemon(*, port: int = DEFAULT_PORT) -> int:
    pid_path = _pid_file(port)
    listener = find_pid_listening_on_port(port)
    pid = (
        listener
        if listener is not None
        else read_server_pid(pid_path, is_process_alive)
    )
    if pid is None:
        print(f'  本机端口 {port} 当前未运行紫鸟 MCP 服务。')
        return 0
    asyncio.run(kill_process(pid))
    with suppress(OSError):
        pid_path.unlink(missing_ok=True)
    print(f'  [OK] 已停止本机紫鸟 MCP 服务 (PID {pid}, port {port})。')
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Launcher for local Cindy -> Ziniao Direct MCP.'
    )
    sub = parser.add_subparsers(dest='cmd', required=True)

    acc_p = sub.add_parser('ensure-account', help='Verify or prompt Ziniao login.')
    acc_p.add_argument('--reconfigure', action='store_true')

    start_p = sub.add_parser('start', help='Start background Ziniao MCP server.')
    start_p.add_argument('--port', type=int, default=DEFAULT_PORT)
    start_p.add_argument('--copy-url', action='store_true')

    stop_p = sub.add_parser('stop', help='Stop background Ziniao MCP server.')
    stop_p.add_argument('--port', type=int, default=DEFAULT_PORT)

    status_p = sub.add_parser('status', help='Check local Ziniao MCP status.')
    status_p.add_argument('--port', type=int, default=DEFAULT_PORT)

    sub.add_parser(
        'install-skills',
        help='Install/update ziniao-cindy-ops skill into ~/.agents/skills.',
    )

    args = parser.parse_args(argv)
    if args.cmd == 'install-skills':
        return 0 if install_cindy_skills() is not None else 1
    if args.cmd == 'ensure-account':
        return ensure_account(reconfigure=args.reconfigure)
    if args.cmd == 'start':
        return start_daemon(port=args.port, copy_url=args.copy_url)
    if args.cmd == 'stop':
        return stop_daemon(port=args.port)
    if args.cmd == 'status':
        info = _health_check(args.port)
        if info and info.get('ok'):
            print(json.dumps(info, ensure_ascii=False, indent=2))
            return 0
        print(f'Not running on 127.0.0.1:{args.port}')
        return 1
    return 1


if __name__ == '__main__':
    raise SystemExit(main())

"""Per-seat local setup helper for running Vibe Seller + Cindy on each colleague's PC.

Each operator runs their own Vibe Seller bound strictly to ``127.0.0.1`` so their
Cindy client drives ONLY their own local Ziniao / anti-detect browser stores —
never another colleague's machine.

Usage (called by ``scripts/cindy-local-setup.bat`` and ``cindy-local-start.bat``):

    python scripts/cindy_local_setup.py setup --port 7777
    python scripts/cindy_local_setup.py card  --port 7777
    python scripts/cindy_local_setup.py wait  --port 7777 --timeout 30
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime
import getpass
import json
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

from sqlalchemy import select  # noqa: E402

from app.ai.profile_validation import validate_profile_env  # noqa: E402
from app.ai.profiles import (  # noqa: E402
    BACKEND_CODEX,
    PROTOCOL_OPENAI_RESPONSES,
    ProfileManager,
)
from app.api_tokens import (  # noqa: E402
    create_token_row,
    hash_token,
    is_expired,
    is_revoked,
)
from app.config import DEFAULT_USER_ID, VIBE_SELLER_DIR  # noqa: E402
from app.database import async_session, init_db  # noqa: E402
from app.models.api_token import ApiToken  # noqa: E402
from app.models.user import User  # noqa: E402

DEFAULT_PROFILE_ID = 'company-openai'
DEFAULT_PROFILE_NAME = '公司 OpenAI 中转'
DEFAULT_TOKEN_NAME = 'cindy-local'
COMPANY_ENV_FILE = 'company-openai.env'
LOCAL_TOKEN_CACHE_NAME = 'cindy-local-token.json'


def load_company_env(repo_root: Path = REPO_ROOT) -> dict[str, str]:
    """Read optional gitignored ``company-openai.env`` defaults."""
    env_path = repo_root / COMPANY_ENV_FILE
    if not env_path.is_file():
        return {}
    result: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, val = line.split('=', 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        if key and val:
            result[key] = val
    return result


def _find_existing_codex_profile() -> dict | None:
    """Return existing company-openai or first configured codex profile."""
    profiles = ProfileManager.list_profiles()
    for preferred_id in (DEFAULT_PROFILE_ID, 'gpt'):
        for p in profiles:
            if p.get('id') == preferred_id and p.get('backend') == BACKEND_CODEX:
                return p
    for p in profiles:
        if p.get('backend') == BACKEND_CODEX:
            return p
    return None


def _mask_key(key: str) -> str:
    if len(key) <= 10:
        return '***' if key else '(未设置)'
    return f'{key[:6]}...{key[-4:]}'


def _prompt_value(label: str, default: str = '', *, secret: bool = False) -> str:
    hint = _mask_key(default) if secret else (default or '必填')
    prompt = f'  {label} [{hint}]: '
    raw = getpass.getpass(prompt) if secret else input(prompt)
    cleaned = raw.strip()
    return cleaned if cleaned else default


async def save_openai_profile(
    *,
    base_url: str,
    api_key: str,
    model: str,
    profile_id: str = DEFAULT_PROFILE_ID,
    profile_name: str = DEFAULT_PROFILE_NAME,
    set_default: bool = True,
) -> dict:
    """Create or update the OpenAI Responses profile and bind as default."""
    env = {
        'OPENAI_BASE_URL': base_url.strip().rstrip('/'),
        'OPENAI_API_KEY': api_key.strip(),
        'OPENAI_MODEL': model.strip(),
    }
    existing = ProfileManager.get_profile(profile_id)
    if existing:
        profile = ProfileManager.update_profile(
            profile_id,
            {
                'name': profile_name.strip() or DEFAULT_PROFILE_NAME,
                'env': env,
                'backend': BACKEND_CODEX,
                'protocol': PROTOCOL_OPENAI_RESPONSES,
            },
        )
    else:
        profile = ProfileManager.create_profile(
            profile_id=profile_id,
            name=profile_name.strip() or DEFAULT_PROFILE_NAME,
            env=env,
            backend=BACKEND_CODEX,
            protocol=PROTOCOL_OPENAI_RESPONSES,
        )

    if set_default:
        await init_db()
        async with async_session() as db:
            user = await db.get(User, DEFAULT_USER_ID)
            if user is not None:
                user.default_profile_id = profile_id
                await db.commit()
    return profile


async def configure_openai_profile_interactive(
    *,
    repo_root: Path = REPO_ROOT,
    base_url: str = '',
    api_key: str = '',
    model: str = '',
    profile_name: str = '',
    skip_validate: bool = False,
    non_interactive: bool = False,
) -> dict:
    """Prompt (or apply flags/company-openai.env) and validate OpenAI config."""
    company_defaults = load_company_env(repo_root)
    existing = _find_existing_codex_profile()
    existing_env = (existing or {}).get('env') or {}

    target_id = (existing or {}).get('id') or DEFAULT_PROFILE_ID
    cur_name = (
        profile_name
        or (existing or {}).get('name')
        or company_defaults.get('PROFILE_NAME')
        or DEFAULT_PROFILE_NAME
    )
    cur_url = (
        base_url
        or existing_env.get('OPENAI_BASE_URL', '')
        or company_defaults.get('OPENAI_BASE_URL', '')
    )
    cur_model = (
        model
        or existing_env.get('OPENAI_MODEL', '')
        or company_defaults.get('OPENAI_MODEL', '')
    )
    cur_key = (
        api_key
        or existing_env.get('OPENAI_API_KEY', '')
        or company_defaults.get('OPENAI_API_KEY', '')
    )

    if non_interactive:
        if not (cur_url and cur_key and cur_model):
            raise SystemExit(
                '非交互模式缺少 OPENAI_BASE_URL / OPENAI_API_KEY / OPENAI_MODEL'
            )
        if not skip_validate:
            res = await validate_profile_env(
                {
                    'OPENAI_BASE_URL': cur_url,
                    'OPENAI_API_KEY': cur_key,
                    'OPENAI_MODEL': cur_model,
                },
                backend=BACKEND_CODEX,
                protocol=PROTOCOL_OPENAI_RESPONSES,
            )
            if not res.ok:
                raise SystemExit(f'OpenAI 中转校验失败: {res.error}')
        return await save_openai_profile(
            base_url=cur_url,
            api_key=cur_key,
            model=cur_model,
            profile_id=target_id,
            profile_name=cur_name,
        )

    print('\n[步骤 1/2] 配置公司 OpenAI 中转 API（无需 Anthropic，直接回车沿用默认值）')
    while True:
        cur_url = _prompt_value('中转地址 OPENAI_BASE_URL', cur_url)
        cur_model = _prompt_value('模型名   OPENAI_MODEL', cur_model)
        cur_key = _prompt_value(
            'API 密钥 OPENAI_API_KEY（输入时不回显）', cur_key, secret=True
        )
        if not (cur_url and cur_model and cur_key):
            print('  [!] 三项均为必填，请重新输入。\n')
            continue

        if skip_validate:
            break

        print('  正在向中转站发送极小探针验证模型可用性...')
        res = await validate_profile_env(
            {
                'OPENAI_BASE_URL': cur_url,
                'OPENAI_API_KEY': cur_key,
                'OPENAI_MODEL': cur_model,
            },
            backend=BACKEND_CODEX,
            protocol=PROTOCOL_OPENAI_RESPONSES,
        )
        if res.ok:
            reported = f'（返回模型: {res.reported_model}）' if res.reported_model else ''
            print(f'  [OK] 中转验证通过！{reported}')
            break

        print(f'  [!] 中转验证未通过: {res.error}')
        choice = (
            await asyncio.to_thread(
                input, '  重新填写请输入 r，忽略校验强制保存请输入 f [r]: '
            )
        ).strip().lower()
        if choice == 'f':
            break

    profile = await save_openai_profile(
        base_url=cur_url,
        api_key=cur_key,
        model=cur_model,
        profile_id=target_id,
        profile_name=cur_name,
    )
    print(f'  [OK] 已保存并设为本机默认 AI：{profile["name"]} ({profile["id"]})')
    return profile


def _token_cache_path(vibe_dir: Path | None = None) -> Path:
    root = vibe_dir or VIBE_SELLER_DIR
    return root / LOCAL_TOKEN_CACHE_NAME


def _read_cached_token(cache_path: Path) -> str | None:
    if not cache_path.is_file():
        return None
    try:
        data = json.loads(cache_path.read_text(encoding='utf-8'))
        token = str(data.get('token') or '').strip()
        return token or None
    except (OSError, ValueError):
        return None


def _write_cached_token(cache_path: Path, token: str, token_name: str) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(
            {
                'name': token_name,
                'token': token,
                'updated_at': datetime.now(UTC).isoformat(),
            },
            ensure_ascii=False,
            indent=2,
        )
        + '\n',
        encoding='utf-8',
    )


async def ensure_cindy_token(
    *,
    token_name: str = DEFAULT_TOKEN_NAME,
    rotate: bool = False,
    vibe_dir: Path | None = None,
) -> tuple[str, bool]:
    """Return ``(plaintext_token, created_new)`` for local Cindy MCP access.

    Reuses the cached local plaintext token when its SHA-256 hash matches an
    active (non-revoked, non-expired) DB row so re-running setup/start never
    invalidates an already-configured Cindy client.
    """
    await init_db()
    cache_path = _token_cache_path(vibe_dir)
    cached = None if rotate else _read_cached_token(cache_path)

    async with async_session() as db:
        rows = (
            await db.execute(
                select(ApiToken).where(
                    ApiToken.user_id == DEFAULT_USER_ID,
                    ApiToken.name == token_name,
                )
            )
        ).scalars().all()
        active_rows = [
            row for row in rows if not is_revoked(row) and not is_expired(row)
        ]

        if cached and active_rows:
            cached_hash = hash_token(cached)
            if any(row.token_hash == cached_hash for row in active_rows):
                return cached, False

        if rotate and active_rows:
            now_iso = datetime.now(UTC).isoformat()
            for row in active_rows:
                row.revoked_at = now_iso

        _, plaintext = await create_token_row(
            db,
            user_id=DEFAULT_USER_ID,
            name=token_name,
            expires_in_days=None,
        )
        await db.commit()

    _write_cached_token(cache_path, plaintext, token_name)
    return plaintext, True


def render_cindy_card(
    *, port: int, token: str, repo_root: Path = REPO_ROOT
) -> str:
    """Format the 4-field Cindy onboarding card for per-seat local mode."""
    mcp_url = f'http://127.0.0.1:{port}/api/mcp'
    admin_url = f'http://127.0.0.1:{port}'
    skill_path = repo_root / 'agent' / 'skills' / 'vibe-seller-cindy' / 'SKILL.md'
    lines = [
        '',
        '=' * 64,
        '  Cindy 本机直连配置（只控制你自己电脑上的紫鸟，互不干扰）',
        '=' * 64,
        '  1. 名称 (Name)     : vibe-seller',
        '  2. 传输类型        : HTTP',
        f'  3. URL             : {mcp_url}',
        f'  4. Token (Bearer)  : {token}',
        '     [重要] Token 直接粘贴裸密钥，不要手写 "Bearer " 前缀！',
        '-' * 64,
        f'  本机后台管理页     : {admin_url}',
        '    -> 首次使用请打开此页，在「店铺」里绑定你自己的紫鸟客户端',
        f'  Cindy 极速 Skill   : {skill_path}',
        '    -> 导入 Cindy 的 Skills，可自动实现只读直出 / 写操作先确认',
        '=' * 64,
        '',
    ]
    return '\n'.join(lines)


def copy_token_to_clipboard(token: str) -> bool:
    """Best-effort clipboard copy on Windows via ``clip.exe``."""
    clip = shutil.which('clip')
    if not clip:
        return False
    try:
        subprocess.run(
            [clip],
            input=token.encode('utf-8'),
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def wait_for_local_server(port: int, timeout_s: float = 30.0) -> bool:
    """Poll loopback ``/api/auth/status`` (proxy-bypassed) until HTTP 200."""
    url = f'http://127.0.0.1:{port}/api/auth/status'
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with opener.open(url, timeout=2.0) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(0.5)
    return False


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description='Per-seat local Vibe Seller setup helper for Cindy.'
    )
    sub = parser.add_subparsers(dest='cmd', required=True)

    setup_p = sub.add_parser('setup', help='Configure OpenAI profile & Cindy token.')
    setup_p.add_argument('--port', type=int, default=7777)
    setup_p.add_argument('--base-url', default='')
    setup_p.add_argument('--api-key', default='')
    setup_p.add_argument('--model', default='')
    setup_p.add_argument('--profile-name', default='')
    setup_p.add_argument('--skip-validate', action='store_true')
    setup_p.add_argument('--non-interactive', action='store_true')
    setup_p.add_argument('--rotate-token', action='store_true')

    card_p = sub.add_parser('card', help='Ensure Cindy token and print setup card.')
    card_p.add_argument('--port', type=int, default=7777)
    card_p.add_argument('--rotate-token', action='store_true')
    card_p.add_argument('--copy-token', action='store_true')

    wait_p = sub.add_parser('wait', help='Wait for local 127.0.0.1 server readiness.')
    wait_p.add_argument('--port', type=int, default=7777)
    wait_p.add_argument('--timeout', type=float, default=30.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.cmd == 'setup':
        asyncio.run(
            configure_openai_profile_interactive(
                base_url=args.base_url,
                api_key=args.api_key,
                model=args.model,
                profile_name=args.profile_name,
                skip_validate=args.skip_validate,
                non_interactive=args.non_interactive,
            )
        )
        print('\n[步骤 2/2] 准备本机 Cindy 专用 MCP Token...')
        token, created = asyncio.run(
            ensure_cindy_token(rotate=args.rotate_token)
        )
        status = '已新生成永久有效的本机 Token' if created else '沿用已有本机 Token'
        print(f'  [OK] {status}（前缀: {token[:12]}...）')
        return 0

    if args.cmd == 'card':
        token, _ = asyncio.run(ensure_cindy_token(rotate=args.rotate_token))
        print(render_cindy_card(port=args.port, token=token))
        if args.copy_token and copy_token_to_clipboard(token):
            print('  [OK] Token 已自动复制到剪贴板，直接在 Cindy 的 Token 栏 Ctrl+V 即可。')
        return 0

    if args.cmd == 'wait':
        ok = wait_for_local_server(args.port, timeout_s=args.timeout)
        if not ok:
            print(
                f'  [!] 等待本机 http://127.0.0.1:{args.port} 启动超时，请查看日志: '
                f'{VIBE_SELLER_DIR / "logs" / f"backend_{args.port}.log"}',
                file=sys.stderr,
            )
            return 1
        return 0
    return 1


if __name__ == '__main__':
    raise SystemExit(main())

"""Ziniao credential resolution for the standalone local Ziniao MCP server.

Resolution order (all local, never requires Vibe Seller server or AI keys):
1. Explicit environment variables (``ZINIAO_COMPANY``, ``ZINIAO_USERNAME``,
   ``ZINIAO_PASSWORD``, optional ``ZINIAO_PORT``, ``ZINIAO_CLIENT_PATH``).
2. Local encrypted config file ``~/.vibe-seller/ziniao-mcp.json``.
3. Existing Vibe Seller SQLite DB ``~/.vibe-seller/data/vibe_seller.db``
   (``ziniao_accounts`` table) so users who already bound Ziniao in Vibe Seller
   need zero re-entry.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
import json
import logging
import os
from pathlib import Path
import sqlite3

from app.config import VIBE_SELLER_DIR
from app.utils.crypto import decrypt_password, encrypt_password

logger = logging.getLogger(__name__)

CONFIG_FILENAME = 'ziniao-mcp.json'
DEFAULT_SOCKET_PORT = 16851
DEFAULT_CLIENT_PATH = 'ziniao'


@dataclass(frozen=True)
class ZiniaoCredentials:
    """Resolved local Ziniao login and client launch parameters."""

    company: str
    username: str
    password: str
    socket_port: int = DEFAULT_SOCKET_PORT
    client_path: str = DEFAULT_CLIENT_PATH
    source: str = 'config'

    def user_info(self) -> dict[str, str]:
        return {
            'company': self.company,
            'username': self.username,
            'password': self.password,
        }


def config_path(vibe_dir: Path | None = None) -> Path:
    root = vibe_dir or VIBE_SELLER_DIR
    return root / CONFIG_FILENAME


def _load_from_env() -> ZiniaoCredentials | None:
    company = os.environ.get('ZINIAO_COMPANY', '').strip()
    username = os.environ.get('ZINIAO_USERNAME', '').strip()
    password = os.environ.get('ZINIAO_PASSWORD', '').strip()
    if not (company and username and password):
        return None
    raw_port = os.environ.get('ZINIAO_PORT', '').strip()
    try:
        port = int(raw_port) if raw_port else DEFAULT_SOCKET_PORT
    except ValueError:
        port = DEFAULT_SOCKET_PORT
    client_path = (
        os.environ.get('ZINIAO_CLIENT_PATH', '').strip() or DEFAULT_CLIENT_PATH
    )
    return ZiniaoCredentials(
        company=company,
        username=username,
        password=password,
        socket_port=port,
        client_path=client_path,
        source='env',
    )


def _load_from_json(path: Path) -> ZiniaoCredentials | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        logger.warning('Failed to read %s: %s', path, exc)
        return None
    company = str(data.get('company') or '').strip()
    username = str(data.get('username') or '').strip()
    enc_pw = str(data.get('encrypted_password') or '').strip()
    plain_pw = str(data.get('password') or '').strip()
    password = ''
    if enc_pw:
        try:
            password = decrypt_password(enc_pw)
        except Exception as exc:
            logger.warning('Failed to decrypt password in %s: %s', path, exc)
            return None
    elif plain_pw:
        password = plain_pw
    if not (company and username and password):
        return None
    try:
        port = int(data.get('socket_port') or DEFAULT_SOCKET_PORT)
    except (TypeError, ValueError):
        port = DEFAULT_SOCKET_PORT
    client_path = (
        str(data.get('client_path') or '').strip() or DEFAULT_CLIENT_PATH
    )
    return ZiniaoCredentials(
        company=company,
        username=username,
        password=password,
        socket_port=port,
        client_path=client_path,
        source='ziniao-mcp.json',
    )


def _load_from_vibe_db(vibe_dir: Path) -> ZiniaoCredentials | None:
    db_path = vibe_dir / 'data' / 'vibe_seller.db'
    if not db_path.is_file():
        return None
    try:
        con = sqlite3.connect(str(db_path), timeout=5.0)
        try:
            row = con.execute(
                'SELECT company, username, encrypted_password, '
                'socket_port, client_path '
                'FROM ziniao_accounts '
                'ORDER BY updated_at DESC, created_at DESC LIMIT 1'
            ).fetchone()
        finally:
            con.close()
    except sqlite3.Error as exc:
        logger.debug('Could not read ziniao_accounts from %s: %s', db_path, exc)
        return None
    if not row:
        return None
    company, username, enc_pw, socket_port, client_path = row
    if not (company and username and enc_pw):
        return None
    try:
        password = decrypt_password(str(enc_pw))
    except Exception as exc:
        logger.warning('Could not decrypt ziniao_accounts password: %s', exc)
        return None
    return ZiniaoCredentials(
        company=str(company).strip(),
        username=str(username).strip(),
        password=password,
        socket_port=int(socket_port or DEFAULT_SOCKET_PORT),
        client_path=str(client_path or DEFAULT_CLIENT_PATH).strip()
        or DEFAULT_CLIENT_PATH,
        source='vibe_seller.db',
    )


def _load_from_ziniao_webdriver_json(
    home_dir: Path | None = None,
) -> ZiniaoCredentials | None:
    """Optional fallback to ``~/.ziniao/webdriver.json`` if configured."""
    base = home_dir or Path.home()
    path = base / '.ziniao' / 'webdriver.json'
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    user_info = data.get('user_info') if isinstance(data, dict) else None
    if not isinstance(user_info, dict):
        return None
    company = str(user_info.get('company') or '').strip()
    username = str(user_info.get('username') or '').strip()
    password = str(user_info.get('password') or '').strip()
    if not (company and username and password):
        return None
    try:
        port = int(data.get('port') or data.get('socket_port') or DEFAULT_SOCKET_PORT)
    except (TypeError, ValueError):
        port = DEFAULT_SOCKET_PORT
    client_path = (
        str(data.get('client_path') or '').strip() or DEFAULT_CLIENT_PATH
    )
    return ZiniaoCredentials(
        company=company,
        username=username,
        password=password,
        socket_port=port,
        client_path=client_path,
        source='~/.ziniao/webdriver.json',
    )


def load_ziniao_credentials_sync(
    vibe_dir: Path | None = None,
) -> ZiniaoCredentials | None:
    """Resolve Ziniao credentials synchronously (env -> json -> vibe_seller.db -> ~/.ziniao)."""
    root = vibe_dir or VIBE_SELLER_DIR
    return (
        _load_from_env()
        or _load_from_json(config_path(root))
        or _load_from_vibe_db(root)
        or _load_from_ziniao_webdriver_json(root.parent)
    )


async def load_ziniao_credentials(
    vibe_dir: Path | None = None,
) -> ZiniaoCredentials | None:
    """Resolve Ziniao credentials off the event loop."""
    return await asyncio.to_thread(load_ziniao_credentials_sync, vibe_dir)


def save_ziniao_credentials_sync(
    *,
    company: str,
    username: str,
    password: str,
    socket_port: int = DEFAULT_SOCKET_PORT,
    client_path: str = DEFAULT_CLIENT_PATH,
    vibe_dir: Path | None = None,
) -> Path:
    """Save encrypted Ziniao credentials to ``~/.vibe-seller/ziniao-mcp.json``."""
    target = config_path(vibe_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        'company': company.strip(),
        'username': username.strip(),
        'encrypted_password': encrypt_password(password.strip()),
        'socket_port': int(socket_port),
        'client_path': client_path.strip() or DEFAULT_CLIENT_PATH,
        'updated_at': datetime.now(UTC).isoformat(),
    }
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8',
    )
    return target

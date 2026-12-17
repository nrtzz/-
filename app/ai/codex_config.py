"""Task-local Codex configuration for OpenAI Responses profiles.

Codex must not inherit the desktop user's global provider, authentication,
or MCP configuration.  Each Vibe Seller task therefore gets an isolated
``CODEX_HOME`` whose config contains only the selected Responses endpoint
and the MCP servers registered for that task (both local stdio servers and
enabled remote HTTP/Streamable HTTP custom MCP servers).
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil

_MANAGED_SKILLS_MARKER = '.vibe-seller-managed'


def _toml_string(value: object) -> str:
    """Encode a value as a TOML basic string.

    JSON string escaping is a strict subset of the escaping accepted by
    TOML basic strings for the values used here (paths, URLs, arguments,
    and environment values).
    """
    return json.dumps(str(value), ensure_ascii=False)


def _toml_array(values: list[object]) -> str:
    return '[' + ', '.join(_toml_string(value) for value in values) + ']'


def _toml_inline_table(values: dict[str, object]) -> str:
    items = ', '.join(
        f'{_toml_string(key)} = {_toml_string(value)}'
        for key, value in sorted(values.items())
    )
    return '{' + items + '}'


def write_codex_config(
    codex_home: Path,
    *,
    base_url: str,
    model: str,
    mcp_servers: dict[str, dict],
) -> Path:
    """Write the isolated provider and MCP configuration."""
    codex_home.mkdir(parents=True, exist_ok=True)
    lines = [
        'model_provider = "vibe_openai"',
        f'model = {_toml_string(model)}',
        '',
        '[analytics]',
        'enabled = false',
        '',
        '[model_providers.vibe_openai]',
        'name = "Vibe Seller OpenAI Responses"',
        f'base_url = {_toml_string(base_url.rstrip("/"))}',
        'wire_api = "responses"',
        'env_key = "VIBE_OPENAI_API_KEY"',
        'requires_openai_auth = false',
        'supports_websockets = false',
    ]

    for name, config in sorted(mcp_servers.items()):
        if not isinstance(config, dict):
            continue
        command = config.get('command')
        url = config.get('url')
        if command:
            lines.extend([
                '',
                f'[mcp_servers.{_toml_string(name)}]',
                f'command = {_toml_string(command)}',
                f'args = {_toml_array(list(config.get("args") or []))}',
            ])
            if config.get('cwd'):
                lines.append(f'cwd = {_toml_string(config["cwd"])}')
            if config.get('env'):
                lines.append(
                    f'env = {_toml_inline_table(dict(config["env"]))}'
                )
        elif url:
            lines.extend([
                '',
                f'[mcp_servers.{_toml_string(name)}]',
                f'url = {_toml_string(url)}',
            ])
            headers = config.get('headers') or config.get('http_headers')
            if isinstance(headers, dict) and headers:
                lines.append(
                    f'http_headers = {_toml_inline_table(dict(headers))}'
                )

    path = codex_home / 'config.toml'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return path


def prepare_codex_skills(task_dir: Path) -> Path | None:
    """Expose task-local Vibe skills through Codex's ``.agents`` path.

    The task workspace already owns an authoritative copy at
    ``.claude/skills``.  A managed second view keeps the two runtimes
    equivalent without installing anything into the user's global Codex
    directory.  It is rebuilt on every session so remote skill syncs and
    retries cannot leave a stale catalog behind.
    """
    source = task_dir / '.claude' / 'skills'
    if not source.is_dir():
        return None

    agents_dir = task_dir / '.agents'
    destination = agents_dir / 'skills'
    marker = agents_dir / _MANAGED_SKILLS_MARKER
    destination_present = destination.exists() or destination.is_symlink()
    if destination_present and not marker.exists():
        raise RuntimeError(
            'Task workspace already has an unmanaged .agents/skills '
            'directory; Vibe Seller will not overwrite it'
        )
    if marker.exists() and destination_present:
        if destination.is_dir() and not destination.is_symlink():
            shutil.rmtree(destination)
        else:
            destination.unlink()
    agents_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination, dirs_exist_ok=True)
    marker.write_text('managed by Vibe Seller\n', encoding='utf-8')
    return destination

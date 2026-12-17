"""Workspace assistant session powered by ``codex app-server``.

Mirrors ``WorkspaceAgentSession`` (SSE-only messages, multi-turn open
process, ``ws_assistant_turn_done`` per turn, restricted skill-only MCP)
so users running exclusively on OpenAI Responses profiles never fall
back to the Claude Code CLI.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
import sys

from app.ai.codex_backend import CodexAgentSession
from app.ai.codex_backend_stream import CodexRPCError
from app.ai.compaction import build_history_prompt, dump_history_file
from app.ai.profiles import DEFAULT_PROFILE_ID
from app.auth import create_token
from app.config import AI_BOT_USER_ID, BACKEND_PORT, BASE_DIR
from app.events.bus import event_bus
from app.workspace.manager import VIBE_SELLER_DIR

logger = logging.getLogger(__name__)

ASSISTANT_SKILL_TOOLS = ','.join((
    'vibe_seller_list_skills',
    'vibe_seller_save_skill',
    'vibe_seller_import_skill',
))


class CodexWorkspaceAgentSession(CodexAgentSession):
    """Multi-turn workspace assistant session on the Codex backend."""

    turn_in_flight: bool = False

    def __init__(
        self,
        session_key: str,
        prompt: str,
        system_prompt_extra: str = '',
        profile_id: str = DEFAULT_PROFILE_ID,
        message_history: list[dict] | None = None,
        on_result: Callable[[str], None] | None = None,
    ):
        super().__init__(
            task_id=session_key,
            prompt=prompt,
            system_prompt_extra=system_prompt_extra,
            mode='workspace',
            profile_id=profile_id,
            message_history=message_history or [],
            no_store=False,
            task_dir=VIBE_SELLER_DIR,
            persist_prompt=False,
        )
        self._on_result = on_result

    async def _emit_ephemeral(self, role: str, content: str):
        await event_bus.emit(
            'ws_assistant_message',
            {
                'session_key': self.task_id,
                'role': role,
                'content': content,
            },
        )

    async def _emit_message(self, role: str, content: str):
        await self._emit_ephemeral(role, content)

    async def _persist_session_id(self, session_id: str):
        return None

    async def _persist_opening_prompt(self):
        return None

    async def _persist_todos(self, todos: list[dict]):
        return None

    async def _build_mcp_servers(self) -> dict[str, dict]:
        token = create_token(AI_BOT_USER_ID, 'ai_bot')
        return {
            'vibe-seller': {
                'command': sys.executable,
                'args': [
                    '-m',
                    'app.mcp_server',
                    '--token',
                    token,
                    '--port',
                    str(BACKEND_PORT),
                    '--tools',
                    ASSISTANT_SKILL_TOOLS,
                ],
                'cwd': str(BASE_DIR),
                'env': {'PYTHONPATH': str(BASE_DIR)},
            }
        }

    def _prompt_with_history(self) -> str:
        history = [
            {'role': m['role'], 'content': m['content']}
            for m in self.message_history
            if m.get('role') in ('user', 'assistant')
        ]
        if not history:
            return self.prompt
        context = build_history_prompt(
            history, dump_history_file(self.task_id, history)
        )
        return f'{context}\n\n---\n\n{self.prompt}'

    async def _start_turn(self, text: str, *, phase: str):
        self.turn_in_flight = True
        try:
            await super()._start_turn(text, phase=phase)
        except Exception:
            self.turn_in_flight = False
            raise

    async def start(self):
        # Fold history the same way WorkspaceAgentSession does, then start.
        self.prompt = await asyncio.to_thread(self._prompt_with_history)
        self.message_history = []
        await super().start()

    async def _after_turn_completed(self, turn: dict):
        async with self._completion_lock:
            turn_id = str(turn.get('id', ''))
            for item in turn.get('items') or []:
                await self._handle_item(item, 'item/completed', turn_id)
            status = turn.get('status', '')
            error = turn.get('error') or {}
            error_text = (
                error.get('message') if isinstance(error, dict) else str(error)
            )
            self.turn_in_flight = False
            if status not in ('completed', 'succeeded'):
                if not self._stopping and status != 'interrupted':
                    await self._emit_message(
                        'error', error_text or f'Codex turn {status}'
                    )
                await event_bus.emit(
                    'ws_assistant_turn_done',
                    {'session_key': self.task_id, 'error': True},
                )
                return
            text = '\n\n'.join(
                part for part in self._turn_text.get(turn_id, []) if part
            )
            if text and self._on_result is not None:
                self._on_result(text)
            await event_bus.emit(
                'ws_assistant_turn_done',
                {'session_key': self.task_id, 'error': False},
            )

    async def send_user_message(self, message: str) -> bool:
        if self._stopping or self._input_closed:
            return False
        try:
            await self._start_turn(message, phase='execute')
            return True
        except CodexRPCError:
            return False

    async def _read_loop(self):
        try:
            await super()._read_loop()
        finally:
            self.turn_in_flight = False
            await event_bus.emit(
                'ws_assistant_done', {'session_key': self.task_id}
            )

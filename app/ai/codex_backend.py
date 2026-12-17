"""OpenAI Responses Agent backend powered by ``codex app-server``.

The app server owns the Agent loop (Responses streaming, tools, MCP,
subagents, and thread persistence).  This adapter translates its JSON-RPC
protocol into Vibe Seller's existing task/session contract so the task
orchestrators, SSE UI, plan approval, questions, turn deliverables, and
result gates work the same way as the Claude Code backend.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import json
import logging
import os
from pathlib import Path
import shlex
import shutil
import signal
import sys
from urllib.parse import urlsplit

from sqlalchemy import select

from app.ai.claude_backend_persist import _PersistMixin
from app.ai.claude_backend_utils import (
    apply_agent_venv_path,
    get_next_seq,
)
from app.ai.codex_backend_stream import CodexRPCError, _CodexStreamMixin
from app.ai.codex_backend_turns import _CodexTurnMixin
from app.ai.codex_config import prepare_codex_skills, write_codex_config
from app.ai.compaction import build_history_prompt, dump_history_file
from app.ai.model_path import decide_model_path_async, model_path_candidates
from app.ai.profiles import DEFAULT_PROFILE_ID, ProfileManager
from app.auth import create_token
from app.browser.bh_daemons import LEGACY_DAEMON_PATTERN, kill_bh_daemons
from app.browser.downloads import store_downloads_dir
from app.browser.manager import read_mcp_config
from app.browser.process_utils import kill_with_escalation, taskkill_tree
from app.config import BACKEND_PORT, BASE_DIR
from app.custom_mcp import load_launch_servers
from app.database import async_session
from app.events.bus import event_bus
from app.models.task import Task
from app.models.task_message import TaskMessage
from app.models.user import User
from app.platform import IS_WINDOWS, find_processes_by_pattern
from app.system_proxy import PROXY_VARS
from app.task_reaper import arm_agent_job, win_spawn_creationflags
from app.task_states import TaskStatus
from app.workspace.manager import VIBE_SELLER_DIR, workspace_manager

logger = logging.getLogger(__name__)

_CODEX_RUNTIME_INSTRUCTIONS = """
This is a Vibe Seller task workspace. Follow the supplied Vibe Seller
system instructions and read CLAUDE.md for workspace conventions. Relevant
task-local skills are available under .agents/skills. Use the managed
browser-harness CLI from PATH for browser work. Use the vibe-seller MCP
tools for workspace writes, task results, task errors, and waiting state.
""".strip()


def resolve_codex_command() -> list[str]:
    """Return the app-server command, with a test/deployment override."""
    override = os.environ.get('VIBE_CODEX_APP_SERVER', '').strip()
    if override:
        parts = shlex.split(override, posix=not IS_WINDOWS)
        return [
            p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in ('"', "'") else p
            for p in parts
        ]
    binary = shutil.which('codex') or 'codex'
    return [binary, 'app-server', '--strict-config', '--stdio']


async def _apply_codex_network_path(env: dict[str, str], base_url: str) -> None:
    """Apply the decided proxy/direct path for the OpenAI relay host."""
    candidates = await asyncio.to_thread(model_path_candidates, env, False)
    if not candidates:
        return
    decision = await decide_model_path_async(
        base_url, env, user_settings=False
    )
    host = urlsplit(base_url).hostname or base_url
    if decision.proxy is not None:
        for key in PROXY_VARS:
            env[key] = decision.proxy
        raw = env.get('no_proxy') or env.get('NO_PROXY') or ''
        keep = [
            p.strip()
            for p in raw.split(',')
            if p.strip() and p.strip() not in ('*', host)
        ]
        val = ','.join(dict.fromkeys(keep))
        env['NO_PROXY'] = val
        env['no_proxy'] = val
    elif decision.usable or decision.forced:
        for key in PROXY_VARS:
            env.pop(key, None)
        raw = env.get('no_proxy') or env.get('NO_PROXY') or ''
        entries = [p.strip() for p in raw.split(',') if p.strip()]
        val = ','.join(dict.fromkeys([*entries, host]))
        env['NO_PROXY'] = val
        env['no_proxy'] = val


class CodexAgentSession(_CodexStreamMixin, _CodexTurnMixin, _PersistMixin):
    """One persistent Codex thread and its app-server subprocess."""

    def __init__(
        self,
        task_id: str,
        prompt: str,
        store_slug: str | None = None,
        system_prompt_extra: str = '',
        mode: str = 'execute',
        profile_id: str = DEFAULT_PROFILE_ID,
        message_history: list[dict] | None = None,
        no_store: bool = False,
        auto_approve_plan: bool = False,
        task_dir: Path | None = None,
        persist_prompt: bool = True,
    ):
        self.task_id = task_id
        self.prompt = prompt
        self.store_slug = store_slug
        self.system_prompt_extra = system_prompt_extra
        self.mode = mode
        self.profile_id = profile_id
        self.message_history = message_history or []
        self.no_store = no_store
        self.auto_approve_plan = auto_approve_plan
        self.task_dir = task_dir
        self.persist_prompt = persist_prompt

        self.resume_session_id: str | None = None
        self.session_id: str | None = None
        self._proc: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None
        self._stderr_task: asyncio.Task | None = None
        self._result_text = ''
        self._last_result_event = ''
        self._last_assistant_text = ''
        self._agent_success = False
        self._is_error_result = False
        self._error_category: str | None = None
        self._recorded_result: str | None = None
        self._recorded_files: list[dict] = []
        self._pending_plan_request_id: str | None = None
        self._plan_approval_event = asyncio.Event()
        self._plan_approved = False
        self._plan_saved = False
        self._plan_park = False
        self._question_park = None
        self.done = asyncio.Event()
        self.plan_saved_event = asyncio.Event()
        self._executing = mode in ('execute', 'auto')
        self._exec_phase_text_parts: list[str] = []
        self._pending_questions: dict[str, dict] = {}
        self._last_pending_questions: dict[str, dict] = {}
        self._answer_events: dict[str, asyncio.Event] = {}
        self._answers: dict[str, dict] = {}
        self._asked_user_question = False
        self._tool_use_since_answer = False
        self._had_tool_use = False
        self._loaded_skills: set[str] = set()
        self._catalog_read = False
        self._status_reconciled = False
        self._stopping = False
        self._input_closed = False
        self._emit_lock = asyncio.Lock()
        self._last_updated_at_bump: datetime | None = None

        self._rpc_id = 0
        self._pending_rpc: dict[str, asyncio.Future] = {}
        self._write_lock = asyncio.Lock()
        self._turn_lock = asyncio.Lock()
        self._completion_lock = asyncio.Lock()
        self._active_turn_id: str | None = None
        self._turn_phases: dict[str, str] = {}
        self._turn_text: dict[str, list[str]] = {}
        self._turn_plans: dict[str, list[str]] = {}
        self._seen_items: set[str] = set()
        self._phase = 'plan' if mode == 'plan_then_execute' else 'execute'
        self._model = ''
        self._codex_home: Path | None = None
        self._question_ids: dict[str, dict[str, str]] = {}
        self._collab_agent_states: dict[str, str] = {}

    def note_recorded_result(
        self, text: str, files: list[dict] | None = None
    ) -> None:
        """Record the deliverable accepted by ``set_task_result`` this turn."""
        self._recorded_result = text
        self._recorded_files = list(files or [])

    def _model_capabilities(self) -> tuple[str | None, bool | None]:
        """Model id and vision flag for opening attachment notices."""
        return (self._model or None, None)

    async def _cleanup_browser_daemons(self):
        """Kill browser-use daemons spawned for this task."""
        if not self.task_id:
            return
        tid8 = self.task_id[:8]
        try:
            await kill_bh_daemons(lambda name: name.endswith(f'-{tid8}'))
            daemons = await find_processes_by_pattern(LEGACY_DAEMON_PATTERN)
            pids: set[int] = set()
            for pid, cmdline in daemons.items():
                if self.task_id in cmdline:
                    pids.add(pid)
                elif '--session' in cmdline and f'-{tid8}' in cmdline:
                    pids.add(pid)
            for pid in pids:
                await kill_with_escalation(pid)
        except Exception:
            pass

    async def start(self):
        """Start app-server, initialize a thread, and launch the turn."""
        await workspace_manager.ensure_init()
        ws_dir = self.task_dir or VIBE_SELLER_DIR
        await asyncio.to_thread(prepare_codex_skills, ws_dir)

        profile_env = await asyncio.to_thread(
            ProfileManager.get_env_for_profile, self.profile_id
        )
        base_url = (profile_env.get('OPENAI_BASE_URL') or '').strip()
        api_key = (profile_env.get('OPENAI_API_KEY') or '').strip()
        self._model = (profile_env.get('OPENAI_MODEL') or '').strip()
        if not base_url or not api_key or not self._model:
            raise RuntimeError(
                'OpenAI Responses profile requires OPENAI_BASE_URL, '
                'OPENAI_API_KEY, and OPENAI_MODEL'
            )

        self._codex_home = VIBE_SELLER_DIR / 'codex' / 'tasks' / self.task_id
        mcp_servers = await self._build_mcp_servers()

        env = profile_env.copy()
        await _apply_codex_network_path(env, base_url)
        env.pop('OPENAI_API_KEY', None)
        env['VIBE_OPENAI_API_KEY'] = api_key
        env['CODEX_HOME'] = str(self._codex_home)
        env['VIBE_TASK_ID'] = self.task_id
        if self.store_slug:
            env['VIBE_STORE_DOWNLOADS'] = store_downloads_dir(self.store_slug)
        env.setdefault('GIT_AUTHOR_NAME', 'Vibe Seller Agent')
        env.setdefault('GIT_AUTHOR_EMAIL', 'agent@vibe-seller.local')
        env.setdefault('GIT_COMMITTER_NAME', 'Vibe Seller Agent')
        env.setdefault('GIT_COMMITTER_EMAIL', 'agent@vibe-seller.local')

        def _prepare_launch_files() -> None:
            write_codex_config(
                self._codex_home,
                base_url=base_url,
                model=self._model,
                mcp_servers=mcp_servers,
            )
            apply_agent_venv_path(env, self.store_slug)

        await asyncio.to_thread(_prepare_launch_files)

        logger.info(
            'Starting Codex agent for task %s (mode=%s, profile=%s, '
            'base_url=%s, model=%s)',
            self.task_id,
            self.mode,
            self.profile_id,
            base_url,
            self._model,
        )
        self._proc = await asyncio.create_subprocess_exec(
            *resolve_codex_command(),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=100 * 1024 * 1024,
            env=env,
            cwd=str(ws_dir),
            start_new_session=True,
            creationflags=win_spawn_creationflags(),
        )
        await arm_agent_job(self.task_id, self._proc.pid)
        self._stderr_task = asyncio.create_task(self._stream_stderr())
        self._task = asyncio.create_task(self._read_loop())

        try:
            await self._rpc(
                'initialize',
                {
                    'clientInfo': {
                        'name': 'vibe-seller',
                        'version': 'openai-responses-v1',
                    },
                    'capabilities': {'experimentalApi': True},
                },
            )
            await self._notify('initialized', {})
            await self._start_or_resume_thread(ws_dir)
            if self.session_id and not self.resume_session_id:
                await self._persist_session_id(self.session_id)

            if self.persist_prompt and not self.message_history:
                await self._persist_opening_prompt()
            prompt = self.prompt
            if not self.resume_session_id and self.message_history:
                history_file = await asyncio.to_thread(
                    dump_history_file, self.task_id, self.message_history
                )
                history_ctx = build_history_prompt(
                    self.message_history, history_file
                )
                if history_ctx:
                    prompt = history_ctx + '\n\n---\n\n' + prompt
            await self._start_turn(prompt, phase=self._phase)
        except Exception:
            self._is_error_result = True
            self._error_category = self._error_category or 'agent_start_failed'
            await self._close_input()
            raise

    async def _build_mcp_servers(self) -> dict[str, dict]:
        """Build the task-scoped MCP set (base + enabled custom + vibe-seller)."""
        config = await asyncio.to_thread(read_mcp_config)
        servers = {
            name: dict(value)
            for name, value in (config.get('mcpServers') or {}).items()
            if name != 'vibe-seller' and isinstance(value, dict)
        }
        for name, cfg in (await load_launch_servers()).items():
            if name != 'vibe-seller' and isinstance(cfg, dict):
                servers[name] = dict(cfg)
        async with async_session() as db:
            result = await db.execute(select(User).where(User.role == 'ai_bot'))
            bot = result.scalars().first()
            token = create_token(
                bot.id if bot else 'system', 'ai_bot' if bot else 'admin'
            )
        servers['vibe-seller'] = {
            'command': sys.executable,
            'args': [
                '-m',
                'app.mcp_server',
                '--token',
                token,
                '--port',
                str(BACKEND_PORT),
                '--task-id',
                self.task_id,
            ],
            'cwd': str(BASE_DIR),
            'env': {'PYTHONPATH': str(BASE_DIR)},
        }
        return servers

    async def _start_or_resume_thread(self, ws_dir: Path):
        sandbox = 'read-only' if self._phase == 'plan' else 'danger-full-access'
        common = {
            'cwd': str(ws_dir),
            'model': self._model,
            'modelProvider': 'vibe_openai',
            'approvalPolicy': 'never',
            'sandbox': sandbox,
            'developerInstructions': self._developer_instructions(),
        }
        result: dict
        if self.resume_session_id:
            try:
                result = await self._rpc(
                    'thread/resume',
                    {'threadId': self.resume_session_id, **common},
                )
            except CodexRPCError:
                logger.warning(
                    'Codex thread %s could not resume for task %s; '
                    'starting a fresh thread with reconstructed history',
                    self.resume_session_id,
                    self.task_id,
                )
                self.resume_session_id = None
                result = await self._rpc(
                    'thread/start', {'ephemeral': False, **common}
                )
        else:
            result = await self._rpc(
                'thread/start', {'ephemeral': False, **common}
            )
        thread = result.get('thread') or {}
        self.session_id = thread.get('id') or result.get('threadId')
        if not self.session_id:
            raise CodexRPCError('Codex did not return a thread id')

    def _developer_instructions(self) -> str:
        parts = [self.system_prompt_extra.strip(), _CODEX_RUNTIME_INSTRUCTIONS]
        return '\n\n'.join(part for part in parts if part)

    async def _start_turn(self, text: str, *, phase: str):
        if not self.session_id:
            raise CodexRPCError(
                'Cannot start turn before thread initialization'
            )
        async with self._turn_lock:
            self._phase = phase
            self._recorded_result = None
            self._recorded_files = []
            plan = phase == 'plan'
            params: dict = {
                'threadId': self.session_id,
                'input': [{'type': 'text', 'text': text}],
                'approvalPolicy': 'never',
                'sandboxPolicy': (
                    {'type': 'readOnly', 'networkAccess': False}
                    if plan
                    else {'type': 'dangerFullAccess'}
                ),
            }
            if plan:
                params['collaborationMode'] = {
                    'mode': 'plan',
                    'settings': {'model': self._model},
                }
            result = await self._rpc('turn/start', params)
            turn = result.get('turn') or {}
            turn_id = turn.get('id')
            if not turn_id:
                raise CodexRPCError('Codex did not return a turn id')
            self._active_turn_id = turn_id
            self._turn_phases[turn_id] = phase
            self._turn_text.setdefault(turn_id, [])
            self._turn_plans.setdefault(turn_id, [])

    async def submit_answer(self, request_id: str, answers: dict) -> bool:
        pending = self._pending_questions.get(request_id)
        if not pending:
            return False
        ids = self._question_ids.get(request_id, {})
        free_text = answers.get('_free_text')
        resolved: dict[str, dict[str, list[str]]] = {}
        for question in pending.get('questions') or []:
            question_id = str(question.get('id', ''))
            text = str(question.get('question', ''))
            value = answers.get(text, answers.get(question_id, free_text))
            if value is None:
                value = ''
            values = value if isinstance(value, list) else [str(value)]
            resolved[ids.get(text) or question_id] = {'answers': values}
        sent = await self._write_json({
            'id': int(request_id) if request_id.isdigit() else request_id,
            'result': {'answers': resolved},
        })
        self._pending_questions.pop(request_id, None)
        self._question_ids.pop(request_id, None)
        self._tool_use_since_answer = False
        return sent

    async def send_user_message(self, message: str) -> bool:
        if self._stopping or self._input_closed:
            return False
        try:
            if self._active_turn_id:
                await self._rpc(
                    'turn/steer',
                    {
                        'threadId': self.session_id,
                        'expectedTurnId': self._active_turn_id,
                        'input': [{'type': 'text', 'text': message}],
                    },
                )
            else:
                await self._start_turn(message, phase='execute')
            return True
        except CodexRPCError:
            return False

    async def approve_plan(self):
        if not self._plan_saved or self._active_turn_id:
            return
        self._plan_approval_event.set()
        await self._continue_after_plan_approval()

    async def reject_plan(self, feedback: str = ''):
        if not self._plan_saved or self._active_turn_id:
            return
        self._plan_approved = False
        self._plan_saved = False
        self.plan_saved_event.clear()
        self._plan_approval_event.set()
        prompt = 'The user rejected the plan. Produce a revised plan only.'
        if feedback:
            prompt += f'\n\nUser feedback:\n{feedback}'
        await self._start_turn(prompt, phase='plan')

    async def stop(self):
        if self._stopping:
            return
        was_running = self.running
        self._stopping = True
        if self._pending_questions:
            self._last_pending_questions = dict(self._pending_questions)
        if self._active_turn_id and self.session_id and was_running:
            try:
                await self._rpc(
                    'turn/interrupt',
                    {
                        'threadId': self.session_id,
                        'turnId': self._active_turn_id,
                    },
                    timeout=3,
                )
            except (CodexRPCError, TimeoutError):
                pass
        await self._finish_session()
        if self._task and not self._task.done():
            try:
                await asyncio.wait_for(asyncio.shield(self._task), timeout=5)
            except TimeoutError:
                await self._force_kill()
        for t in (self._task, self._stderr_task):
            if t and not t.done():
                t.cancel()
                try:
                    await t
                except asyncio.CancelledError:
                    pass
        await self._cleanup_browser_daemons()
        self.done.set()

    async def _finish_session(self):
        if self._pending_questions:
            self._last_pending_questions = dict(self._pending_questions)
        await self._close_input()

    async def _close_input(self):
        if self._input_closed:
            return
        self._input_closed = True
        if self._proc and self._proc.stdin:
            try:
                self._proc.stdin.close()
                await self._proc.stdin.wait_closed()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

    async def _force_kill(self):
        if not self._proc or self._proc.returncode is not None:
            return
        if IS_WINDOWS:
            await taskkill_tree(self._proc.pid, timeout=2)
        else:
            try:
                os.killpg(self._proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    @property
    def running(self) -> bool:
        return bool(
            self._proc
            and self._proc.returncode is None
            and not self._input_closed
            and not self._stopping
        )

    async def _emit_ephemeral(self, role: str, content: str):
        await event_bus.emit(
            'task_message',
            {
                'task_id': self.task_id,
                'role': role,
                'content': content,
            },
        )
        await self._maybe_bump_updated_at()

    async def _emit_message(self, role: str, content: str):
        await self._emit_ephemeral(role, content)
        try:
            async with self._emit_lock:
                async with async_session() as db:
                    seq = await get_next_seq(db, self.task_id)
                    db.add(
                        TaskMessage(
                            task_id=self.task_id,
                            role=role,
                            content=content,
                            seq=seq,
                        )
                    )
                    task = await db.get(Task, self.task_id)
                    if task:
                        task.updated_at = datetime.now(UTC).isoformat()
                    await db.commit()
        except Exception:
            logger.warning(
                'Failed to persist Codex message for task %s',
                self.task_id,
                exc_info=True,
            )

    async def _maybe_bump_updated_at(self):
        now = datetime.now(UTC)
        if (
            self._last_updated_at_bump
            and (now - self._last_updated_at_bump).total_seconds() < 60
        ):
            return
        self._last_updated_at_bump = now
        try:
            async with async_session() as db:
                task = await db.get(Task, self.task_id)
                if task:
                    task.updated_at = now.isoformat()
                    await db.commit()
        except Exception:
            logger.debug('Failed to bump task heartbeat', exc_info=True)

    async def _persist_todos(self, todos: list[dict]):
        """Save the latest Codex plan steps on the task record."""
        try:
            async with async_session() as db:
                task = await db.get(Task, self.task_id)
                if task:
                    task.todos = json.dumps(todos, ensure_ascii=False)
                    task.updated_at = datetime.now(UTC).isoformat()
                    await db.commit()
        except Exception:
            logger.debug(
                'Failed to persist Codex todos for task %s',
                self.task_id,
                exc_info=True,
            )

    async def _save_design_plan(self, plan_text: str):
        async with async_session() as db:
            task = await db.get(Task, self.task_id)
            if not task:
                return
            try:
                history = json.loads(task.plan_history or '[]')
            except (json.JSONDecodeError, TypeError):
                history = []
            history.append({
                'version': len(history) + 1,
                'content': plan_text,
                'created_at': datetime.now(UTC).isoformat(),
            })
            task.plan_history = json.dumps(history, ensure_ascii=False)
            task.plan = plan_text
            task.status = TaskStatus.PLANNED
            task.session_id = self.session_id
            task.updated_at = datetime.now(UTC).isoformat()
            await db.commit()
        await event_bus.emit(
            'task_update',
            {
                'task_id': self.task_id,
                'status': TaskStatus.PLANNED,
                'plan': plan_text,
                'error': None,
            },
        )

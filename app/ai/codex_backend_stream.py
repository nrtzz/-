"""JSON-RPC transport and event translation for the Codex backend."""

from __future__ import annotations

import asyncio
import json
import logging
import re

from app.ai.claude_backend_utils import AGENT_DEBUG
from app.ai.stop_gates import record_skill_load
from app.errors import categorize_error_text
from app.events.bus import event_bus
from app.workspace.manager import VIBE_SELLER_DIR

logger = logging.getLogger(__name__)

_SKILL_PATH_RE = re.compile(
    r'(?:^|[\\/])(?:\.agents|\.claude)[\\/]skills[\\/]'
    r'([^\\/]+)[\\/]SKILL\.md',
    re.IGNORECASE,
)

_TODO_STATUS = {
    'pending': 'pending',
    'inProgress': 'in_progress',
    'completed': 'completed',
}
_PENDING_AGENT_STATUSES = {'pendingInit', 'running'}


class CodexRPCError(RuntimeError):
    """A JSON-RPC error returned by Codex app-server."""


class _CodexStreamMixin:
    """App-server transport plus task-message/SSE event mapping."""

    async def _read_loop(self):
        try:
            while self._proc and self._proc.stdout:
                line = await self._proc.stdout.readline()
                if not line:
                    break
                raw = line.decode('utf-8', errors='replace').strip()
                if not raw:
                    continue
                try:
                    message = json.loads(raw)
                except json.JSONDecodeError:
                    logger.warning('Codex app-server emitted non-JSON: %s', raw)
                    continue
                if AGENT_DEBUG:
                    logger.info(
                        'AGENT_DEBUG [%s] codex=%s',
                        self.task_id[:8],
                        raw[:4000],
                    )
                if 'id' in message and 'method' not in message:
                    self._resolve_rpc(message)
                elif 'id' in message and 'method' in message:
                    await self._handle_server_request(message)
                elif message.get('method'):
                    await self._handle_notification(message)
            if self._proc:
                await self._proc.wait()
                if (
                    self._proc.returncode
                    and not self._stopping
                    and not self._agent_success
                ):
                    self._is_error_result = True
                    self._error_category = (
                        self._error_category or 'agent_process_error'
                    )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception('Codex stream failed for task %s', self.task_id)
            self._is_error_result = True
            self._last_result_event = str(exc)
            self._error_category = (
                categorize_error_text(str(exc)) or 'agent_stream_error'
            )
        finally:
            self._input_closed = True
            for future in self._pending_rpc.values():
                if not future.done():
                    future.set_exception(CodexRPCError('app-server closed'))
            self._pending_rpc.clear()
            self.done.set()

    async def _stream_stderr(self):
        try:
            while self._proc and self._proc.stderr:
                line = await self._proc.stderr.readline()
                if not line:
                    break
                text = line.decode('utf-8', errors='replace').strip()
                if text:
                    logger.warning(
                        'Codex stderr [%s]: %s', self.task_id[:8], text
                    )
                    if not self._error_category:
                        self._error_category = categorize_error_text(text)
        except asyncio.CancelledError:
            pass

    def _resolve_rpc(self, message: dict):
        request_id = str(message.get('id'))
        future = self._pending_rpc.pop(request_id, None)
        if not future or future.done():
            return
        if message.get('error') is not None:
            error = message['error']
            detail = (
                error.get('message') if isinstance(error, dict) else str(error)
            )
            future.set_exception(CodexRPCError(detail or 'Codex RPC failed'))
        else:
            future.set_result(message.get('result') or {})

    async def _rpc(
        self, method: str, params: dict, *, timeout: float = 30.0
    ) -> dict:
        self._rpc_id += 1
        request_id = str(self._rpc_id)
        future = asyncio.get_running_loop().create_future()
        self._pending_rpc[request_id] = future
        sent = await self._write_json({
            'id': self._rpc_id,
            'method': method,
            'params': params,
        })
        if not sent:
            self._pending_rpc.pop(request_id, None)
            raise CodexRPCError(f'Could not send {method}')
        try:
            return await asyncio.wait_for(future, timeout=timeout)
        finally:
            self._pending_rpc.pop(request_id, None)

    async def _notify(self, method: str, params: dict):
        await self._write_json({'method': method, 'params': params})

    async def _write_json(self, message: dict) -> bool:
        if not self._proc or not self._proc.stdin or self._input_closed:
            return False
        data = (json.dumps(message, ensure_ascii=False) + '\n').encode('utf-8')
        try:
            async with self._write_lock:
                self._proc.stdin.write(data)
                await self._proc.stdin.drain()
            return True
        except (BrokenPipeError, ConnectionResetError, OSError, RuntimeError):
            return False

    async def _handle_server_request(self, message: dict):
        method = message.get('method')
        if method != 'item/tool/requestUserInput':
            await self._write_json({
                'id': message.get('id'),
                'error': {
                    'code': -32601,
                    'message': f'Unsupported server request: {method}',
                },
            })
            return
        request_id = str(message.get('id'))
        params = message.get('params') or {}
        questions = list(params.get('questions') or [])
        self._asked_user_question = True
        self._pending_questions[request_id] = {
            'request_id': request_id,
            'questions': questions,
        }
        self._question_ids[request_id] = {
            str(question.get('question', '')): str(question.get('id', ''))
            for question in questions
        }
        await event_bus.emit(
            'task_questions',
            {
                'task_id': self.task_id,
                'request_id': request_id,
                'questions': questions,
            },
        )

    async def _handle_notification(self, message: dict):
        method = message.get('method', '')
        params = message.get('params') or {}
        if method in ('item/agentMessage/delta', 'item/plan/delta'):
            delta = params.get('delta') or ''
            if delta:
                await self._emit_ephemeral('delta', delta)
            return
        if method in ('item/started', 'item/completed'):
            await self._handle_item(
                params.get('item') or {}, method, params.get('turnId')
            )
            return
        if method == 'turn/plan/updated':
            todos = [
                {
                    'content': str(step.get('step') or ''),
                    'status': _TODO_STATUS.get(
                        str(step.get('status') or ''), 'pending'
                    ),
                }
                for step in (params.get('plan') or [])
                if isinstance(step, dict)
            ]
            await event_bus.emit(
                'task_todos', {'task_id': self.task_id, 'todos': todos}
            )
            await self._persist_todos(todos)
            return
        if method == 'turn/started':
            turn = params.get('turn') or {}
            turn_id = turn.get('id')
            if turn_id:
                self._active_turn_id = turn_id
                self._turn_phases.setdefault(turn_id, self._phase)
            return
        if method == 'turn/completed':
            turn = params.get('turn') or {}
            turn_id = turn.get('id')
            if turn_id == self._active_turn_id:
                self._active_turn_id = None
            asyncio.create_task(self._after_turn_completed(turn))
            return
        if method == 'error':
            error = params.get('error') or params.get('message') or params
            text = (
                error.get('message') if isinstance(error, dict) else str(error)
            )
            self._last_result_event = text
            self._error_category = categorize_error_text(text) or 'agent_error'
            await self._emit_message(
                'agent_event',
                json.dumps(
                    {'event': 'codex_error', 'message': text},
                    ensure_ascii=False,
                ),
            )
        elif method == 'warning':
            await self._emit_message(
                'agent_event', json.dumps(params, ensure_ascii=False)
            )

    async def _handle_item(
        self, item: dict, method: str, turn_id: str | None = None
    ):
        item_id = str(item.get('id', ''))
        if method == 'item/completed' and item_id in self._seen_items:
            return
        if method == 'item/completed' and item_id:
            self._seen_items.add(item_id)
        item_type = item.get('type', '')
        turn_id = turn_id or self._active_turn_id or ''
        phase = self._turn_phases.get(turn_id, self._phase)

        if item_type == 'agentMessage' and method == 'item/completed':
            text = item.get('text') or ''
            if text:
                self._turn_text.setdefault(turn_id, []).append(text)
                self._last_assistant_text = text
                if phase == 'execute':
                    self._exec_phase_text_parts.append(text)
                await self._emit_message('assistant', text)
            return
        if item_type == 'plan' and method == 'item/completed':
            text = item.get('text') or ''
            if text:
                self._turn_plans.setdefault(turn_id, []).append(text)
                await self._emit_message('assistant', text)
            return
        if item_type == 'reasoning' and method == 'item/completed':
            thinking = self._reasoning_text(item)
            if thinking:
                await self._emit_message('thinking', thinking)
            return
        if item_type == 'userMessage':
            for content in item.get('content') or []:
                if content.get('type') == 'skill':
                    await self._record_skill(
                        content.get('name'), content.get('path')
                    )
            return
        tool_types = {
            'commandExecution',
            'fileChange',
            'mcpToolCall',
            'dynamicToolCall',
            'collabAgentToolCall',
            'subAgentActivity',
            'webSearch',
            'imageView',
            'imageGeneration',
        }
        if item_type in tool_types:
            self._had_tool_use = True
            self._tool_use_since_answer = True
            await self._track_item_capabilities(item)
            role = 'tool_use' if method == 'item/started' else 'tool_result'
            await self._emit_message(role, self._tool_event(item))

    def _reasoning_text(self, item: dict) -> str:
        values: list[str] = []
        for key in ('summary', 'content'):
            value = item.get(key) or []
            if isinstance(value, str):
                values.append(value)
            elif isinstance(value, list):
                for entry in value:
                    if isinstance(entry, str):
                        values.append(entry)
                    elif isinstance(entry, dict):
                        values.append(
                            str(entry.get('text') or entry.get('summary') or '')
                        )
        return '\n'.join(value for value in values if value)

    def _tool_event(self, item: dict) -> str:
        item_type = item.get('type', '')
        tool = {
            'commandExecution': 'Bash',
            'fileChange': 'FileChange',
            'mcpToolCall': (
                f'mcp__{item.get("server", "")}__{item.get("tool", "")}'
            ),
            'dynamicToolCall': item.get('tool', 'DynamicTool'),
            'collabAgentToolCall': item.get('tool', 'Agent'),
            'subAgentActivity': 'AgentActivity',
            'webSearch': 'WebSearch',
            'imageView': 'ImageView',
            'imageGeneration': 'ImageGeneration',
        }.get(item_type, item_type)
        return json.dumps(
            {'tool': tool, 'input': item},
            ensure_ascii=False,
            default=str,
        )

    async def _track_item_capabilities(self, item: dict):
        item_type = item.get('type')
        if item_type == 'commandExecution':
            await self._record_skill(None, item.get('command'))
            for action in item.get('commandActions') or []:
                path = action.get('path')
                await self._record_skill(None, path)
                if path and str(path).endswith('CATALOG.md'):
                    self._catalog_read = True
        elif item_type == 'collabAgentToolCall':
            for agent_id, state in (item.get('agentsStates') or {}).items():
                if isinstance(state, dict):
                    self._collab_agent_states[str(agent_id)] = str(
                        state.get('status') or ''
                    )
        elif item_type == 'mcpToolCall':
            arguments = item.get('arguments') or {}
            if isinstance(arguments, dict):
                await self._record_skill(
                    arguments.get('skill'), arguments.get('path')
                )

    def _collab_agents_pending_reason(self) -> str | None:
        pending = sorted(
            agent_id
            for agent_id, status in self._collab_agent_states.items()
            if status in _PENDING_AGENT_STATUSES
        )
        if not pending:
            return None
        return (
            'Delegated Codex agents are still running: '
            + ', '.join(pending)
            + '. Wait for them and incorporate their results before finishing.'
        )

    def _resolve_valid_skill(self, name: object, path: object) -> str | None:
        skill = str(name or '').strip()
        path_text = str(path or '').strip()
        if not skill and path_text:
            match = _SKILL_PATH_RE.search(path_text.replace('"', ''))
            if match:
                skill = match.group(1)
        if not skill:
            return None
        skill_md = (
            (self.task_dir or VIBE_SELLER_DIR)
            / '.claude'
            / 'skills'
            / skill
            / 'SKILL.md'
        )
        return skill if skill_md.is_file() else None

    async def _record_skill(self, name: object, path: object):
        skill = await asyncio.to_thread(self._resolve_valid_skill, name, path)
        if not skill:
            return
        self._loaded_skills.add(skill)
        await asyncio.to_thread(record_skill_load, self.task_id, skill)

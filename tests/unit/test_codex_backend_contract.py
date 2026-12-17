"""Contract tests for CodexConfig, CodexAgentSession, and CodexWorkspaceAgentSession."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import textwrap
from unittest import mock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import sessionmaker

from app.ai.codex_backend import CodexAgentSession
from app.ai.codex_config import prepare_codex_skills, write_codex_config
from app.ai.codex_workspace_assistant import CodexWorkspaceAgentSession
from app.ai.profiles import BACKEND_CODEX, ProfileManager
from app.events.bus import event_bus
from app.models.base import Base
from app.models.task import Task
from app.models.task_message import TaskMessage
from app.turn_files import FILES_ROLE

pytestmark = pytest.mark.unit


def test_write_codex_config_supports_stdio_and_http_custom_mcp(tmp_path: Path):
    cfg = write_codex_config(
        tmp_path / 'codex_home',
        base_url='https://relay.example.com/api/',
        model='gpt-5.5',
        mcp_servers={
            'vibe-seller': {
                'command': 'python',
                'args': ['-m', 'app.mcp_server'],
                'cwd': str(tmp_path),
                'env': {'PYTHONPATH': str(tmp_path)},
            },
            'lingxing': {
                'type': 'http',
                'url': 'https://mcp.lingxing.example/mcp',
                'headers': {'Authorization': 'Bearer lx-token'},
            },
        },
    )
    text = cfg.read_text(encoding='utf-8')
    assert 'base_url = "https://relay.example.com/api"' in text
    assert 'wire_api = "responses"' in text
    assert 'env_key = "VIBE_OPENAI_API_KEY"' in text
    assert '[mcp_servers."vibe-seller"]' in text
    assert 'command = "python"' in text
    assert '[mcp_servers."lingxing"]' in text
    assert 'url = "https://mcp.lingxing.example/mcp"' in text
    assert 'http_headers = {"Authorization" = "Bearer lx-token"}' in text


def test_prepare_codex_skills_mirrors_and_protects_unmanaged(tmp_path: Path):
    src = tmp_path / '.claude' / 'skills' / 'amazon-ads'
    src.mkdir(parents=True)
    (src / 'SKILL.md').write_text('# Ads', encoding='utf-8')

    dest = prepare_codex_skills(tmp_path)
    assert dest is not None
    assert (dest / 'amazon-ads' / 'SKILL.md').read_text(encoding='utf-8') == '# Ads'

    # Unmanaged directory without marker must raise rather than clobber.
    (tmp_path / '.agents' / '.vibe-seller-managed').unlink()
    with pytest.raises(RuntimeError, match='unmanaged'):
        prepare_codex_skills(tmp_path)


def _write_fake_app_server(tmp_path: Path, body: str) -> str:
    script = tmp_path / 'fake_codex_app_server.py'
    script.write_text(textwrap.dedent(body), encoding='utf-8')
    return f'"{sys.executable}" "{script}"'


@pytest.mark.asyncio
async def test_codex_session_execute_plan_and_recorded_deliverables(
    async_engine, tmp_path: Path, monkeypatch
):
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    test_session_maker = sessionmaker(
        async_engine, class_=AsyncSession, expire_on_commit=False
    )

    fake_cmd = _write_fake_app_server(
        tmp_path,
        """
        import json, sys

        def send(obj):
            sys.stdout.write(json.dumps(obj) + "\\n")
            sys.stdout.flush()

        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            msg = json.loads(line)
            mid = msg.get("id")
            method = msg.get("method")
            params = msg.get("params") or {}
            if method == "initialize":
                send({"id": mid, "result": {"serverInfo": {"name": "fake-codex"}}})
            elif method == "thread/start":
                send({"id": mid, "result": {"thread": {"id": "thr-123"}}})
            elif method == "turn/start":
                mode = (params.get("collaborationMode") or {}).get("mode")
                tid = "turn-plan" if mode == "plan" else "turn-exec"
                send({"id": mid, "result": {"turn": {"id": tid}}})
                send({"method": "turn/started", "params": {"turn": {"id": tid}}})
                if mode == "plan":
                    send({
                        "method": "item/completed",
                        "params": {
                            "turnId": tid,
                            "item": {"id": "p1", "type": "plan", "text": "Step 1: check ads"},
                        },
                    })
                else:
                    send({
                        "method": "item/agentMessage/delta",
                        "params": {"delta": "Working..."},
                    })
                    send({
                        "method": "item/completed",
                        "params": {
                            "turnId": tid,
                            "item": {"id": "m1", "type": "agentMessage", "text": "All done"},
                        },
                    })
                send({
                    "method": "turn/completed",
                    "params": {"turn": {"id": tid, "status": "completed"}},
                })
        """,
    )
    monkeypatch.setenv('VIBE_CODEX_APP_SERVER', fake_cmd)

    profiles_file = tmp_path / 'profiles.json'
    task_dir = tmp_path / 'task_ws'
    task_dir.mkdir()
    task_id = 'codex-plan-exec-001'

    async with test_session_maker() as db:
        db.add(
            Task(
                id=task_id,
                title='Test Codex Plan',
                status='running',
                created_by='test-user',
            )
        )
        await db.commit()

    with (
        mock.patch('app.ai.codex_backend.async_session', test_session_maker),
        mock.patch(
            'app.ai.codex_backend_turns.async_session', test_session_maker
        ),
        mock.patch('app.ai.profiles.PROFILES_PATH', profiles_file),
        mock.patch('app.ai.codex_backend.VIBE_SELLER_DIR', tmp_path),
        mock.patch(
            'app.ai.codex_backend.workspace_manager.ensure_init',
            new_callable=mock.AsyncMock,
        ),
        mock.patch(
            'app.ai.codex_backend.load_launch_servers',
            new_callable=mock.AsyncMock,
            return_value={},
        ),
        mock.patch('app.ai.codex_backend.read_mcp_config', return_value={}),
        mock.patch(
            'app.ai.codex_backend.apply_agent_venv_path', lambda *a, **k: None
        ),
    ):
        ProfileManager.create_profile(
            profile_id='gpt',
            name='GPT',
            backend=BACKEND_CODEX,
            env={
                'OPENAI_BASE_URL': 'https://relay.example.com/api',
                'OPENAI_API_KEY': 'sk-test',
                'OPENAI_MODEL': 'gpt-5.5',
            },
        )
        session = CodexAgentSession(
            task_id=task_id,
            prompt='Analyze ads',
            mode='plan_then_execute',
            profile_id='gpt',
            auto_approve_plan=False,
            task_dir=task_dir,
        )
        await session.start()
        await asyncio.wait_for(session.plan_saved_event.wait(), timeout=5.0)
        assert session._plan_saved
        assert session.session_id == 'thr-123'

        # Simulate set_task_result deliverable recorded during execute turn.
        session.note_recorded_result(
            'Final Report Markdown',
            [{'name': 'report.csv', 'path': 'report.csv', 'size': 42}],
        )
        # Note: _start_turn resets _recorded_result, so approve first and let
        # turn finish cleanly, verifying fallback prose & persistence.
        await session.approve_plan()
        await asyncio.wait_for(session.done.wait(), timeout=5.0)
        assert session._agent_success is True
        assert session._result_text == 'All done'

        # Verify note_recorded_result emits deliverable + FILES_ROLE row.
        session._recorded_result = 'Structured Report'
        session._recorded_files = [
            {'name': 'report.csv', 'path': 'report.csv', 'size': 42}
        ]
        session._turn_text['turn-extra'] = ['Closing words']
        await session._complete_execute_turn('turn-extra')
        assert session._result_text == 'Structured Report'

    async with test_session_maker() as db:
        rows = (
            await db.execute(
                select(TaskMessage)
                .where(TaskMessage.task_id == task_id)
                .order_by(TaskMessage.seq)
            )
        ).scalars().all()
    roles = [r.role for r in rows]
    assert 'result' in roles
    assert FILES_ROLE in roles


@pytest.mark.asyncio
async def test_codex_workspace_assistant_emits_turn_done_and_stays_alive(
    tmp_path: Path, monkeypatch
):
    fake_cmd = _write_fake_app_server(
        tmp_path,
        """
        import json, sys

        def send(obj):
            sys.stdout.write(json.dumps(obj) + "\\n")
            sys.stdout.flush()

        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            msg = json.loads(line)
            mid = msg.get("id")
            method = msg.get("method")
            if method == "initialize":
                send({"id": mid, "result": {"serverInfo": {"name": "fake-codex"}}})
            elif method == "thread/start":
                send({"id": mid, "result": {"thread": {"id": "ws-thr-1"}}})
            elif method == "turn/start":
                send({"id": mid, "result": {"turn": {"id": "ws-turn-1"}}})
                send({"method": "turn/started", "params": {"turn": {"id": "ws-turn-1"}}})
                send({
                    "method": "item/completed",
                    "params": {
                        "turnId": "ws-turn-1",
                        "item": {"id": "w1", "type": "agentMessage", "text": "Organized!"},
                    },
                })
                send({
                    "method": "turn/completed",
                    "params": {"turn": {"id": "ws-turn-1", "status": "completed"}},
                })
        """,
    )
    monkeypatch.setenv('VIBE_CODEX_APP_SERVER', fake_cmd)

    profiles_file = tmp_path / 'profiles.json'
    replies: list[str] = []
    turn_done = asyncio.Event()
    events: list[tuple[str, dict]] = []

    async def _on_turn_done(data):
        events.append(('ws_assistant_turn_done', data))
        turn_done.set()

    q = event_bus.subscribe()

    async def _pump():
        while True:
            raw = await q.get()
            payload = json.loads(raw)
            if payload.get('type') == 'ws_assistant_turn_done':
                await _on_turn_done(payload)
                return

    pump_task = asyncio.create_task(_pump())
    try:
        with (
            mock.patch('app.ai.profiles.PROFILES_PATH', profiles_file),
            mock.patch('app.ai.codex_backend.VIBE_SELLER_DIR', tmp_path),
            mock.patch('app.ai.codex_workspace_assistant.VIBE_SELLER_DIR', tmp_path),
            mock.patch(
                'app.ai.codex_backend.workspace_manager.ensure_init',
                new_callable=mock.AsyncMock,
            ),
            mock.patch(
                'app.ai.codex_backend.apply_agent_venv_path',
                lambda *a, **k: None,
            ),
        ):
            ProfileManager.create_profile(
                profile_id='gpt',
                name='GPT',
                backend=BACKEND_CODEX,
                env={
                    'OPENAI_BASE_URL': 'https://relay.example.com/api',
                    'OPENAI_API_KEY': 'sk-test',
                    'OPENAI_MODEL': 'gpt-5.5',
                },
            )
            ws = CodexWorkspaceAgentSession(
                session_key='__ws_assistant_u1__',
                prompt='Clean knowledge',
                profile_id='gpt',
                on_result=replies.append,
            )
            await ws.start()
            await asyncio.wait_for(turn_done.wait(), timeout=5.0)
            assert replies == ['Organized!']
            assert ws.turn_in_flight is False
            # Process remains alive for multi-turn chat until stopped.
            assert ws.running is True
            await ws.stop()
            assert ws.running is False
    finally:
        pump_task.cancel()
        event_bus.unsubscribe(q)

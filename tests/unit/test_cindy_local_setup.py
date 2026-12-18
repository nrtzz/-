"""Unit tests for the per-seat local Cindy setup helper."""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import sessionmaker

from app.ai.profile_validation import ProfileValidationResult
from app.ai.profiles import (
    BACKEND_CODEX,
    PROTOCOL_OPENAI_RESPONSES,
    ProfileManager,
)
from app.api_tokens import find_token
from app.config import DEFAULT_USER_ID
from app.models.base import Base
from app.models.user import User
from scripts import cindy_local_setup as setup_mod

pytestmark = pytest.mark.unit


def test_load_company_env_parses_comments_and_quotes(tmp_path: Path):
    assert setup_mod.load_company_env(tmp_path) == {}

    (tmp_path / setup_mod.COMPANY_ENV_FILE).write_text(
        '\n'.join([
            '# Company defaults',
            'OPENAI_BASE_URL="https://relay.company.internal/api"',
            "OPENAI_MODEL='gpt-6.1-sol'",
            'PROFILE_NAME = 公司 OpenAI 中转',
            '# OPENAI_API_KEY=ignored',
            'EMPTY_VAL=',
        ]),
        encoding='utf-8',
    )
    loaded = setup_mod.load_company_env(tmp_path)
    assert loaded == {
        'OPENAI_BASE_URL': 'https://relay.company.internal/api',
        'OPENAI_MODEL': 'gpt-6.1-sol',
        'PROFILE_NAME': '公司 OpenAI 中转',
    }


@pytest.mark.asyncio
async def test_configure_openai_profile_and_default_user(
    async_engine, tmp_path: Path
):
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = sessionmaker(
        async_engine, class_=AsyncSession, expire_on_commit=False
    )

    async with session_maker() as db:
        db.add(
            User(
                id=DEFAULT_USER_ID,
                username='admin',
                email='admin@local',
                password_hash='hash',
                role='admin',
                is_active=True,
                default_profile_id='default',
            )
        )
        await db.commit()

    (tmp_path / setup_mod.COMPANY_ENV_FILE).write_text(
        'OPENAI_BASE_URL=https://relay.example.com/v1/\nOPENAI_MODEL=gpt-6.1-sol\n',
        encoding='utf-8',
    )
    profiles_file = tmp_path / 'profiles.json'

    with (
        mock.patch('app.ai.profiles.PROFILES_PATH', profiles_file),
        mock.patch.object(setup_mod, 'async_session', session_maker),
        mock.patch.object(
            setup_mod, 'init_db', new_callable=mock.AsyncMock
        ),
        mock.patch.object(
            setup_mod,
            'validate_profile_env',
            new_callable=mock.AsyncMock,
            return_value=ProfileValidationResult(
                ok=True, reported_model='gpt-6.1-sol'
            ),
        ) as mock_val,
    ):
        saved = await setup_mod.configure_openai_profile_interactive(
            repo_root=tmp_path,
            api_key='sk-company-test-123',
            non_interactive=True,
        )

    assert saved['id'] == setup_mod.DEFAULT_PROFILE_ID
    assert saved['backend'] == BACKEND_CODEX
    assert saved['protocol'] == PROTOCOL_OPENAI_RESPONSES
    assert saved['env']['OPENAI_BASE_URL'] == 'https://relay.example.com/v1'
    assert saved['env']['OPENAI_MODEL'] == 'gpt-6.1-sol'
    assert saved['env']['OPENAI_API_KEY'] == 'sk-company-test-123'
    mock_val.assert_awaited_once()

    async with session_maker() as db:
        user = await db.get(User, DEFAULT_USER_ID)
        assert user is not None
        assert user.default_profile_id == setup_mod.DEFAULT_PROFILE_ID

    with mock.patch('app.ai.profiles.PROFILES_PATH', profiles_file):
        fetched = ProfileManager.get_profile(setup_mod.DEFAULT_PROFILE_ID)
        assert fetched is not None
        assert fetched['backend'] == BACKEND_CODEX

    # Updating an existing codex profile must also work via update_profile(id, dict).
    with (
        mock.patch('app.ai.profiles.PROFILES_PATH', profiles_file),
        mock.patch.object(setup_mod, 'async_session', session_maker),
        mock.patch.object(
            setup_mod, 'init_db', new_callable=mock.AsyncMock
        ),
        mock.patch.object(
            setup_mod,
            'validate_profile_env',
            new_callable=mock.AsyncMock,
            return_value=ProfileValidationResult(
                ok=True, reported_model='gpt-6.2 sol'
            ),
        ),
    ):
        updated = await setup_mod.configure_openai_profile_interactive(
            repo_root=tmp_path,
            model='gpt-6.2 sol',
            non_interactive=True,
        )
    assert updated['id'] == setup_mod.DEFAULT_PROFILE_ID
    assert updated['env']['OPENAI_MODEL'] == 'gpt-6.2 sol'


@pytest.mark.asyncio
async def test_ensure_cindy_token_reuses_valid_cache_and_rotates_on_revoke(
    async_engine, tmp_path: Path
):
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_maker = sessionmaker(
        async_engine, class_=AsyncSession, expire_on_commit=False
    )

    with (
        mock.patch.object(setup_mod, 'async_session', session_maker),
        mock.patch.object(
            setup_mod, 'init_db', new_callable=mock.AsyncMock
        ),
    ):
        token1, created1 = await setup_mod.ensure_cindy_token(
            vibe_dir=tmp_path
        )
        assert created1 is True
        assert token1.startswith('vst_')

        # Second run reuses the exact same token without breaking Cindy.
        token2, created2 = await setup_mod.ensure_cindy_token(
            vibe_dir=tmp_path
        )
        assert created2 is False
        assert token2 == token1

        # Revoking in DB forces automatic re-issue on next run.
        async with session_maker() as db:
            row = await find_token(db, token1)
            assert row is not None
            row.revoked_at = '2026-12-17T00:00:00+00:00'
            await db.commit()

        token3, created3 = await setup_mod.ensure_cindy_token(
            vibe_dir=tmp_path
        )
        assert created3 is True
        assert token3 != token1
        assert token3.startswith('vst_')

        # Explicit rotation revokes active token and issues a fresh one.
        token4, created4 = await setup_mod.ensure_cindy_token(
            vibe_dir=tmp_path, rotate=True
        )
        assert created4 is True
        assert token4 != token3

        async with session_maker() as db:
            old_row = await find_token(db, token3)
            new_row = await find_token(db, token4)
            assert old_row is not None and old_row.revoked_at is not None
            assert new_row is not None and new_row.revoked_at is None


def test_render_cindy_card_uses_loopback_and_bare_token(tmp_path: Path):
    card = setup_mod.render_cindy_card(
        port=7777, token='vst_bare_token_xyz', repo_root=tmp_path
    )
    assert 'http://127.0.0.1:7777/api/mcp' in card
    assert 'vst_bare_token_xyz' in card
    assert 'Bearer vst_bare_token_xyz' not in card
    assert 'vibe-seller-cindy' in card

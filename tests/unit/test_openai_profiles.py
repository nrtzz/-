"""Unit tests for OpenAI Responses (codex) profiles, validation, and readiness."""

from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

import httpx
import pytest

from app.ai import ai_readiness
from app.ai.context_window import upgrade_profiles_file
from app.ai.profile_validation import validate_profile_env
from app.ai.profiles import (
    BACKEND_CODEX,
    PROTOCOL_OPENAI_RESPONSES,
    ProfileManager,
    profile_host,
    profile_kind,
)

pytestmark = pytest.mark.unit

OPENAI_ENV = {
    'OPENAI_BASE_URL': 'https://relay.example.com/api',
    'OPENAI_API_KEY': 'sk-openai-relay-test-1234',
    'OPENAI_MODEL': 'gpt-5.5',
}


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _sse_tool_call(model: str = 'gpt-5.5') -> str:
    events = [
        {
            'type': 'response.output_item.done',
            'item': {
                'type': 'function_call',
                'name': 'vibe_profile_probe',
                'arguments': '{"value":"ok"}',
            },
        },
        {
            'type': 'response.completed',
            'response': {
                'model': model,
                'status': 'completed',
                'output': [
                    {
                        'type': 'function_call',
                        'name': 'vibe_profile_probe',
                        'arguments': '{"value":"ok"}',
                    }
                ],
            },
        },
    ]
    return (
        '\n'.join(f'data: {json.dumps(e)}' for e in events) + '\ndata: [DONE]\n'
    )


def test_codex_profile_create_update_and_metadata(tmp_path: Path):
    profiles_file = tmp_path / 'profiles.json'
    with mock.patch('app.ai.profiles.PROFILES_PATH', profiles_file):
        created = ProfileManager.create_profile(
            profile_id='gpt-relay',
            name='Company Relay',
            env=OPENAI_ENV,
            backend=BACKEND_CODEX,
        )
        assert created['backend'] == BACKEND_CODEX
        assert created['protocol'] == PROTOCOL_OPENAI_RESPONSES
        assert ProfileManager.get_backend_for_profile('gpt-relay') == BACKEND_CODEX
        assert (
            ProfileManager.get_protocol_for_profile('gpt-relay')
            == PROTOCOL_OPENAI_RESPONSES
        )
        assert profile_kind(created) == PROTOCOL_OPENAI_RESPONSES
        assert profile_host(created) == 'relay.example.com'
        # Context-window upgrade must leave OpenAI profiles untouched.
        assert upgrade_profiles_file(profiles_file) == []

        updated = ProfileManager.update_profile(
            'gpt-relay',
            {'name': 'Company Relay v2', 'env': {**OPENAI_ENV, 'OPENAI_MODEL': 'gpt-5.4'}},
        )
        assert updated['backend'] == BACKEND_CODEX
        assert updated['env']['OPENAI_MODEL'] == 'gpt-5.4'


async def test_ai_readiness_counts_valid_codex_profile_without_claude(
    tmp_path: Path,
):
    profiles_file = tmp_path / 'profiles.json'
    with mock.patch('app.ai.profiles.PROFILES_PATH', profiles_file):
        ai_readiness.reset()
        assert not await ai_readiness.ai_ready()
        ProfileManager.create_profile(
            profile_id='gpt-relay',
            name='Company Relay',
            env=OPENAI_ENV,
            backend=BACKEND_CODEX,
        )
        assert await ai_readiness.ai_ready()


async def test_validate_openai_responses_sse_and_json_round_trip():
    captured = {}

    def sse_handler(request):
        captured['url'] = str(request.url)
        captured['auth'] = request.headers.get('authorization')
        captured['body'] = json.loads(request.content)
        return httpx.Response(
            200,
            headers={'content-type': 'text/event-stream'},
            text=_sse_tool_call('gpt-5.5'),
        )

    async with _client(sse_handler) as c:
        res = await validate_profile_env(
            OPENAI_ENV, backend=BACKEND_CODEX, client=c
        )
    assert res.ok
    assert res.reported_model == 'gpt-5.5'
    assert res.capabilities == {
        'responses_api': True,
        'streaming': True,
        'tool_calling': True,
    }
    assert captured['url'] == 'https://relay.example.com/api/responses'
    assert captured['auth'] == 'Bearer sk-openai-relay-test-1234'
    assert captured['body']['model'] == 'gpt-5.5'

    # Relays returning non-streaming JSON are also accepted cleanly.
    def json_handler(_request):
        return httpx.Response(
            200,
            json={
                'model': 'gpt-5.5',
                'status': 'completed',
                'output': [
                    {
                        'type': 'function_call',
                        'name': 'vibe_profile_probe',
                        'arguments': '{"value":"ok"}',
                    }
                ],
            },
        )

    async with _client(json_handler) as c:
        res_json = await validate_profile_env(
            OPENAI_ENV, backend=BACKEND_CODEX, client=c
        )
    assert res_json.ok
    assert res_json.reported_model == 'gpt-5.5'


async def test_validate_openai_responses_error_paths():
    def auth_err(_request):
        return httpx.Response(401, json={'error': {'message': 'bad key'}})

    async with _client(auth_err) as c:
        r = await validate_profile_env(
            OPENAI_ENV, backend=BACKEND_CODEX, client=c
        )
    assert not r.ok and r.code == 'auth'

    def not_found(_request):
        return httpx.Response(404, text='no /responses route')

    async with _client(not_found) as c:
        r = await validate_profile_env(
            OPENAI_ENV, backend=BACKEND_CODEX, client=c
        )
    assert not r.ok and r.code == 'not_found'

    def wrong_proto(_request):
        return httpx.Response(
            200, json={'choices': [{'message': {'content': 'hi'}}]}
        )

    async with _client(wrong_proto) as c:
        r = await validate_profile_env(
            OPENAI_ENV, backend=BACKEND_CODEX, client=c
        )
    assert not r.ok and r.code == 'protocol'

    def unreachable(_request):
        raise httpx.ConnectError('refused')

    async with _client(unreachable) as c:
        r = await validate_profile_env(
            OPENAI_ENV, backend=BACKEND_CODEX, client=c
        )
    assert not r.ok and r.code == 'unreachable'

    r_missing = await validate_profile_env(
        {'OPENAI_BASE_URL': 'https://relay.example.com/v1'},
        backend=BACKEND_CODEX,
    )
    assert not r_missing.ok and r_missing.code == 'missing_key'


@pytest.mark.asyncio
async def test_profiles_router_codex_masks_and_restores_openai_key(
    authenticated_client: httpx.AsyncClient, tmp_path: Path
):
    profiles_file = tmp_path / 'profiles.json'
    with mock.patch('app.ai.profiles.PROFILES_PATH', profiles_file):
        r = await authenticated_client.post(
            '/api/profiles',
            json={
                'id': 'gpt',
                'name': 'Company OpenAI',
                'backend': 'codex',
                'protocol': 'openai_responses',
                'env': OPENAI_ENV,
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert body['backend'] == 'codex'
        assert body['protocol'] == 'openai_responses'
        # SecretGuardMiddleware must mask OPENAI_API_KEY in responses.
        assert body['env']['OPENAI_API_KEY'].startswith('****')
        assert 'sk-openai-relay-test-1234' not in json.dumps(body)

        listed = (await authenticated_client.get('/api/profiles')).json()
        gpt_row = next(p for p in listed['profiles'] if p['id'] == 'gpt')
        assert gpt_row['backend'] == 'codex'
        assert gpt_row['context_window_missing'] is False
        masked_key = gpt_row['env']['OPENAI_API_KEY']
        assert masked_key.startswith('****')

        # Updating model while echoing the masked key preserves the real key.
        u = await authenticated_client.put(
            '/api/profiles/gpt',
            json={
                'name': 'Company OpenAI Updated',
                'backend': 'codex',
                'env': {
                    **OPENAI_ENV,
                    'OPENAI_API_KEY': masked_key,
                    'OPENAI_MODEL': 'gpt-5.4',
                },
            },
        )
        assert u.status_code == 200
        stored = ProfileManager.get_profile('gpt')
        assert stored['env']['OPENAI_API_KEY'] == 'sk-openai-relay-test-1234'
        assert stored['env']['OPENAI_MODEL'] == 'gpt-5.4'

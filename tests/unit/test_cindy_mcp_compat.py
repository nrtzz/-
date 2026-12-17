"""Compatibility tests for Cindy's Streamable HTTP MCP client against /api/mcp."""

from __future__ import annotations

from httpx import AsyncClient
import pytest

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_cindy_streamable_http_lifecycle(authenticated_client: AsyncClient):
    """Pin the three transport details Cindy's AppConnection relies on:
    1. ``initialize`` returns ``capabilities.tools.listChanged = True`` so
       Cindy caches the tool list instead of refetching before every call.
    2. ``notifications/initialized`` returns 202.
    3. ``DELETE /api/mcp`` returns 204 cleanly on session close (never 405).
    """
    init = await authenticated_client.post(
        '/api/mcp',
        json={
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'initialize',
            'params': {
                'protocolVersion': '2025-11-25',
                'capabilities': {},
                'clientInfo': {'name': 'Cindy', 'version': '1.0.0'},
            },
        },
    )
    assert init.status_code == 200
    session_id = init.headers.get('Mcp-Session-Id')
    assert session_id
    result = init.json()['result']
    assert result['capabilities']['tools'] == {'listChanged': True}
    assert result['serverInfo']['name'] == 'vibe-seller'

    notif = await authenticated_client.post(
        '/api/mcp',
        headers={'Mcp-Session-Id': session_id},
        json={'jsonrpc': '2.0', 'method': 'notifications/initialized'},
    )
    assert notif.status_code == 202

    tools_resp = await authenticated_client.post(
        '/api/mcp',
        headers={'Mcp-Session-Id': session_id},
        json={'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
    )
    assert tools_resp.status_code == 200
    tool_names = [t['name'] for t in tools_resp.json()['result']['tools']]
    assert 'create_task' in tool_names
    assert 'wait_task' in tool_names
    assert 'list_stores' in tool_names

    get_resp = await authenticated_client.get('/api/mcp')
    assert get_resp.status_code == 405
    assert 'DELETE' in (get_resp.headers.get('Allow') or '')

    close_resp = await authenticated_client.delete(
        '/api/mcp', headers={'Mcp-Session-Id': session_id}
    )
    assert close_resp.status_code == 204

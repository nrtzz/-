"""Standalone Streamable HTTP MCP server for direct Cindy -> Ziniao control.

Binds strictly to ``127.0.0.1`` (default port ``17777``), requires ZERO second-layer
AI configuration and ZERO MCP token by default, advertises
``capabilities.tools.listChanged = True`` for Cindy tool caching, and accepts
``DELETE /mcp`` (204) for clean ``StreamableHTTPClientTransport.close()``.
"""

from __future__ import annotations

import argparse
from contextlib import asynccontextmanager
import logging
import os
import secrets
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
import uvicorn

from app.config import LOCALHOST
from app.ziniao_mcp.accounts import load_ziniao_credentials
from app.ziniao_mcp.session import ZiniaoSessionManager
from app.ziniao_mcp.tools import TOOLS, dispatch_tool

logger = logging.getLogger(__name__)

DEFAULT_PORT = 17777
_SUPPORTED_PROTOCOL_VERSIONS = (
    '2024-11-05',
    '2025-03-26',
    '2025-06-18',
    '2025-11-25',
)


def _negotiate_version(requested: Any) -> str:
    if isinstance(requested, str) and requested in _SUPPORTED_PROTOCOL_VERSIONS:
        return requested
    return _SUPPORTED_PROTOCOL_VERSIONS[-1]


_LOOPBACK_HOSTS = frozenset({'127.0.0.1', 'localhost', '[::1]', '::1', 'test', 'testserver'})

_INSTRUCTIONS = (
    "Local Ziniao browser MCP: drives ONLY this computer's own Ziniao stores "
    "using Cindy's own model (no second-layer AI). Start with ziniao_list_stores, "
    'prefer browser_snapshot / browser_eval_js over screenshots for speed, and '
    'ALWAYS confirm with the operator before clicking Save/Submit on any write, '
    'price, budget, bid, or listing change.'
)


def _is_loopback_host(host_header: str) -> bool:
    raw = (host_header or '').strip().lower()
    if not raw:
        return True
    if raw.startswith('['):
        hostname = raw.split(']', 1)[0] + ']'
    else:
        hostname = raw.split(':', 1)[0]
    return hostname in _LOOPBACK_HOSTS


def _rpc_error(
    req_id: Any, code: int, message: str, *, status_code: int = 200
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            'jsonrpc': '2.0',
            'id': req_id,
            'error': {'code': code, 'message': message},
        },
    )


def _rpc_ok(
    req_id: Any,
    result: dict[str, Any],
    *,
    session_id: str | None = None,
) -> JSONResponse:
    headers = {'Mcp-Session-Id': session_id} if session_id else None
    return JSONResponse(
        content={'jsonrpc': '2.0', 'id': req_id, 'result': result},
        headers=headers,
    )


def create_app(
    manager: ZiniaoSessionManager | None = None,
    *,
    allowed_token: str | None = None,
) -> FastAPI:
    """Create the standalone loopback-only Streamable HTTP Ziniao MCP app."""
    mgr = manager or ZiniaoSessionManager()
    required_token = (
        allowed_token
        if allowed_token is not None
        else os.environ.get('ZINIAO_MCP_TOKEN', '').strip()
    )

    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        try:
            yield
        finally:
            await mgr.close_all()

    app = FastAPI(title='Ziniao Direct MCP', lifespan=_lifespan)
    app.state.manager = mgr

    def _guard_request(request: Request) -> JSONResponse | None:
        if not _is_loopback_host(request.headers.get('host', '')):
            return JSONResponse(
                status_code=403,
                content={'error': 'Loopback Host required'},
            )
        if required_token:
            auth = request.headers.get('authorization', '')
            expected = f'Bearer {required_token}'
            if not secrets.compare_digest(auth, expected):
                return JSONResponse(
                    status_code=401,
                    content={'error': 'Unauthorized'},
                    headers={'WWW-Authenticate': 'Bearer'},
                )
        return None

    @app.get('/health')
    async def health(request: Request):
        denied = _guard_request(request)
        if denied is not None:
            return denied
        creds = await load_ziniao_credentials()
        return {
            'ok': True,
            'mode': 'ziniao-direct-mcp',
            'configured': creds is not None,
            'credential_source': creds.source if creds else None,
            'open_stores': mgr.open_store_names(),
        }

    @app.get('/mcp')
    async def mcp_get_not_allowed():
        return JSONResponse(
            status_code=405,
            content={'error': 'Use POST for MCP JSON-RPC requests.'},
            headers={'Allow': 'POST, DELETE'},
        )

    @app.delete('/mcp')
    async def mcp_delete_session(request: Request):
        denied = _guard_request(request)
        if denied is not None:
            return denied
        return Response(status_code=204)

    @app.post('/mcp')
    async def mcp_post(request: Request):
        denied = _guard_request(request)
        if denied is not None:
            return denied
        try:
            body = await request.json()
        except Exception:
            return _rpc_error(None, -32700, 'Parse error: invalid JSON')

        if not isinstance(body, dict) or body.get('jsonrpc') != '2.0':
            return _rpc_error(None, -32600, 'Invalid JSON-RPC 2.0 request')

        req_id = body.get('id')
        method = str(body.get('method') or '')
        params = body.get('params') or {}

        # Notifications (no id) return 202 Accepted per MCP Streamable HTTP spec.
        if req_id is None:
            return Response(status_code=202)

        if method == 'initialize':
            session_id = request.headers.get('mcp-session-id') or (
                f'zn_{secrets.token_hex(12)}'
            )
            requested_ver = (
                params.get('protocolVersion')
                if isinstance(params, dict)
                else None
            )
            negotiated = _negotiate_version(requested_ver)
            logger.info(
                'MCP initialize (client_ver=%s -> negotiated=%s, sid=%s)',
                requested_ver,
                negotiated,
                session_id,
            )
            return _rpc_ok(
                req_id,
                {
                    'protocolVersion': negotiated,
                    'capabilities': {'tools': {'listChanged': True}},
                    'serverInfo': {
                        'name': 'ziniao-direct-mcp',
                        'version': '1.0.0',
                    },
                    'instructions': _INSTRUCTIONS,
                },
                session_id=session_id,
            )

        if method == 'ping':
            return _rpc_ok(req_id, {})

        if method == 'tools/list':
            return _rpc_ok(req_id, {'tools': TOOLS})

        if method == 'resources/list':
            return _rpc_ok(req_id, {'resources': []})

        if method == 'prompts/list':
            return _rpc_ok(req_id, {'prompts': []})

        if method == 'tools/call':
            tool_name = str(params.get('name') or '')
            tool_args = params.get('arguments') or {}
            if not isinstance(tool_args, dict):
                return _rpc_ok(
                    req_id,
                    {
                        'isError': True,
                        'content': [
                            {'type': 'text', 'text': 'arguments must be an object'}
                        ],
                    },
                )
            try:
                content = await dispatch_tool(mgr, tool_name, tool_args)
                return _rpc_ok(
                    req_id, {'isError': False, 'content': content}
                )
            except KeyError as exc:
                return _rpc_ok(
                    req_id,
                    {
                        'isError': True,
                        'content': [{'type': 'text', 'text': str(exc)}],
                    },
                )
            except Exception as exc:
                logger.exception('Tool %s failed', tool_name)
                return _rpc_ok(
                    req_id,
                    {
                        'isError': True,
                        'content': [
                            {
                                'type': 'text',
                                'text': f'{type(exc).__name__}: {exc}',
                            }
                        ],
                    },
                )

        return _rpc_error(req_id, -32601, f'Method not found: {method}')

    return app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog='ziniao-mcp',
        description='Direct local Streamable HTTP MCP server for Cindy -> Ziniao.',
    )
    parser.add_argument(
        '--port',
        type=int,
        default=int(os.environ.get('ZINIAO_MCP_PORT', str(DEFAULT_PORT))),
        help=f'Loopback port to listen on (default: {DEFAULT_PORT}).',
    )
    parser.add_argument(
        '--log-level',
        default='info',
        help='Uvicorn log level (default: info).',
    )
    args = parser.parse_args(argv)
    uvicorn.run(
        create_app(),
        host=LOCALHOST,
        port=args.port,
        log_level=args.log_level,
    )
    return 0

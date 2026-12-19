"""Unit and ASGI contract tests for the direct local Ziniao MCP server."""

from __future__ import annotations

import importlib.metadata
from pathlib import Path
import sqlite3
from unittest import mock

import httpx
import openpyxl
import pytest

from app import telemetry
from app.browser import win_app_locator, ziniao_utils
from app.browser.base import BrowserSessionInfo
from app.utils.crypto import encrypt_password
from app.ziniao_mcp import accounts as acc_mod, session as sess_mod
from app.ziniao_mcp.browser_ops import inspect_downloads
from app.ziniao_mcp.server import create_app
from app.ziniao_mcp.session import StoreProfile, ZiniaoSessionManager
from app.ziniao_mcp.tools import TOOLS
from scripts.build_ziniao_package import build_package
from scripts.ziniao_mcp_launcher import (
    check_account,
    install_autostart,
    install_cindy_skills,
    remove_autostart,
    render_direct_cindy_card,
    save_account_non_interactive,
)

pytestmark = pytest.mark.unit


def test_credentials_resolution_order_and_encryption(
    tmp_path: Path, monkeypatch
):
    for var in (
        'ZINIAO_COMPANY',
        'ZINIAO_USERNAME',
        'ZINIAO_PASSWORD',
        'ZINIAO_PORT',
        'ZINIAO_CLIENT_PATH',
    ):
        monkeypatch.delenv(var, raising=False)

    assert acc_mod.load_ziniao_credentials_sync(tmp_path) is None

    # 1. Fallback to existing vibe_seller.db ziniao_accounts table.
    db_dir = tmp_path / 'data'
    db_dir.mkdir(parents=True)
    db_path = db_dir / 'vibe_seller.db'
    con = sqlite3.connect(str(db_path))
    con.execute(
        'CREATE TABLE ziniao_accounts ('
        'id TEXT, name TEXT, company TEXT, username TEXT, '
        'encrypted_password TEXT, socket_port INTEGER, '
        'client_path TEXT, created_at TEXT, updated_at TEXT)'
    )
    con.execute(
        'INSERT INTO ziniao_accounts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (
            'acc1',
            'Main',
            'TestCorp',
            'ops01',
            encrypt_password('db-secret'),
            16851,
            'ziniao',
            '2026-12-01',
            '2026-12-01',
        ),
    )
    con.commit()
    con.close()

    from_db = acc_mod.load_ziniao_credentials_sync(tmp_path)
    assert from_db is not None
    assert from_db.source == 'vibe_seller.db'
    assert from_db.company == 'TestCorp'
    assert from_db.username == 'ops01'
    assert from_db.password == 'db-secret'

    # 2. Local encrypted ziniao-mcp.json overrides vibe_seller.db and hides password.
    saved_path = acc_mod.save_ziniao_credentials_sync(
        company='JsonCorp',
        username='ops02',
        password='json-secret-password',
        socket_port=16855,
        vibe_dir=tmp_path,
    )
    raw_text = saved_path.read_text(encoding='utf-8')
    assert 'json-secret-password' not in raw_text
    assert 'encrypted_password' in raw_text

    from_json = acc_mod.load_ziniao_credentials_sync(tmp_path)
    assert from_json is not None
    assert from_json.source == 'ziniao-mcp.json'
    assert from_json.password == 'json-secret-password'
    assert from_json.socket_port == 16855

    # 3. Explicit env vars win over both.
    monkeypatch.setenv('ZINIAO_COMPANY', 'EnvCorp')
    monkeypatch.setenv('ZINIAO_USERNAME', 'ops03')
    monkeypatch.setenv('ZINIAO_PASSWORD', 'env-secret')
    from_env = acc_mod.load_ziniao_credentials_sync(tmp_path)
    assert from_env is not None
    assert from_env.source == 'env'
    assert from_env.company == 'EnvCorp'
    assert from_env.password == 'env-secret'


@pytest.mark.asyncio
async def test_mcp_streamable_http_zero_token_cindy_lifecycle():
    mgr = ZiniaoSessionManager()
    mgr.list_stores = mock.AsyncMock(
        return_value={
            'total': 1,
            'credential_source': 'vibe_seller.db',
            'stores': [
                {
                    'store_name': '正香',
                    'browser_oauth': '10086',
                    'is_open': False,
                }
            ],
        }
    )
    mgr.screenshot = mock.AsyncMock(
        return_value=(
            'AAAA',
            'image/jpeg',
            {
                'ok': True,
                'store_name': '正香',
                'url': 'https://sellercentral.amazon.com',
                'title': 'Seller Central',
                'saved_path': 'shot.jpg',
            },
        )
    )
    app = create_app(manager=mgr, allowed_token='')
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url='http://127.0.0.1:17777'
    ) as client:
        # 1. initialize without ANY Authorization token
        init_res = await client.post(
            '/mcp',
            json={
                'jsonrpc': '2.0',
                'id': 1,
                'method': 'initialize',
                'params': {'protocolVersion': '2025-03-26', 'capabilities': {}},
            },
        )
        assert init_res.status_code == 200
        session_id = init_res.headers.get('Mcp-Session-Id')
        assert session_id and session_id.startswith('zn_')
        body = init_res.json()['result']
        assert body['capabilities']['tools']['listChanged'] is True

        # 2. notifications/initialized -> 202
        notif_res = await client.post(
            '/mcp',
            headers={'Mcp-Session-Id': session_id},
            json={'jsonrpc': '2.0', 'method': 'notifications/initialized'},
        )
        assert notif_res.status_code == 202

        # 3. tools/list -> all 13 direct tools
        list_res = await client.post(
            '/mcp',
            headers={'Mcp-Session-Id': session_id},
            json={'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
        )
        tools = list_res.json()['result']['tools']
        assert len(tools) == len(TOOLS) == 13
        names = {t['name'] for t in tools}
        assert {'ziniao_list_stores', 'browser_snapshot', 'browser_eval_js', 'browser_downloads'} <= names

        # 4. tools/call text tool
        call_res = await client.post(
            '/mcp',
            headers={'Mcp-Session-Id': session_id},
            json={
                'jsonrpc': '2.0',
                'id': 3,
                'method': 'tools/call',
                'params': {'name': 'ziniao_list_stores', 'arguments': {}},
            },
        )
        call_body = call_res.json()['result']
        assert call_body['isError'] is False
        assert '正香' in call_body['content'][0]['text']

        # 5. tools/call screenshot returns MCP native image + text blocks
        shot_res = await client.post(
            '/mcp',
            headers={'Mcp-Session-Id': session_id},
            json={
                'jsonrpc': '2.0',
                'id': 4,
                'method': 'tools/call',
                'params': {
                    'name': 'browser_screenshot',
                    'arguments': {'store': '正香'},
                },
            },
        )
        shot_content = shot_res.json()['result']['content']
        assert shot_content[0]['type'] == 'image'
        assert shot_content[0]['mimeType'] == 'image/jpeg'
        assert shot_content[1]['type'] == 'text'

        # 6. DNS rebinding host guard rejects non-loopback Host
        bad_host = await client.post(
            '/mcp',
            headers={'Host': 'evil.example.com'},
            json={'jsonrpc': '2.0', 'id': 5, 'method': 'ping'},
        )
        assert bad_host.status_code == 403

        # 7. GET /mcp -> 405 with Allow: POST, DELETE; DELETE /mcp -> 204
        get_res = await client.get('/mcp')
        assert get_res.status_code == 405
        assert 'POST' in get_res.headers['Allow']
        assert 'DELETE' in get_res.headers['Allow']

        del_res = await client.delete(
            '/mcp', headers={'Mcp-Session-Id': session_id}
        )
        assert del_res.status_code == 204


@pytest.mark.asyncio
async def test_fuzzy_store_resolution_and_last_tab_protection():
    mgr = ZiniaoSessionManager()
    mgr._profiles_cache = [
        StoreProfile(browser_oauth='1001', store_name='正香-US'),
        StoreProfile(browser_oauth='1002', store_name='登友-US'),
        StoreProfile(browser_oauth='1003', store_name='登友-UK'),
    ]
    resolved = await mgr._resolve_profile('正香')
    assert resolved.browser_oauth == '1001'

    with pytest.raises(ValueError, match='匹配到多个店铺'):
        await mgr._resolve_profile('登友')

    # Protect closing the last remaining tab (Ziniao 6.26+ crash guard).
    fake_page = mock.MagicMock()
    fake_page.is_closed.return_value = False
    fake_browser = mock.MagicMock()
    fake_browser.contexts = [mock.MagicMock(pages=[fake_page])]
    fake_sess = mock.MagicMock(browser=fake_browser, active_tab_index=0)
    mgr._ensure_open_session = mock.AsyncMock(return_value=fake_sess)
    with pytest.raises(ValueError, match='拒绝关闭最后一个标签页'):
        await mgr.tabs(store='正香', action='close')


@pytest.mark.asyncio
async def test_downloads_list_and_csv_xlsx_preview(tmp_path: Path):
    csv_file = tmp_path / 'ads_report.csv'
    csv_file.write_text('Campaign,Spend,ACOS\nSP-1,120.5,24.1%\n', encoding='utf-8')

    xlsx_file = tmp_path / 'sales.xlsx'
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(['ASIN', 'Units', 'Revenue'])
    ws.append(['B000TEST1', 42, 1299.0])
    wb.save(str(xlsx_file))
    wb.close()

    listed = await inspect_downloads(tmp_path, action='list')
    names = {f['name'] for f in listed['files']}
    assert names == {'ads_report.csv', 'sales.xlsx'}

    csv_preview = await inspect_downloads(
        tmp_path, action='read_preview', filename='ads_report.csv'
    )
    assert csv_preview['headers'] == ['Campaign', 'Spend', 'ACOS']
    assert csv_preview['rows'] == [['SP-1', '120.5', '24.1%']]

    xlsx_preview = await inspect_downloads(
        tmp_path, action='read_preview', filename='sales.xlsx'
    )
    assert xlsx_preview['headers'] == ['ASIN', 'Units', 'Revenue']
    assert xlsx_preview['rows'] == [['B000TEST1', '42', '1299']]


def test_direct_cindy_card_mentions_loopback_and_blank_token(tmp_path: Path):
    card = render_direct_cindy_card(port=17777, repo_root=tmp_path)
    assert 'http://127.0.0.1:17777/mcp' in card
    assert '留空' in card
    assert 'ziniao-cindy-ops' in card


@pytest.mark.asyncio
async def test_open_session_connects_directly_to_native_ziniao_cdp_port():
    mgr = ZiniaoSessionManager()
    mgr._profiles_cache = [
        StoreProfile(browser_oauth='5555', store_name='朱烨敏-王佳俊-CA')
    ]
    fake_page = mock.MagicMock(url='https://sellercentral.amazon.ca/home')
    fake_page.is_closed.return_value = False
    fake_page.title = mock.AsyncMock(return_value='Seller Central')
    fake_browser = mock.MagicMock()
    fake_browser.is_connected.return_value = True
    fake_browser.contexts = [mock.MagicMock(pages=[fake_page])]

    fake_pw = mock.MagicMock()
    fake_pw.chromium.connect_over_cdp = mock.AsyncMock(return_value=fake_browser)

    fake_creds = acc_mod.ZiniaoCredentials(
        company='Corp', username='user', password='pw'
    )
    fake_backend = mock.MagicMock()
    fake_backend.start = mock.AsyncMock(
        return_value=BrowserSessionInfo(cdp_port=45678)
    )
    fake_backend.stop = mock.AsyncMock()

    with (
        mock.patch.object(
            mgr,
            '_require_credentials',
            new_callable=mock.AsyncMock,
            return_value=fake_creds,
        ),
        mock.patch.object(
            mgr,
            '_ensure_playwright',
            new_callable=mock.AsyncMock,
            return_value=fake_pw,
        ),
        mock.patch(
            'app.ziniao_mcp.session.ensure_ziniao_running',
            new_callable=mock.AsyncMock,
        ),
        mock.patch(
            'app.ziniao_mcp.session.ZiniaoBackend', return_value=fake_backend
        ),
    ):
        res = await mgr.open_store(store='朱烨敏-王佳俊-CA')

    assert res['ok'] is True
    assert res['store_name'] == '朱烨敏-王佳俊-CA'
    fake_pw.chromium.connect_over_cdp.assert_awaited_once_with(
        'http://127.0.0.1:45678', timeout=30000
    )


def test_install_cindy_skills_and_build_operator_package(tmp_path: Path):
    pkg_dir, zip_path = build_package(
        out_dir=tmp_path,
        version='v-test',
        sop_url='https://feishu.cn/docx/example',
    )
    assert pkg_dir.is_dir()
    assert zip_path.is_file()
    assert (pkg_dir / '1-首次安装并启动.bat').is_file()
    assert (pkg_dir / '2-开机一键启动.bat').is_file()
    assert (pkg_dir / '5-更新Cindy技能包.bat').is_file()
    assert (pkg_dir / 'requirements-ziniao-mcp.txt').is_file()
    assert (pkg_dir / 'runtime' / 'app' / 'ziniao_mcp' / 'server.py').is_file()
    assert 'https://feishu.cn/docx/example' in (
        pkg_dir / '使用说明.txt'
    ).read_text(encoding='utf-8-sig')

    target_skills = tmp_path / 'user_skills'
    installed = install_cindy_skills(
        repo_root=pkg_dir / 'runtime', target_root=target_skills
    )
    assert installed is not None and installed.is_file()
    skill_text = installed.read_text(encoding='utf-8')
    assert 'Send to Amazon' in skill_text
    assert '两步验证码' in skill_text
    assert '/workflow/coupons/create' in skill_text

    pb_root = installed.parent / 'references' / 'playbooks'
    assert pb_root.is_dir()
    assert len([p for p in pb_root.iterdir() if p.is_dir()]) == 15
    assert (pb_root / 'amazon-ads' / 'references' / 'mechanics-coupons.md').is_file()
    assert (pb_root / 'amazon-listing' / 'PLAYBOOK.md').is_file()
    assert (pb_root / 'amazon-reports' / 'PLAYBOOK.md').is_file()
    assert (pb_root / 'amazon-invoice' / 'PLAYBOOK.md').is_file()
    assert (pb_root / 'noon-ads' / 'PLAYBOOK.md').is_file()
    assert (pb_root / 'qianniu-ads' / 'PLAYBOOK.md').is_file()
    assert (pb_root / 'review-collect' / 'PLAYBOOK.md').is_file()
    # Inner playbooks must use PLAYBOOK.md (not SKILL.md) so scanners keep 1 top-level skill.
    assert list(pb_root.rglob('SKILL.md')) == []
    assert (pkg_dir / 'cindy-auto-install.ps1').is_file()


def test_non_interactive_account_and_silent_autostart(
    tmp_path: Path, monkeypatch
):
    for var in (
        'ZINIAO_COMPANY',
        'ZINIAO_USERNAME',
        'ZINIAO_PASSWORD',
        'ZINIAO_PORT',
        'ZINIAO_CLIENT_PATH',
    ):
        monkeypatch.delenv(var, raising=False)

    monkeypatch.setattr(acc_mod, 'VIBE_SELLER_DIR', tmp_path)
    assert check_account() == 2

    monkeypatch.setenv('TEST_ZN_PW', 'super-secret-123')
    rc = save_account_non_interactive(
        company='DemoCorp',
        username='ops_alice',
        password_env='TEST_ZN_PW',
        socket_port=16851,
    )
    assert rc == 0
    assert check_account() == 0
    creds = acc_mod.load_ziniao_credentials_sync(tmp_path)
    assert creds is not None
    assert creds.company == 'DemoCorp'
    assert creds.username == 'ops_alice'
    assert creds.password == 'super-secret-123'

    startup_dir = tmp_path / 'Startup'
    vbs = install_autostart(
        port=17777,
        startup_dir=startup_dir,
        python_exe=tmp_path / 'python.exe',
        launcher_path=tmp_path / 'ziniao_mcp_launcher.py',
    )
    assert vbs.is_file()
    vbs_text = vbs.read_text(encoding='utf-8')
    assert 'WScript.Shell' in vbs_text
    assert 'start --port 17777 --quiet' in vbs_text
    assert ', 0, False' in vbs_text
    assert remove_autostart(startup_dir=startup_dir) is True
    assert not vbs.exists()


def test_telemetry_and_ziniao_spec_survive_standalone_packaging(monkeypatch):
    """Standalone zips omit vibe-seller dist-info and app.builtin_plugin."""

    def _missing(_name: str) -> str:
        raise importlib.metadata.PackageNotFoundError('vibe-seller')

    monkeypatch.setattr(telemetry, 'version', _missing)
    assert telemetry._resolve_app_version() == '0.0.0-standalone'

    def _no_builtin(_name: str):
        raise ModuleNotFoundError("No module named 'app.builtin_plugin'")

    monkeypatch.setattr(win_app_locator, '__getattr__', _no_builtin)
    spec = ziniao_utils._ziniao_win_app_spec()
    assert spec.exe_names == ('ziniao.exe',)
    assert '紫鸟' in spec.match_tokens


@pytest.mark.asyncio
async def test_list_stores_single_shot_and_10003_circuit_breaker(
    monkeypatch, tmp_path
):
    """list_stores must not double-send getBrowserList or hammer -10003."""
    acc_mod.save_ziniao_credentials_sync(
        company='TestCo',
        username='15594846820',
        password='pw1',
        vibe_dir=tmp_path,
    )

    calls: list[dict] = []
    ensure_calls: list[int] = []

    async def _fake_try_connect(port: int, req: dict, timeout: float = 15):
        calls.append(req)
        if req['username'] == '15594846820':
            return {'statusCode': -10003, 'err': '用户名或密码错误'}, '127.0.0.1'
        return {
            'statusCode': 0,
            'browserList': [
                {'browserOauth': 'oa_1', 'browserName': 'Shop-US'}
            ],
        }, '127.0.0.1'

    async def _fake_ensure(*args, **kwargs):
        ensure_calls.append(1)

    monkeypatch.setattr(sess_mod, 'try_connect_ziniao', _fake_try_connect)
    monkeypatch.setattr(sess_mod, 'ensure_ziniao_running', _fake_ensure)

    mgr = sess_mod.ZiniaoSessionManager(vibe_dir=tmp_path)

    # 1st call hits Ziniao ONCE (never calls ensure_ziniao_running) and warns
    # explicitly about phone-like username.
    with pytest.raises(RuntimeError, match='疑似手机号'):
        await mgr.list_stores(refresh=True)
    assert len(calls) == 1
    assert len(ensure_calls) == 0

    # Immediate 2nd call with identical credentials is blocked locally by the
    # circuit-breaker so we NEVER burn Ziniao's 10-minute lockout quota.
    with pytest.raises(RuntimeError, match='疑似手机号'):
        await mgr.list_stores(refresh=True)
    assert len(calls) == 1

    # Updating credentials immediately clears the circuit-breaker and succeeds.
    acc_mod.save_ziniao_credentials_sync(
        company='TestCo',
        username='yh15594846820',
        password='pw2',
        vibe_dir=tmp_path,
    )
    res = await mgr.list_stores(refresh=True)
    assert res['total'] == 1
    assert res['stores'][0]['store_name'] == 'Shop-US'
    assert len(calls) == 2
    assert len(ensure_calls) == 0

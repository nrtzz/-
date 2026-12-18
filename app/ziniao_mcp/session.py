"""Manages local Ziniao browser environments and Playwright CDP sessions.

Reuses Vibe Seller's battle-tested Ziniao driver (``ensure_ziniao_running``,
``try_connect_ziniao``, ``ZiniaoBackend`` with ``CDPMuxProxy`` download pinning
and ``keep_last_page=True``) — WITHOUT starting Vibe Seller's second AI engine.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
from pathlib import Path
import re
import socket
import time
from typing import Any
import uuid

from playwright.async_api import Browser, Page, Playwright, async_playwright

from app.browser.base import BrowserSessionInfo
from app.browser.downloads import store_downloads_dir
from app.browser.ziniao import ZiniaoBackend
from app.browser.ziniao_utils import ensure_ziniao_running, try_connect_ziniao
from app.config import LOCALHOST
from app.ziniao_mcp.accounts import (
    ZiniaoCredentials,
    load_ziniao_credentials,
)
from app.ziniao_mcp.browser_ops import (
    click_element,
    eval_js,
    inspect_downloads,
    screenshot_page,
    select_or_key,
    snapshot_page,
    type_text,
    wait_page,
)

logger = logging.getLogger(__name__)


def _allocate_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((LOCALHOST, 0))
        return int(sock.getsockname()[1])


def _slugify_store(name: str, oauth: str) -> str:
    safe = re.sub(r'[^a-zA-Z0-9_-]+', '-', name).strip('-').lower()
    if safe:
        return f'zn-{safe[:32]}-{oauth[-6:]}'
    return f'zn-{oauth}'


@dataclass
class StoreProfile:
    """One browser profile returned by Ziniao's ``getBrowserList``."""

    browser_oauth: str
    store_name: str
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class OpenStoreSession:
    """Live Ziniao environment + Playwright CDP attachment for one store."""

    profile: StoreProfile
    slug: str
    proxy_port: int
    download_dir: Path
    backend: ZiniaoBackend
    session_info: BrowserSessionInfo
    browser: Browser
    active_tab_index: int = 0
    last_used: float = field(default_factory=time.monotonic)


class ZiniaoSessionManager:
    """Coordinates local Ziniao accounts, open store sessions, and page ops."""

    def __init__(self, vibe_dir: Path | None = None):
        self._vibe_dir = vibe_dir
        self._playwright: Playwright | None = None
        self._pw_lock = asyncio.Lock()
        self._store_locks: dict[str, asyncio.Lock] = {}
        self._sessions: dict[str, OpenStoreSession] = {}
        self._profiles_cache: list[StoreProfile] = []
        self._profiles_fetched_at: float = 0.0

    def _lock_for(self, oauth: str) -> asyncio.Lock:
        lock = self._store_locks.get(oauth)
        if lock is None:
            lock = asyncio.Lock()
            self._store_locks[oauth] = lock
        return lock

    async def _require_credentials(self) -> ZiniaoCredentials:
        creds = await load_ziniao_credentials(self._vibe_dir)
        if creds is None:
            raise RuntimeError(
                '未找到本机紫鸟账号配置。请先双击运行 '
                'scripts\\ziniao-mcp-start.bat 输入你的紫鸟企业名/账号/密码'
                '（仅需填一次，无需任何 AI API Key）。'
            )
        return creds

    async def _ensure_playwright(self) -> Playwright:
        async with self._pw_lock:
            if self._playwright is None:
                self._playwright = await async_playwright().start()
            return self._playwright

    def open_store_names(self) -> list[str]:
        return [s.profile.store_name for s in self._sessions.values()]

    async def list_stores(
        self, *, keyword: str | None = None, refresh: bool = True
    ) -> dict[str, Any]:
        """Bring up Ziniao WebDriver mode and list available store profiles."""
        creds = await self._require_credentials()
        if refresh or not self._profiles_cache:
            await ensure_ziniao_running(
                creds.socket_port,
                creds.client_path,
                creds.user_info(),
                wait_s=45.0,
                live=bool(self._sessions),
                retry_failed=True,
            )
            req = {
                'action': 'getBrowserList',
                'requestId': str(uuid.uuid4()),
                **creds.user_info(),
            }
            result, _host = await try_connect_ziniao(
                creds.socket_port, req, timeout=120
            )
            if not result:
                raise RuntimeError('本机紫鸟客户端无响应，请确认紫鸟已安装并启动。')
            status_code = str(result.get('statusCode', ''))
            if status_code != '0':
                err = (result.get('err') or '').strip()
                raise RuntimeError(
                    f'紫鸟 getBrowserList 失败 (statusCode={status_code}): '
                    f'{err or result}'
                )
            raw_list = result.get('browserList', result.get('data', [])) or []
            self._profiles_cache = [
                StoreProfile(
                    browser_oauth=str(
                        item.get('browserOauth', item.get('oauth', ''))
                    ).strip(),
                    store_name=str(
                        item.get('browserName', item.get('name', 'Unknown'))
                    ).strip(),
                    raw=item,
                )
                for item in raw_list
                if item.get('browserOauth') or item.get('oauth')
            ]
            self._profiles_fetched_at = time.monotonic()

        kw = (keyword or '').strip().lower()
        stores_out: list[dict[str, Any]] = []
        for prof in self._profiles_cache:
            if (
                kw
                and kw not in prof.store_name.lower()
                and kw not in prof.browser_oauth.lower()
            ):
                continue
            sess = self._sessions.get(prof.browser_oauth)
            is_open = bool(sess and sess.browser.is_connected())
            entry: dict[str, Any] = {
                'store_name': prof.store_name,
                'browser_oauth': prof.browser_oauth,
                'is_open': is_open,
            }
            if is_open and sess is not None:
                pages = self._valid_pages(sess)
                entry['tab_count'] = len(pages)
                if pages:
                    idx = min(sess.active_tab_index, len(pages) - 1)
                    entry['current_url'] = pages[idx].url
            stores_out.append(entry)

        return {
            'total': len(stores_out),
            'credential_source': creds.source,
            'stores': stores_out,
        }

    async def _resolve_profile(self, store: str) -> StoreProfile:
        query = (store or '').strip()
        if not query:
            raise ValueError('store 参数不能为空（请传店铺名称或 browser_oauth）。')

        # Fast path: match an already-open session first.
        for oauth, sess in self._sessions.items():
            if query == oauth or query.lower() == sess.profile.store_name.lower():
                return sess.profile

        if not self._profiles_cache:
            await self.list_stores(refresh=True)

        def _match(profiles: list[StoreProfile]) -> StoreProfile | None:
            low = query.lower()
            for p in profiles:
                if p.browser_oauth == query or p.store_name.lower() == low:
                    return p
            partial = [
                p
                for p in profiles
                if low in p.store_name.lower() or low in p.browser_oauth.lower()
            ]
            if len(partial) == 1:
                return partial[0]
            if len(partial) > 1:
                names = ', '.join(
                    f'{p.store_name} ({p.browser_oauth})' for p in partial[:8]
                )
                raise ValueError(
                    f'关键词 "{query}" 匹配到多个店铺，请传更精确的名称或 '
                    f'browser_oauth：{names}'
                )
            return None

        found = _match(self._profiles_cache)
        if found is None:
            await self.list_stores(refresh=True)
            found = _match(self._profiles_cache)
        if found is None:
            raise ValueError(
                f'未找到店铺 "{query}"。请先调用 ziniao_list_stores 查看可用店铺。'
            )
        return found

    @staticmethod
    def _valid_pages(sess: OpenStoreSession) -> list[Page]:
        if not sess.browser.contexts:
            return []
        return [p for p in sess.browser.contexts[0].pages if not p.is_closed()]

    async def _tab_summaries(self, sess: OpenStoreSession) -> list[dict[str, Any]]:
        pages = self._valid_pages(sess)
        out: list[dict[str, Any]] = []
        for idx, page in enumerate(pages):
            try:
                title = await page.title()
            except Exception:
                title = ''
            out.append({
                'index': idx,
                'active': idx == sess.active_tab_index,
                'title': title,
                'url': page.url,
            })
        return out

    async def _ensure_open_session(self, store: str) -> OpenStoreSession:
        profile = await self._resolve_profile(store)
        async with self._lock_for(profile.browser_oauth):
            existing = self._sessions.get(profile.browser_oauth)
            if existing is not None:
                if existing.browser.is_connected() and self._valid_pages(
                    existing
                ):
                    existing.last_used = time.monotonic()
                    return existing
                await self._teardown_session(profile.browser_oauth)

            creds = await self._require_credentials()
            await ensure_ziniao_running(
                creds.socket_port,
                creds.client_path,
                creds.user_info(),
                wait_s=45.0,
                live=bool(self._sessions),
                retry_failed=True,
            )

            proxy_port = await asyncio.to_thread(_allocate_free_port)
            slug = _slugify_store(profile.store_name, profile.browser_oauth)
            dl_dir = Path(store_downloads_dir(slug))
            backend = ZiniaoBackend()
            browser_config = {
                'company': creds.company,
                'username': creds.username,
                'password': creds.password,
                'socket_port': creds.socket_port,
                'browser_oauth': profile.browser_oauth,
                'proxy_port': proxy_port,
                'store_slug': slug,
            }
            session_info = await backend.start(browser_config)
            pw = await self._ensure_playwright()
            # Connect Playwright directly to Ziniao's native CDP port so:
            # 1) Playwright sees Ziniao's pre-opened Seller Central tabs (the
            #    multi-task CDPMuxProxy hides unowned tabs by design), and
            # 2) Chrome's native /json/version/ discovery answers cleanly.
            cdp_endpoint = (
                f'http://{LOCALHOST}:{session_info.cdp_port}'
                if session_info.cdp_port
                else f'ws://{LOCALHOST}:{proxy_port}/client-cindy'
            )
            try:
                browser = await pw.chromium.connect_over_cdp(
                    cdp_endpoint,
                    timeout=30000,
                )
            except BaseException:
                await backend.stop(session_info)
                raise

            initial_idx = 0
            if browser.contexts:
                open_pages = [
                    p for p in browser.contexts[0].pages if not p.is_closed()
                ]
                for idx, p in enumerate(open_pages):
                    u = (p.url or '').lower()
                    if u.startswith(('http://', 'https://')) and not u.startswith(
                        'chrome-extension://'
                    ):
                        initial_idx = idx
                        break

            sess = OpenStoreSession(
                profile=profile,
                slug=slug,
                proxy_port=proxy_port,
                download_dir=dl_dir,
                backend=backend,
                session_info=session_info,
                browser=browser,
                active_tab_index=initial_idx,
            )
            self._sessions[profile.browser_oauth] = sess
            return sess

    async def _get_page(
        self, store: str, tab_index: int | None = None
    ) -> tuple[OpenStoreSession, Page]:
        sess = await self._ensure_open_session(store)
        pages = self._valid_pages(sess)
        if not pages:
            ctx = sess.browser.contexts[0]
            page = await ctx.new_page()
            pages = [page]
        if tab_index is not None:
            idx = int(tab_index)
            if idx < 0 or idx >= len(pages):
                raise ValueError(
                    f'tab_index={idx} 越界，当前共有 {len(pages)} 个标签页。'
                )
            sess.active_tab_index = idx
        elif sess.active_tab_index >= len(pages):
            sess.active_tab_index = len(pages) - 1
        sess.last_used = time.monotonic()
        return sess, pages[sess.active_tab_index]

    async def open_store(
        self, *, store: str, url: str | None = None
    ) -> dict[str, Any]:
        sess, page = await self._get_page(store)
        if url:
            await page.goto(url, wait_until='domcontentloaded', timeout=30000)
        return {
            'ok': True,
            'store_name': sess.profile.store_name,
            'browser_oauth': sess.profile.browser_oauth,
            'download_dir': str(sess.download_dir),
            'tabs': await self._tab_summaries(sess),
        }

    async def _teardown_session(self, oauth: str) -> bool:
        sess = self._sessions.pop(oauth, None)
        if sess is None:
            return False
        try:
            await sess.browser.close()
        except Exception as exc:
            logger.debug('Playwright close ignored for %s: %s', oauth, exc)
        try:
            await sess.backend.stop(sess.session_info)
        except Exception as exc:
            logger.warning('Ziniao stop error for %s: %s', oauth, exc)
        return True

    async def close_store(self, *, store: str) -> dict[str, Any]:
        profile = await self._resolve_profile(store)
        async with self._lock_for(profile.browser_oauth):
            closed = await self._teardown_session(profile.browser_oauth)
        return {
            'ok': True,
            'store_name': profile.store_name,
            'browser_oauth': profile.browser_oauth,
            'was_open': closed,
        }

    async def close_all(self) -> None:
        for oauth in list(self._sessions.keys()):
            await self._teardown_session(oauth)
        async with self._pw_lock:
            if self._playwright is not None:
                try:
                    await self._playwright.stop()
                except Exception:
                    pass
                self._playwright = None

    async def navigate(
        self,
        *,
        store: str,
        url: str,
        tab_index: int | None = None,
        wait_until: str = 'domcontentloaded',
        timeout_ms: int = 30000,
    ) -> dict[str, Any]:
        sess, page = await self._get_page(store, tab_index=tab_index)
        wu = (
            wait_until
            if wait_until in ('domcontentloaded', 'load', 'networkidle', 'commit')
            else 'domcontentloaded'
        )
        await page.goto(url, wait_until=wu, timeout=timeout_ms)
        return {
            'ok': True,
            'url': page.url,
            'title': await page.title(),
            'tabs': await self._tab_summaries(sess),
        }

    async def snapshot(
        self,
        *,
        store: str,
        tab_index: int | None = None,
        selector: str | None = None,
        include_text: bool = True,
        max_elements: int = 120,
        max_text_chars: int = 6000,
    ) -> dict[str, Any]:
        sess, page = await self._get_page(store, tab_index=tab_index)
        snap = await snapshot_page(
            page,
            selector=selector,
            include_text=include_text,
            max_elements=max_elements,
            max_text_chars=max_text_chars,
        )
        snap['store_name'] = sess.profile.store_name
        snap['active_tab_index'] = sess.active_tab_index
        snap['tabs'] = await self._tab_summaries(sess)
        return snap

    async def click(
        self,
        *,
        store: str,
        ref: str | None = None,
        selector: str | None = None,
        text: str | None = None,
        tab_index: int | None = None,
        double_click: bool = False,
        wait_ms: int = 600,
    ) -> dict[str, Any]:
        sess, page = await self._get_page(store, tab_index=tab_index)
        res = await click_element(
            page,
            ref=ref,
            selector=selector,
            text=text,
            double_click=double_click,
            wait_ms=wait_ms,
        )
        if 'new_tab_index' in res:
            sess.active_tab_index = int(res['new_tab_index'])
            res['switched_to_new_tab'] = True
        return res

    async def type(
        self,
        *,
        store: str,
        text: str,
        ref: str | None = None,
        selector: str | None = None,
        clear: bool = True,
        press_enter: bool = False,
        tab_index: int | None = None,
    ) -> dict[str, Any]:
        _sess, page = await self._get_page(store, tab_index=tab_index)
        return await type_text(
            page,
            text_value=text,
            ref=ref,
            selector=selector,
            clear=clear,
            press_enter=press_enter,
        )

    async def select_or_key(
        self,
        *,
        store: str,
        ref: str | None = None,
        selector: str | None = None,
        option_value: str | None = None,
        option_label: str | None = None,
        key: str | None = None,
        scroll_y: int | None = None,
        tab_index: int | None = None,
    ) -> dict[str, Any]:
        _sess, page = await self._get_page(store, tab_index=tab_index)
        return await select_or_key(
            page,
            ref=ref,
            selector=selector,
            option_value=option_value,
            option_label=option_label,
            key=key,
            scroll_y=scroll_y,
        )

    async def wait(
        self,
        *,
        store: str,
        text: str | None = None,
        selector: str | None = None,
        seconds: float | None = None,
        tab_index: int | None = None,
    ) -> dict[str, Any]:
        _sess, page = await self._get_page(store, tab_index=tab_index)
        return await wait_page(
            page, text=text, selector=selector, seconds=seconds
        )

    async def eval_js(
        self,
        *,
        store: str,
        script: str,
        tab_index: int | None = None,
        max_chars: int = 16000,
    ) -> dict[str, Any]:
        _sess, page = await self._get_page(store, tab_index=tab_index)
        return await eval_js(page, script, max_chars=max_chars)

    async def screenshot(
        self,
        *,
        store: str,
        full_page: bool = False,
        save_path: str | None = None,
        tab_index: int | None = None,
    ) -> tuple[str, str, dict[str, Any]]:
        sess, page = await self._get_page(store, tab_index=tab_index)
        b64, mime, saved = await screenshot_page(
            page,
            save_dir=sess.download_dir,
            full_page=full_page,
            save_path=save_path,
        )
        meta = {
            'ok': True,
            'store_name': sess.profile.store_name,
            'url': page.url,
            'title': await page.title(),
            'saved_path': saved,
        }
        return b64, mime, meta

    async def tabs(
        self,
        *,
        store: str,
        action: str = 'list',
        tab_index: int | None = None,
        url: str | None = None,
    ) -> dict[str, Any]:
        sess = await self._ensure_open_session(store)
        pages = self._valid_pages(sess)
        if action == 'list':
            return {'tabs': await self._tab_summaries(sess)}
        if action == 'switch':
            if tab_index is None:
                raise ValueError('switch 需要提供 tab_index。')
            idx = int(tab_index)
            if idx < 0 or idx >= len(pages):
                raise ValueError(f'tab_index={idx} 越界（共 {len(pages)} 个标签页）。')
            sess.active_tab_index = idx
            await pages[idx].bring_to_front()
            return {'ok': True, 'tabs': await self._tab_summaries(sess)}
        if action == 'new':
            ctx = sess.browser.contexts[0]
            page = await ctx.new_page()
            if url:
                await page.goto(url, wait_until='domcontentloaded', timeout=30000)
            pages = self._valid_pages(sess)
            sess.active_tab_index = len(pages) - 1
            return {'ok': True, 'tabs': await self._tab_summaries(sess)}
        if action == 'close':
            if len(pages) <= 1:
                raise ValueError(
                    '拒绝关闭最后一个标签页：关闭紫鸟最后一个标签页会导致整个店铺环境崩溃退出。'
                    '如需关闭店铺，请改用 ziniao_close_store。'
                )
            idx = sess.active_tab_index if tab_index is None else int(tab_index)
            if idx < 0 or idx >= len(pages):
                raise ValueError(f'tab_index={idx} 越界（共 {len(pages)} 个标签页）。')
            await pages[idx].close()
            remaining = self._valid_pages(sess)
            sess.active_tab_index = min(sess.active_tab_index, len(remaining) - 1)
            return {'ok': True, 'tabs': await self._tab_summaries(sess)}
        raise ValueError(f'Unsupported tabs action: {action}')

    async def downloads(
        self,
        *,
        store: str,
        action: str = 'list',
        filename: str | None = None,
        max_rows: int = 50,
    ) -> dict[str, Any]:
        sess = await self._ensure_open_session(store)
        return await inspect_downloads(
            sess.download_dir,
            action=action,
            filename=filename,
            max_rows=max_rows,
        )

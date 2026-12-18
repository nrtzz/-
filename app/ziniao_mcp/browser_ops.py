"""Fast, compact Playwright page operations for the direct Ziniao MCP server.

Designed specifically for LLM agents (such as Cindy with GPT-6.3 Astra):
- Single-roundtrip DOM snapshot with stable ``data-zn-ref`` IDs (``e1``, ``e2``, ...)
  so the model can inspect tables/text and click precisely without slow screenshots.
- Automatic new-tab detection on clicks (common across Seller Central / e-commerce UIs).
- Structured download directory listing + CSV/TSV/XLSX table preview.
"""

from __future__ import annotations

import asyncio
import base64
import csv
from datetime import UTC, datetime
import json
from pathlib import Path
from typing import Any

from playwright.async_api import Locator, Page

_SNAPSHOT_JS = r"""
({ selector, includeText, maxElements, maxTextChars }) => {
  const root = selector ? document.querySelector(selector) : document.body;
  if (!root) {
    return {
      url: location.href,
      title: document.title,
      error: `Selector not found: ${selector}`,
      text: '',
      elements: [],
    };
  }

  // Clear stale refs before reassigning fresh sequential refs.
  document.querySelectorAll('[data-zn-ref]').forEach((el) => {
    el.removeAttribute('data-zn-ref');
  });

  const isVisible = (el) => {
    const style = window.getComputedStyle(el);
    if (!style || style.display === 'none' || style.visibility === 'hidden') {
      return false;
    }
    if (parseFloat(style.opacity || '1') === 0) return false;
    const rect = el.getBoundingClientRect();
    return rect.width > 1 && rect.height > 1;
  };

  const interactiveSel = [
    'a[href]',
    'button',
    'input:not([type="hidden"])',
    'select',
    'textarea',
    '[role="button"]',
    '[role="link"]',
    '[role="tab"]',
    '[role="menuitem"]',
    '[role="checkbox"]',
    '[role="radio"]',
    '[role="combobox"]',
    '[role="option"]',
    '[contenteditable="true"]',
    '[onclick]',
  ].join(',');

  const elements = [];
  let idx = 1;
  for (const el of root.querySelectorAll(interactiveSel)) {
    if (elements.length >= maxElements) break;
    if (!isVisible(el)) continue;
    const tag = el.tagName.toLowerCase();
    const role = el.getAttribute('role') || '';
    const aria = (el.getAttribute('aria-label') || '').trim();
    const rawText = (el.innerText || el.textContent || aria || '')
      .replace(/\s+/g, ' ')
      .trim()
      .slice(0, 120);
    const placeholder = (el.getAttribute('placeholder') || '').trim().slice(0, 80);
    const inputType = tag === 'input' ? (el.getAttribute('type') || 'text') : '';
    let value = '';
    if (tag === 'input' || tag === 'textarea' || tag === 'select') {
      if (inputType !== 'password') {
        value = String(el.value ?? '').slice(0, 100);
      }
    }
    const href = tag === 'a' ? (el.getAttribute('href') || '').slice(0, 180) : '';
    if (!rawText && !placeholder && !value && !aria && tag === 'a' && !href) {
      continue;
    }
    const ref = `e${idx++}`;
    el.setAttribute('data-zn-ref', ref);
    const item = { ref, tag };
    if (role) item.role = role;
    if (inputType) item.type = inputType;
    if (rawText) item.text = rawText;
    if (placeholder) item.placeholder = placeholder;
    if (value) item.value = value;
    if (href) item.href = href;
    if (el.disabled || el.getAttribute('aria-disabled') === 'true') {
      item.disabled = true;
    }
    if (tag === 'input' && (inputType === 'checkbox' || inputType === 'radio')) {
      item.checked = Boolean(el.checked);
    }
    elements.push(item);
  }

  let text = '';
  if (includeText) {
    const raw = (root.innerText || '').replace(/\r/g, '');
    const lines = raw
      .split('\n')
      .map((line) => line.replace(/[ \t]+/g, ' ').trim())
      .filter(Boolean);
    const joined = lines.join('\n');
    text =
      joined.length > maxTextChars
        ? joined.slice(0, maxTextChars) + `\n... [truncated ${joined.length - maxTextChars} chars]`
        : joined;
  }

  return {
    url: location.href,
    title: document.title,
    text,
    element_count: elements.length,
    elements,
  };
}
"""


def resolve_locator(
    page: Page,
    *,
    ref: str | None = None,
    selector: str | None = None,
    text: str | None = None,
) -> Locator:
    """Resolve a target element by ``data-zn-ref``, CSS/Playwright selector, or text."""
    if ref:
        cleaned = ref.strip()
        return page.locator(f'[data-zn-ref="{cleaned}"]').first
    if selector:
        return page.locator(selector).first
    if text:
        return page.get_by_text(text, exact=False).first
    raise ValueError('Provide one of: ref, selector, or text.')


async def snapshot_page(
    page: Page,
    *,
    selector: str | None = None,
    include_text: bool = True,
    max_elements: int = 120,
    max_text_chars: int = 6000,
) -> dict[str, Any]:
    """Capture a compact text + numbered interactive element snapshot."""
    max_elements = max(1, min(int(max_elements), 300))
    max_text_chars = max(200, min(int(max_text_chars), 25000))
    return await page.evaluate(
        _SNAPSHOT_JS,
        {
            'selector': selector or None,
            'includeText': bool(include_text),
            'maxElements': max_elements,
            'maxTextChars': max_text_chars,
        },
    )


async def click_element(
    page: Page,
    *,
    ref: str | None = None,
    selector: str | None = None,
    text: str | None = None,
    double_click: bool = False,
    wait_ms: int = 600,
    timeout_ms: int = 15000,
) -> dict[str, Any]:
    """Click an element and report whether a new tab opened."""
    context = page.context
    before_pages = list(context.pages)
    locator = resolve_locator(page, ref=ref, selector=selector, text=text)
    await locator.scroll_into_view_if_needed(timeout=timeout_ms)
    if double_click:
        await locator.dblclick(timeout=timeout_ms)
    else:
        await locator.click(timeout=timeout_ms)
    if wait_ms > 0:
        await asyncio.sleep(min(wait_ms, 5000) / 1000.0)
    after_pages = list(context.pages)
    new_pages = [p for p in after_pages if p not in before_pages]
    result: dict[str, Any] = {
        'ok': True,
        'url': page.url,
        'title': await page.title(),
    }
    if new_pages:
        newest = new_pages[-1]
        try:
            await newest.wait_for_load_state('domcontentloaded', timeout=5000)
        except Exception:
            pass
        result['new_tab_index'] = after_pages.index(newest)
        result['new_tab_url'] = newest.url
        result['new_tab_title'] = await newest.title()
    return result


async def type_text(
    page: Page,
    *,
    text_value: str,
    ref: str | None = None,
    selector: str | None = None,
    clear: bool = True,
    press_enter: bool = False,
    timeout_ms: int = 15000,
) -> dict[str, Any]:
    """Fill or type text into an input/textarea/contenteditable element."""
    locator = resolve_locator(page, ref=ref, selector=selector)
    await locator.scroll_into_view_if_needed(timeout=timeout_ms)
    if clear:
        await locator.fill(text_value, timeout=timeout_ms)
    else:
        await locator.click(timeout=timeout_ms)
        await locator.type(text_value, timeout=timeout_ms)
    if press_enter:
        await locator.press('Enter', timeout=timeout_ms)
        await asyncio.sleep(0.4)
    return {
        'ok': True,
        'url': page.url,
        'title': await page.title(),
    }


async def select_or_key(
    page: Page,
    *,
    ref: str | None = None,
    selector: str | None = None,
    option_value: str | None = None,
    option_label: str | None = None,
    key: str | None = None,
    scroll_y: int | None = None,
    timeout_ms: int = 15000,
) -> dict[str, Any]:
    """Perform a dropdown selection, keyboard press, or vertical scroll."""
    actions: list[str] = []
    if option_value is not None or option_label is not None:
        locator = resolve_locator(page, ref=ref, selector=selector)
        if option_label is not None:
            await locator.select_option(label=option_label, timeout=timeout_ms)
            actions.append(f'select(label={option_label})')
        else:
            await locator.select_option(value=option_value, timeout=timeout_ms)
            actions.append(f'select(value={option_value})')
    if key:
        await page.keyboard.press(key)
        actions.append(f'key({key})')
    if scroll_y is not None:
        await page.evaluate('(dy) => window.scrollBy(0, dy)', int(scroll_y))
        actions.append(f'scroll({int(scroll_y)})')
    if not actions:
        raise ValueError(
            'Provide option_value/option_label, key, or scroll_y.'
        )
    await asyncio.sleep(0.25)
    return {
        'ok': True,
        'actions': actions,
        'url': page.url,
        'title': await page.title(),
    }


async def wait_page(
    page: Page,
    *,
    text: str | None = None,
    selector: str | None = None,
    seconds: float | None = None,
    timeout_ms: int = 15000,
) -> dict[str, Any]:
    """Wait for text, a selector, or a bounded sleep (max 20s)."""
    if text:
        await page.get_by_text(text, exact=False).first.wait_for(
            state='visible', timeout=timeout_ms
        )
    elif selector:
        await page.locator(selector).first.wait_for(
            state='visible', timeout=timeout_ms
        )
    else:
        delay = max(0.1, min(float(seconds or 2.0), 20.0))
        await asyncio.sleep(delay)
    return {
        'ok': True,
        'url': page.url,
        'title': await page.title(),
    }


async def eval_js(
    page: Page,
    script: str,
    *,
    max_chars: int = 16000,
) -> dict[str, Any]:
    """Evaluate JavaScript in the page context and return bounded JSON."""
    cleaned = script.strip()
    if not cleaned:
        raise ValueError('script is required.')
    # Support both bare expressions (`document.title`) and statements (`const x = ...; return x;`).
    wrapper = (
        f'async () => {{\n'
        f'  try {{\n'
        f'    return await (async () => ({cleaned}))();\n'
        f'  }} catch (_exprErr) {{\n'
        f'    return await (async () => {{\n{cleaned}\n}})();\n'
        f'  }}\n'
        f'}}'
    )
    value = await page.evaluate(wrapper)
    serialized = json.dumps(value, ensure_ascii=False, default=str)
    truncated = len(serialized) > max_chars
    if truncated:
        return {
            'ok': True,
            'truncated': True,
            'total_chars': len(serialized),
            'result_preview': serialized[:max_chars],
        }
    return {'ok': True, 'truncated': False, 'result': value}


def _save_screenshot_bytes(path: Path, raw: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return str(path)


async def screenshot_page(
    page: Page,
    *,
    save_dir: Path,
    full_page: bool = False,
    save_path: str | None = None,
) -> tuple[str, str, str]:
    """Capture compressed JPEG screenshot and persist a copy on disk."""
    raw = await page.screenshot(
        type='jpeg',
        quality=72,
        full_page=bool(full_page),
    )
    stamp = datetime.now(UTC).strftime('%Y%m%d_%H%M%S')
    target = (
        Path(save_path)
        if save_path
        else save_dir / f'screenshot_{stamp}.jpg'
    )
    saved = await asyncio.to_thread(_save_screenshot_bytes, target, raw)
    return base64.b64encode(raw).decode('ascii'), 'image/jpeg', saved


def _read_tabular_preview_sync(
    file_path: Path, max_rows: int
) -> dict[str, Any]:
    suffix = file_path.suffix.lower()
    if suffix in ('.csv', '.tsv'):
        delim = '\t' if suffix == '.tsv' else ','
        rows: list[list[str]] = []
        with file_path.open('r', encoding='utf-8-sig', errors='replace') as fp:
            reader = csv.reader(fp, delimiter=delim)
            for idx, row in enumerate(reader):
                if idx >= max_rows + 1:
                    break
                rows.append(row)
        headers = rows[0] if rows else []
        data_rows = rows[1:] if len(rows) > 1 else []
        return {
            'format': suffix.lstrip('.'),
            'headers': headers,
            'rows': data_rows,
            'preview_rows': len(data_rows),
        }
    if suffix == '.xlsx':
        import openpyxl  # noqa: PLC0415

        wb = openpyxl.load_workbook(
            str(file_path), read_only=True, data_only=True
        )
        try:
            sheet_names = list(wb.sheetnames)
            ws = wb[sheet_names[0]]
            rows = []
            for idx, row in enumerate(ws.iter_rows(values_only=True)):
                if idx >= max_rows + 1:
                    break
                rows.append(['' if v is None else str(v) for v in row])
        finally:
            wb.close()
        headers = rows[0] if rows else []
        data_rows = rows[1:] if len(rows) > 1 else []
        return {
            'format': 'xlsx',
            'sheets': sheet_names,
            'active_sheet': sheet_names[0] if sheet_names else '',
            'headers': headers,
            'rows': data_rows,
            'preview_rows': len(data_rows),
        }
    text = file_path.read_text(encoding='utf-8', errors='replace')[:8000]
    return {'format': suffix.lstrip('.') or 'text', 'text_preview': text}


def _list_downloads_sync(
    download_dir: Path,
    *,
    action: str = 'list',
    filename: str | None = None,
    max_rows: int = 50,
) -> dict[str, Any]:
    if not download_dir.is_dir():
        return {'download_dir': str(download_dir), 'files': []}
    files = sorted(
        (p for p in download_dir.iterdir() if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    listing = [
        {
            'name': p.name,
            'size_bytes': p.stat().st_size,
            'modified_at': datetime.fromtimestamp(
                p.stat().st_mtime, tz=UTC
            ).isoformat(),
            'path': str(p),
        }
        for p in files[:50]
    ]
    if action != 'read_preview':
        return {'download_dir': str(download_dir), 'files': listing}
    target: Path | None = None
    if filename:
        candidate = (download_dir / Path(filename).name).resolve()
        if candidate.is_file() and candidate.parent == download_dir.resolve():
            target = candidate
    elif files:
        target = files[0]
    if target is None:
        return {
            'download_dir': str(download_dir),
            'error': f'File not found: {filename or "(no downloads yet)"}',
            'files': listing,
        }
    preview = _read_tabular_preview_sync(
        target, max(1, min(int(max_rows), 200))
    )
    return {
        'download_dir': str(download_dir),
        'file': target.name,
        'path': str(target),
        'size_bytes': target.stat().st_size,
        **preview,
    }


async def inspect_downloads(
    download_dir: Path,
    *,
    action: str = 'list',
    filename: str | None = None,
    max_rows: int = 50,
) -> dict[str, Any]:
    """List or preview downloaded report files off the event loop."""
    return await asyncio.to_thread(
        _list_downloads_sync,
        download_dir,
        action=action,
        filename=filename,
        max_rows=max_rows,
    )

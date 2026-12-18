"""MCP tool definitions and dispatcher for the direct local Ziniao MCP server."""

from __future__ import annotations

import json
from typing import Any

from app.ziniao_mcp.session import ZiniaoSessionManager

_STORE_PROP = {
    'type': 'string',
    'description': (
        '店铺名称（支持模糊匹配，如 "正香"）或 ziniao_list_stores 返回的 '
        'browser_oauth。未打开时会自动启动该店铺紫鸟环境。'
    ),
}

_TAB_PROP = {
    'type': 'integer',
    'description': '可选标签页序号（从 0 开始，不填默认操作当前活跃标签页）。',
}

TOOLS: list[dict[str, Any]] = [
    {
        'name': 'ziniao_list_stores',
        'description': (
            '列出本机紫鸟客户端中当前员工有权限的全部店铺（含店铺名、browser_oauth、'
            '是否已打开及当前网址）。若紫鸟未启动会自动拉起 WebDriver 模式。'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'keyword': {
                    'type': 'string',
                    'description': '可选关键词，按店铺名或 browser_oauth 筛选。',
                },
                'refresh': {
                    'type': 'boolean',
                    'description': '是否向紫鸟实时刷新列表（默认 true）。',
                },
            },
        },
        'annotations': {'readOnlyHint': True},
    },
    {
        'name': 'ziniao_open_store',
        'description': (
            '打开指定紫鸟店铺环境并连接浏览器（已打开则秒级复用，不会重复冷启动）。'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'store': _STORE_PROP,
                'url': {
                    'type': 'string',
                    'description': '可选，打开店铺后立即跳转的网址。',
                },
            },
            'required': ['store'],
        },
    },
    {
        'name': 'ziniao_close_store',
        'description': '关闭指定紫鸟店铺浏览器环境释放内存（不影响其他店铺与紫鸟客户端）。',
        'inputSchema': {
            'type': 'object',
            'properties': {'store': _STORE_PROP},
            'required': ['store'],
        },
    },
    {
        'name': 'browser_navigate',
        'description': '在指定店铺浏览器中打开或跳转到目标 URL。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'store': _STORE_PROP,
                'url': {'type': 'string', 'description': '完整目标网址（含 https://）。'},
                'tab_index': _TAB_PROP,
                'wait_until': {
                    'type': 'string',
                    'enum': ['domcontentloaded', 'load', 'networkidle', 'commit'],
                    'description': '加载等待时机，默认 domcontentloaded（最快）。',
                },
            },
            'required': ['store', 'url'],
        },
    },
    {
        'name': 'browser_snapshot',
        'description': (
            '极速读取页面精简文本与全部可见可交互元素（自动分配编号 ref 如 e1、e2…）。'
            '优先用本工具看页面和找按钮，比截屏快 10 倍且省 Token。'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'store': _STORE_PROP,
                'tab_index': _TAB_PROP,
                'selector': {
                    'type': 'string',
                    'description': '可选 CSS 选择器，仅抓取页面局部区域（如主表格）。',
                },
                'include_text': {
                    'type': 'boolean',
                    'description': '是否返回页面可读正文/表格文本（默认 true）。',
                },
                'max_elements': {
                    'type': 'integer',
                    'description': '最多返回多少个可交互元素（默认 120，上限 300）。',
                },
                'max_text_chars': {
                    'type': 'integer',
                    'description': '最多返回正文字符数（默认 6000，上限 25000）。',
                },
            },
            'required': ['store'],
        },
        'annotations': {'readOnlyHint': True},
    },
    {
        'name': 'browser_click',
        'description': (
            '点击页面元素（优先传 browser_snapshot 给出的 ref 如 "e12"，也可传 '
            'selector 或可见文字 text）。如果点击弹出新标签页会自动切过去。'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'store': _STORE_PROP,
                'ref': {'type': 'string', 'description': '元素编号，如 "e12"。'},
                'selector': {'type': 'string', 'description': 'CSS/Playwright 选择器。'},
                'text': {'type': 'string', 'description': '元素上的可见文本。'},
                'tab_index': _TAB_PROP,
                'double_click': {'type': 'boolean', 'description': '是否双击（默认 false）。'},
                'wait_ms': {
                    'type': 'integer',
                    'description': '点击后等待毫秒数（默认 600）。',
                },
            },
            'required': ['store'],
        },
    },
    {
        'name': 'browser_type',
        'description': '向输入框填入文本（支持清空后填写或追加，以及回车提交）。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'store': _STORE_PROP,
                'ref': {'type': 'string', 'description': '输入框编号，如 "e5"。'},
                'selector': {'type': 'string', 'description': '输入框 CSS 选择器。'},
                'text': {'type': 'string', 'description': '要输入的文本内容。'},
                'clear': {
                    'type': 'boolean',
                    'description': '输入前是否清空原内容（默认 true）。',
                },
                'press_enter': {
                    'type': 'boolean',
                    'description': '输入完成后是否按 Enter（默认 false）。',
                },
                'tab_index': _TAB_PROP,
            },
            'required': ['store', 'text'],
        },
    },
    {
        'name': 'browser_select_or_key',
        'description': '操作原生下拉框选值、发送键盘按键（如 Enter/Escape/PageDown）或滚动页面。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'store': _STORE_PROP,
                'ref': {'type': 'string', 'description': '下拉框元素编号。'},
                'selector': {'type': 'string', 'description': '下拉框 CSS 选择器。'},
                'option_value': {'type': 'string', 'description': '按 option value 选中。'},
                'option_label': {'type': 'string', 'description': '按可见选项文字选中。'},
                'key': {'type': 'string', 'description': '键盘按键名，如 Enter/Tab/Escape。'},
                'scroll_y': {
                    'type': 'integer',
                    'description': '纵向滚动像素数，正数向下、负数向上（如 800）。',
                },
                'tab_index': _TAB_PROP,
            },
            'required': ['store'],
        },
    },
    {
        'name': 'browser_wait',
        'description': '等待页面加载完成：可等指定文字出现、等元素出现，或短暂等待秒数（上限 20 秒）。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'store': _STORE_PROP,
                'text': {'type': 'string', 'description': '等待此文本可见。'},
                'selector': {'type': 'string', 'description': '等待此 CSS 选择器可见。'},
                'seconds': {'type': 'number', 'description': '固定等待秒数（默认 2，上限 20）。'},
                'tab_index': _TAB_PROP,
            },
            'required': ['store'],
        },
        'annotations': {'readOnlyHint': True},
    },
    {
        'name': 'browser_eval_js',
        'description': (
            '在店铺页面上下文执行一段只读/数据提取 JS（支持单行表达式或含 return 的函数体），'
            '适合一次批量提取整张报表、广告活动列表或页面结构化数据。'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'store': _STORE_PROP,
                'script': {'type': 'string', 'description': 'JavaScript 表达式或语句块。'},
                'tab_index': _TAB_PROP,
                'max_chars': {
                    'type': 'integer',
                    'description': '返回 JSON 最大字符数（默认 16000）。',
                },
            },
            'required': ['store', 'script'],
        },
    },
    {
        'name': 'browser_screenshot',
        'description': (
            '对当前店铺页面截屏并直接回传图片给模型查看（同时落盘保存），'
            '适合核对图表、验证码、复杂弹窗或最终结果确认。'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'store': _STORE_PROP,
                'full_page': {
                    'type': 'boolean',
                    'description': '是否整页长截图（默认 false，仅可视区更快）。',
                },
                'save_path': {'type': 'string', 'description': '可选自定义保存路径。'},
                'tab_index': _TAB_PROP,
            },
            'required': ['store'],
        },
        'annotations': {'readOnlyHint': True},
    },
    {
        'name': 'browser_tabs',
        'description': '管理指定店铺的浏览器标签页：list / switch / new / close（禁止关闭最后一个标签页）。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'store': _STORE_PROP,
                'action': {
                    'type': 'string',
                    'enum': ['list', 'switch', 'new', 'close'],
                    'description': '标签页操作类型。',
                },
                'tab_index': _TAB_PROP,
                'url': {'type': 'string', 'description': 'action=new 时可选打开的网址。'},
            },
            'required': ['store', 'action'],
        },
    },
    {
        'name': 'browser_downloads',
        'description': (
            '查看指定紫鸟店铺下载目录的最新报表文件（action=list），或直接预览 CSV/TSV/XLSX '
            '表头与前 N 行数据（action=read_preview），免手动打开 Excel。'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'store': _STORE_PROP,
                'action': {
                    'type': 'string',
                    'enum': ['list', 'read_preview'],
                    'description': 'list 列出文件，read_preview 预览指定或最新下载文件。',
                },
                'filename': {
                    'type': 'string',
                    'description': 'action=read_preview 时可选文件名，不填默认读最新文件。',
                },
                'max_rows': {
                    'type': 'integer',
                    'description': '预览最大数据行数（默认 50，上限 200）。',
                },
            },
            'required': ['store'],
        },
        'annotations': {'readOnlyHint': True},
    },
]


def _json_text_block(payload: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            'type': 'text',
            'text': json.dumps(payload, ensure_ascii=False, indent=2),
        }
    ]


async def dispatch_tool(
    manager: ZiniaoSessionManager, name: str, args: dict[str, Any]
) -> list[dict[str, Any]]:
    """Invoke a direct Ziniao MCP tool and return MCP content blocks."""
    if name == 'ziniao_list_stores':
        return _json_text_block(
            await manager.list_stores(
                keyword=args.get('keyword'),
                refresh=args.get('refresh', True),
            )
        )
    if name == 'ziniao_open_store':
        return _json_text_block(
            await manager.open_store(
                store=str(args.get('store') or ''),
                url=args.get('url'),
            )
        )
    if name == 'ziniao_close_store':
        return _json_text_block(
            await manager.close_store(store=str(args.get('store') or ''))
        )
    if name == 'browser_navigate':
        return _json_text_block(
            await manager.navigate(
                store=str(args.get('store') or ''),
                url=str(args.get('url') or ''),
                tab_index=args.get('tab_index'),
                wait_until=str(args.get('wait_until') or 'domcontentloaded'),
            )
        )
    if name == 'browser_snapshot':
        return _json_text_block(
            await manager.snapshot(
                store=str(args.get('store') or ''),
                tab_index=args.get('tab_index'),
                selector=args.get('selector'),
                include_text=bool(args.get('include_text', True)),
                max_elements=int(args.get('max_elements', 120)),
                max_text_chars=int(args.get('max_text_chars', 6000)),
            )
        )
    if name == 'browser_click':
        return _json_text_block(
            await manager.click(
                store=str(args.get('store') or ''),
                ref=args.get('ref'),
                selector=args.get('selector'),
                text=args.get('text'),
                tab_index=args.get('tab_index'),
                double_click=bool(args.get('double_click', False)),
                wait_ms=int(args.get('wait_ms', 600)),
            )
        )
    if name == 'browser_type':
        return _json_text_block(
            await manager.type(
                store=str(args.get('store') or ''),
                text=str(args.get('text', '')),
                ref=args.get('ref'),
                selector=args.get('selector'),
                clear=bool(args.get('clear', True)),
                press_enter=bool(args.get('press_enter', False)),
                tab_index=args.get('tab_index'),
            )
        )
    if name == 'browser_select_or_key':
        return _json_text_block(
            await manager.select_or_key(
                store=str(args.get('store') or ''),
                ref=args.get('ref'),
                selector=args.get('selector'),
                option_value=args.get('option_value'),
                option_label=args.get('option_label'),
                key=args.get('key'),
                scroll_y=args.get('scroll_y'),
                tab_index=args.get('tab_index'),
            )
        )
    if name == 'browser_wait':
        return _json_text_block(
            await manager.wait(
                store=str(args.get('store') or ''),
                text=args.get('text'),
                selector=args.get('selector'),
                seconds=args.get('seconds'),
                tab_index=args.get('tab_index'),
            )
        )
    if name == 'browser_eval_js':
        return _json_text_block(
            await manager.eval_js(
                store=str(args.get('store') or ''),
                script=str(args.get('script') or ''),
                tab_index=args.get('tab_index'),
                max_chars=int(args.get('max_chars', 16000)),
            )
        )
    if name == 'browser_screenshot':
        b64, mime, meta = await manager.screenshot(
            store=str(args.get('store') or ''),
            full_page=bool(args.get('full_page', False)),
            save_path=args.get('save_path'),
            tab_index=args.get('tab_index'),
        )
        return [
            {'type': 'image', 'data': b64, 'mimeType': mime},
            {'type': 'text', 'text': json.dumps(meta, ensure_ascii=False)},
        ]
    if name == 'browser_tabs':
        return _json_text_block(
            await manager.tabs(
                store=str(args.get('store') or ''),
                action=str(args.get('action') or 'list'),
                tab_index=args.get('tab_index'),
                url=args.get('url'),
            )
        )
    if name == 'browser_downloads':
        return _json_text_block(
            await manager.downloads(
                store=str(args.get('store') or ''),
                action=str(args.get('action') or 'list'),
                filename=args.get('filename'),
                max_rows=int(args.get('max_rows', 50)),
            )
        )
    raise KeyError(f'Unknown tool: {name}')

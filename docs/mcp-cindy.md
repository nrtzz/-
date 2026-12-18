# 在 Cindy 中直接操作紫鸟店铺（团队极速接入指南）

本指南面向日常在 **Cindy** 中办公的运营团队，默认推荐 **直连模式**：**100% 复用同事 Cindy 里已经配好的模型（如 GPT-6.3 Astra、豆包、Grok 等）**，直接操控各自电脑上的紫鸟浏览器，**无需再配第二套 AI 模型、无需装 Codex、无需装 Node.js、无需填写任何 MCP Token**。

---

## 推荐模式：Cindy 直连本机紫鸟 MCP（单大脑 · 零二次配模型 · 零 Token）

```text
同事 A 电脑：Cindy（直接用 A 配好的 GPT-6.3 Astra）──► 127.0.0.1:17777/mcp ──► A 自己的紫鸟（只看 A 的店）
同事 B 电脑：Cindy（直接用 B 配好的任意模型）     ──► 127.0.0.1:17777/mcp ──► B 自己的紫鸟（只看 B 的店）
```

- **直接复用 Cindy 已有模型**：不用再配 `OPENAI_BASE_URL` / `OPENAI_API_KEY` / 模型名，也省去双层 AI 套娃带来的延迟和双倍 API 成本。
- **零 Token 配置**：仅监听本机 `127.0.0.1:17777` 且校验本机 Host，防串号、防局域网访问；Cindy 的 Token 栏直接**留空**。
- **权限天然隔离**：每个运营只控制自己电脑里登录的紫鸟店铺，绝不动他人电脑。

### 第 1 步：双击启动本机紫鸟 MCP（仅需 Python 3.11+ 或 `uv`）
双击运行仓库中的 **`scripts\ziniao-mcp-start.bat`**：
1. 首次会自动创建 `.venv`（不需要 Node.js、不需要 Codex、不需要编译前端）。
2. 自动检测本机紫鸟账号：
   - 如果本机以前装过 Vibe Seller 并绑定过紫鸟，会自动读取（**零输入**）；
   - 新电脑首次运行，只需按提示输入一次自己的 **紫鸟企业名 / 紫鸟员工账号 / 紫鸟密码**（加密保存在本机 `~/.vibe-seller/ziniao-mcp.json`）。
3. 后台常驻启动 `http://127.0.0.1:17777/mcp`，并自动把 URL 复制到剪贴板。

> 日常开机双击 **`scripts\ziniao-mcp-start.bat`** 即可（可发桌面快捷方式，关窗后后台常驻）；停止双击 **`scripts\ziniao-mcp-stop.bat`**。

### 第 2 步：在 Cindy 中接入（20 秒）
1. 打开 Cindy，进入 **设置 › 工具 › 外部 MCP › 添加服务**。
2. 只需填 3 项（Token 留空）：
   - **名称**：`ziniao`
   - **传输类型**：`HTTP`
   - **URL**：`http://127.0.0.1:17777/mcp`
   - **Token**：**留空不填**
3. 保存后，将仓库中的 [`agent/skills/ziniao-cindy-ops/SKILL.md`](../agent/skills/ziniao-cindy-ops/SKILL.md) 导入 Cindy 的 Skills：
   - 优先用极速 DOM 快照（`browser_snapshot`）与 JS 一次抓整表（`browser_eval_js`），比截屏快 10 倍；
   - 下载报表后直接调 `browser_downloads` 读取 CSV/XLSX 分析；
   - **所有改价/调出价/改预算/上架/保存操作前，强制在 Cindy 对话中列出明细由同事确认**。

### 第 3 步：在 Cindy 里直接发指令测试
- **秒测连通**：「帮我列出本机紫鸟里有哪些店铺」
- **只读查数**：「打开【店铺名】看下最近 7 天销售和广告数据，只读查询不要改任何设置」
- **写操作带审批**：「帮我筛出【店铺名】过去 7 天 ACOS 超过 40% 的词，列个降价方案给我确认后再改」

### 提供给 Cindy 的 13 个原生工具
| 分类 | 工具 | 说明 |
|---|---|---|
| 店铺管理 | `ziniao_list_stores` / `ziniao_open_store` / `ziniao_close_store` | 查店铺（支持模糊名）、秒级热复用打开/关闭本机紫鸟店铺 |
| 极速看页 | `browser_snapshot` / `browser_eval_js` / `browser_screenshot` | 50ms 精简文本 + 编号元素快照、JS 一次抓整表、必要时截屏看图 |
| 页面交互 | `browser_navigate` / `browser_click` / `browser_type` / `browser_select_or_key` / `browser_wait` | 跳转、精准按编号点击（自动切新弹窗页）、输入、下拉/滚动/等待 |
| 标签与报表 | `browser_tabs` / `browser_downloads` | 多标签管理（自动禁止关闭最后一个标签防止紫鸟闪退）、预览本地下载的 CSV/XLSX 报表 |

---

## 可选进阶模式：完整 Vibe Seller 后台（仅适合需要网页监控 / 定时巡检）

如果团队另外需要**网页端实时任务面板、多店铺后台排队、或无人值守定时巡检**，本仓库也完整保留了原版 Vibe Seller（已升级支持纯 OpenAI Responses 引擎）：

- **本机一键配置**：复制 [`company-openai.env.example`](../company-openai.env.example) 为 `company-openai.env` 后双击 **`scripts\cindy-local-setup.bat`**，在 Cindy 里按弹窗提示填入 `http://127.0.0.1:7777/api/mcp` 和裸 `vst_...` Token，并导入 [`agent/skills/vibe-seller-cindy/SKILL.md`](../agent/skills/vibe-seller-cindy/SKILL.md)。
- **公用定时任务主机**：如需凌晨自动巡检全公司店铺，建议放到一台**不用于个人办公的闲置 Windows 主机**上运行，不要连到同事的个人办公电脑。

---

## 常见问题排查

- **Cindy 提示连不上 `http://127.0.0.1:17777/mcp`**：双击 `scripts\ziniao-mcp-start.bat` 确认本机服务已启动。
- **更换紫鸟员工账号**：在命令行运行 `scripts\ziniao-mcp-start.bat --reconfigure` 即可重新录入紫鸟账号密码。
- **紫鸟提示未开启 WebDriver 权限（statusCode=-10003）**：需由紫鸟主账号/BOSS 账号在紫鸟后台为对应员工开启 WebDriver 自动化权限。
- **紫鸟提示新终端登录验证**：先手动在紫鸟客户端完成一次设备验证登录，之后即可正常自动化调用。

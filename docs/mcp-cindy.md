# 在 Cindy 中接入 Vibe Seller（本机独立控制自己的紫鸟）

本指南面向通过 **Cindy** 日常办公、需要直接操作紫鸟/防关联浏览器店铺的运营团队。

Vibe Seller 已原生支持 **OpenAI Responses（Codex 引擎）**，可全程接入公司自建 OpenAI 中转 API，**无需任何 Anthropic 账号或协议**。

---

## 推荐架构：每人本机独立安装（各自控各自的紫鸟）

```text
同事 A 电脑：Cindy ──► 127.0.0.1:7777 (A 的 Vibe Seller) ──► A 自己的紫鸟（只看 A 的店）
同事 B 电脑：Cindy ──► 127.0.0.1:7777 (B 的 Vibe Seller) ──► B 自己的紫鸟（只看 B 的店）
                      ▲
                      └── 两边都填同一个「公司自建 OpenAI 中转 API」
```

- **权限天然隔离**：服务仅监听本机 `127.0.0.1:7777`，绝不连别人电脑、绝不串店。
- **零延迟、最稳定**：本机回环直连，不需要配局域网 IP 或开防火墙，互不影响开关机。
- **不卡他人电脑**：各自使用自己电脑算力打开自己的紫鸟店铺。

---

## 一、管理员打包（操作一次，发给全体运营）

1. 将本仓库拉取到本地（或导出代码压缩包）。
2. 复制根目录的 [`company-openai.env.example`](../company-openai.env.example) 为 `company-openai.env`（已在 `.gitignore` 中忽略，**不会被提交到 Git**），填入公司统一的中转地址与默认模型名：

   ```ini
   OPENAI_BASE_URL=https://your-company-relay.example.com/v1
   OPENAI_MODEL=gpt-6.1-sol
   PROFILE_NAME=公司 OpenAI 中转
   ```

3. 把整个文件夹（含 `company-openai.env`）发给运营同事；若希望每人有独立用量统计，再单独发给每人一个 `OPENAI_API_KEY`。

---

## 二、运营同事首次安装（3 分钟完成，无需懂命令行）

### 前置准备
确保同事电脑已安装：
- **紫鸟浏览器**（并已登录自己负责的店铺账号）
- **Cindy 客户端**
- **Python 3.11+（或 `uv`）与 Node.js LTS**

### 步骤 1：双击一键安装与配置脚本
双击运行仓库中的 **`scripts\cindy-local-setup.bat`**，脚本会自动完成以下全部工作：
1. 创建 `.venv` 并安装 Vibe Seller 依赖；
2. 自动检查并安装 `@openai/codex` CLI（OpenAI 引擎所需）；
3. 首次自动构建本机 Web 管理界面；
4. 弹出中文配置向导（已自动带入 `company-openai.env` 中的中转地址和模型名，同事只需粘贴自己的 `OPENAI_API_KEY`），并**实时向中转站探测验证模型可用性**，验证通过自动设为本机默认 AI；
5. 自动生成永久有效的本机 Cindy 专用 MCP Token（`vst_...`），并在本机严格监听 `http://127.0.0.1:7777` 启动后台服务（默认开启 `MAX_AGENT_CONCURRENCY=4`、`VIBE_BROWSER_IDLE_S=1800` 30 分钟紫鸟热保活）；
6. 终端打印 **Cindy 四项接入卡片**，自动把裸 Token 复制到剪贴板，并自动在浏览器打开 `http://127.0.0.1:7777`。

### 步骤 2：在本机后台绑定自己的紫鸟（仅首次）
在自动打开的 `http://127.0.0.1:7777` 页面中，进入 **店铺**，按提示绑定你本机的紫鸟客户端并导入你的店铺。

> **广告任务 10 倍提速建议**：亚马逊店铺强烈建议在 **设置 › 集成 › Amazon Ads API** 完成授权绑定，广告分析与调价直连官方 API，无需逐页点击后台。

### 步骤 3：在 Cindy 中接入本机 Vibe Seller（1 分钟）
1. 打开 Cindy，进入 **设置 › 工具 › 外部 MCP › 添加服务**。
2. 按终端打印的卡片逐项填入：
   - **名称**：`vibe-seller`
   - **传输类型**：`HTTP`
   - **URL**：`http://127.0.0.1:7777/api/mcp`
   - **Token（Bearer 密钥）**：直接 `Ctrl+V` 粘贴裸 `vst_...` 密钥（**不要手写 `Bearer ` 前缀**，Cindy 会自动拼接）
3. 保存后，将仓库中的 [`agent/skills/vibe-seller-cindy/SKILL.md`](../agent/skills/vibe-seller-cindy/SKILL.md) 导入 Cindy 的 Skills，即可强制读写分流（只读直出结果、写操作/花钱操作先人工确认）。

---

## 三、日常开机启停

- **开机启动本机服务**：双击 **`scripts\cindy-local-start.bat`**（可右键发送到桌面快捷方式；关闭黑框后服务仍在后台常驻，不影响 Cindy 调用）。
- **停止本机服务**：双击 **`scripts\cindy-local-stop.bat`**。
- **更换公司中转模型 / 密钥**：再次双击 **`scripts\cindy-local-setup.bat`**，按提示回车修改即可（已有本机 Cindy Token 会自动沿用，无需在 Cindy 重填）。

---

## 四、可选方案：公司独立公共主机（仅限无人值守公共定时任务）

如果团队需要**凌晨自动巡检全公司店铺、自动汇总发送飞书/企微日报**，可以专门准备一台**不用于个人办公的闲置 Windows 主机**登录公共紫鸟只读子账号，再按局域网模式启动：

```powershell
$env:HOST="0.0.0.0"
$env:BACKEND_PORT="7777"
$env:MAX_AGENT_CONCURRENCY="6"
$env:VIBE_BROWSER_IDLE_S="1800"
.\.venv\Scripts\vibe-seller.exe start --host 0.0.0.0 --port 7777
```

然后在公共主机的 **设置 › 集成 › API Key › 新建 API Key** 把顶部地址改为公共主机局域网 IP（如 `http://192.168.1.50:7777`），即可在 Cindy 卡片复制接入信息。**日常个人操店请始终使用本机独立模式，不要连到同事的办公电脑。**

---

## 五、常见问题排查

- **报 401 Unauthorized**：检查 Cindy 的 Token 栏是否多粘贴了 `Bearer ` 前缀；或在终端运行 `scripts\cindy-local-setup.bat` 重新核对 Token。
- **Cindy 提示连不上 `127.0.0.1:7777`**：双击 `scripts\cindy-local-start.bat` 确认本机 Vibe Seller 后台已启动。
- **验证中转提示模型不存在或已下线**：中转站模型列表有更新，重新运行 `scripts\cindy-local-setup.bat` 输入中转站当前可用模型名即可。
- **同一个店铺尽量不同时派两个写任务**：虽然 Vibe Seller 内部通过 CDP Mux 隔离标签页，但同一店铺同时执行多个写入/调价任务仍可能产生页面状态互相覆盖。

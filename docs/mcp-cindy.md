# 在 Cindy 中接入 Vibe Seller（团队极速操作店铺指南）

本指南面向通过 **Cindy** 日常办公、需要直接操作紫鸟/防关联浏览器店铺的运营团队。Vibe Seller 后台可**全程走公司自建 OpenAI Responses 中转 API（Codex 引擎）**，不需要 Anthropic 账号或协议。

---

## 一、服务端准备（管理员操作一次）

### 1. 配置公司 OpenAI 中转 API（无需 Anthropic）
1. 打开 Vibe Seller 网页后台（如 `http://192.168.x.x:7777`），进入 **设置 › AI › 添加模型**。
2. 引擎选择 **OpenAI Responses（推荐）**。
3. 填入：
   - **配置名称**：如 `公司 OpenAI 中转`
   - **API 密钥**：填入中转 API Key（`OPENAI_API_KEY`）
   - **模型**：如 `gpt-5.5` / `gpt-5.4`（`OPENAI_MODEL`）
   - **OPENAI_BASE_URL**：填入中转站地址（如 `https://your-relay.example.com/api` 或 `http://192.168.x.x:8080/v1`）
4. 勾选「创建后设为我的默认 AI」，点击 **创建**（系统会自动发一次极小工具调用测试，通过即保存）。

### 2. 推荐提速环境变量（生产多运营并发必配）
在启动 Vibe Seller 的环境变量中设置以下参数，可大幅减少排队和紫鸟冷启动等待：

```bash
# 多运营同时派活并发数（默认 2，推荐按机器内存设 4~8）
MAX_AGENT_CONCURRENCY=6

# 紫鸟/店铺浏览器空闲保活秒数（默认 300 秒，推荐 1800 秒 = 30 分钟，避免频繁冷启动）
VIBE_BROWSER_IDLE_S=1800

# 监听内网所有网卡，供同事 Cindy 连接
HOST=0.0.0.0
BACKEND_PORT=7777
```

> **广告任务 10 倍提速建议**：亚马逊店铺强烈建议在 Vibe Seller 的 **设置 › 集成 › Amazon Ads API** 完成授权绑定，广告分析与调价直连官方 API，无需逐页点击后台。

### 3. 为运营同事生成 API Key
1. 进入 **设置 › 集成 › API Key › 新建 API Key**（建议按同事名字命名，如 `cindy-xiaowang`）。
2. 把顶部的「服务器地址」改成公司内网实际 IP（如 `http://192.168.1.50:7777`，不要留 `localhost`）。
3. 弹窗第一个卡片即是 **Cindy** 的四项配置，直接发给同事或在同事电脑复制填入。

---

## 二、同事在 Cindy 里接入（1 分钟完成）

1. 打开 Cindy，进入 **设置 › 工具 › 外部 MCP › 添加服务**。
2. 按弹窗中的 **Cindy** 卡片逐项填入：
   - **名称**：`vibe-seller`
   - **传输类型**：`HTTP`
   - **URL**：`http://<公司服务器IP>:7777/api/mcp`
   - **Token（Bearer 密钥）**：直接粘贴裸 `vst_...` 密钥（**不要手写 `Bearer ` 前缀**，Cindy 会自动拼接）
3. 保存后，建议将仓库内的 [`agent/skills/vibe-seller-cindy/SKILL.md`](../agent/skills/vibe-seller-cindy/SKILL.md) 导入 Cindy 的 Skills，可省去每轮对话的摸索步骤并强制读写分流（只读直出、写操作先确认）。

---

## 三、常见问题排查

- **报 401 Unauthorized**：检查是否多粘贴了 `Bearer ` 前缀，或 API Key 已被撤销/过期。
- **连不上内网地址**：确认 Vibe Seller 启动机器防火墙已放行 `7777` 端口，且 Cindy 填的是局域网 IP 而非 `127.0.0.1`。
- **多运营同时查同一个店铺**：Vibe Seller 内部通过 CDP Mux 隔离标签页，但建议同一时间一个店铺只跑一个写操作任务，避免后台页面状态互相干扰。

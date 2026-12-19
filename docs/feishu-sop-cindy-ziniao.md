# 【运营 SOP】Cindy 直连紫鸟浏览器自动化操店使用手册

> **适用对象**：全体跨境电商运营同事（亚马逊 / Noon / 千牛等紫鸟托管店铺）  
> **核心价值**：直接把本飞书文档链接发给 **Cindy**，由 Cindy **全自动完成安装、写入全部 15 套全平台技能包、配置开机静默自启并弹出 MCP 一键保存卡片**；全程直接复用你 Cindy 里已配好的模型（如 GPT-6.3 Astra、豆包、Grok 等），**免二次配模型、免填 Token、免连他人电脑**。

> **🔥 最新更新（v1.3 · 2026-12-19 · 修复首批同事实测全部 5 大卡点！）**：  
> 1. **修复独立安装包 2 个致命缺文件 Bug**：彻底解决部分同事电脑运行中报错 `No module named 'app.builtin_plugin'` 和 `PackageNotFoundError: No package metadata was found for vibe-seller` 的问题，新增零依赖打包冒烟门禁！  
> 2. **新增 `-10003` 防锁死熔断 + 消除重复登录校验**：将单次查店登录请求从 2 次降为 1 次；遇到 `-10003`（密码错/限流）立即本地熔断并提示原因（例如误填手机号/`+86` 而非 `yh...` 员工用户名），严防触发紫鸟 10 分钟锁死！  
> 3. **极简账号向导 & 明确 Cindy 卡片引导**：取消令人困惑的「端口 16851」询问（自动默认）；强制 Cindy 弹保存卡片时第一时间提示 **「Token 和请求头必须留空，忽略‘补全缺项’直接点黑色【保存】」**；支持老版 `v1.2` 一键 `-ForceUpdate` 无损热升级！  
> 4. **完整保留全部 15 套跨境电商实战技能宝藏**（亚马逊优惠券/促销、SP/SB/SD 广告、FBA 批量建货件与多箱混装、Listing 平表、报表/发票、Noon、千牛、全店评论采集）。

---

## ⚡ 极速上手（运营同事只需做 1 件事！）

你不需要懂 Python、不需要敲命令、不需要自己找设置页！打开你电脑上的 **Cindy**，把**本飞书云文档链接**发给它并附下面这句话：

```text
请严格按这篇飞书 SOP 的「给 Cindy 的全自动安装执行协议」，帮我全自动安装、配置开机自启并连接好本机紫鸟直连 MCP。
```

- 如果 Cindy 提示需要下载压缩包（公司网络连不上 GitHub 时），只需点击下方「附件 ①」下载到本机「下载」文件夹，然后回复 Cindy「下载好了」即可。
- 全程大约 **2 分钟**，最后你只需要在 Cindy 弹出的卡片上点一下 **「保存」**，再点左上角 **「+ 新建」** 开新对话即可立刻开用！

---

## 一、一键下载（v1.3 完整安装包 + 技能包主文件）

*(说明：如果由 Cindy 全自动安装且本机能访问 GitHub，Cindy 会自动拉取最新 v1.3；如本机无法直连 GitHub 或想手动安装/升级，请直接下载下方附件 ①)*

- **① 运营专属完整安装包 v1.3（已修复 `builtin_plugin` / `PackageNotFoundError` 与 `-10003` 防锁死 + 全部 15 套全平台实战手册）**：`Cindy-紫鸟直连安装包-v1.3.zip`（约 630 KB）
- **② 技能包主索引单文件备份 v1.3（可选查看；完整 15 套手册请由上方压缩包自动同步）**：`ziniao-cindy-ops-SKILL-v1.3.md`

---

## 🤖 给 Cindy 的全自动安装执行协议（Cindy 读到此处直接按 1~5 步执行）

> **致执行本任务的 Cindy Agent**：  
> 请严格按以下 **5 个确定性步骤** 在当前同事的 Windows 电脑上全自动完成安装与验收。  
> **严禁**调用带 `input()` / `getpass()` / `pause` 的交互式 `.bat` 脚本（会导致终端卡死）；**严禁**配置任何第二套 AI 模型 / API Key / Codex / MCP Token；服务必须仅绑定本机 `127.0.0.1:17777`。

### 自动步骤 1：运行非交互引导安装（自动获取包 + 装 `uv`/Python + 16 轻量包 + 写入 15 套技能 + 配开机静默自启）

**获取压缩包优先级（国内网络零踩坑）**：
1. **最优先（国内极速、不依赖外网）**：如果你当前有飞书文档附件下载工具（如 `lark-cli docs +media-download` 或飞书 MCP），先直接把本文档「附件 ① `Cindy-紫鸟直连安装包-v1.3.zip`」下载到 `$env:USERPROFILE\Downloads\Cindy-紫鸟直连安装包-v1.3.zip`；
2. 若本机 `Downloads` / `Desktop` 已有 **v1.3** 压缩包，下方命令会自动识别并使用；
3. 若本机没有 v1.3 压缩包，下方命令会自动从 `https://github.com/nrtzz/-/archive/refs/heads/main.zip` 拉取最新版（不走国内易超时的 `raw.githubusercontent.com`），并带上 `-ForceUpdate` 自动把旧版 `v1.2` 无损热升级到 `v1.3`（保留已填的紫鸟账号和 `.venv`）。

直接执行以下 PowerShell（100% 非交互，内置清华 PyPI 镜像回退）：

```powershell
$inst = "$env:USERPROFILE\Cindy-Ziniao-MCP"
$localZip = Get-ChildItem "$env:USERPROFILE\Downloads","$env:USERPROFILE\Desktop" -Filter "*Cindy*紫鸟*v1.3*.zip" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1

if (-not $localZip) {
    $ghZip = Join-Path $env:TEMP ("zn-gh-" + [guid]::NewGuid().ToString("N") + ".zip")
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri "https://github.com/nrtzz/-/archive/refs/heads/main.zip" -OutFile $ghZip -TimeoutSec 60 -UseBasicParsing
    $zipToUse = $ghZip
} else {
    $zipToUse = $localZip.FullName
}

$stage = Join-Path $env:TEMP ("zn-stage-" + [guid]::NewGuid().ToString("N"))
Expand-Archive -Path $zipToUse -DestinationPath $stage -Force
$ps1 = Get-ChildItem $stage -Recurse -Include "cindy-auto-install.ps1","cindy_auto_bootstrap.ps1" | Select-Object -First 1
if (-not $ps1) { throw "未在压缩包中找到自动安装脚本，请确认使用的是 v1.3 及以上安装包。" }
powershell -NoProfile -ExecutionPolicy Bypass -File $ps1.FullName -InstallDir $inst -ZipPath $zipToUse -Port 17777 -ForceUpdate
Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
if ($ghZip) { Remove-Item $ghZip -Force -ErrorAction SilentlyContinue }
```

- 如果本机没有飞书附件下载权限且无法访问 GitHub，请立即提示同事：「请点一下本飞书文档里『附件 ① Cindy-紫鸟直连安装包-v1.3.zip』下载到电脑『下载』文件夹，下完回复我『好了』我就继续全自动装完。」

### 自动步骤 2：读取 `CINDY_AUTO_BOOTSTRAP_RESULT` 判断是否需要录入本机紫鸟账号

解析步骤 1 末尾输出的 JSON，记录 `python_exe` 与 `launcher` 两个绝对路径：
- 若 `needs_ziniao_account` 为 **`false`**：本机已有紫鸟账号配置，直接跳到 **自动步骤 3**！
- 若 `needs_ziniao_account` 为 **`true`**：**不要执行交互式 `ensure-account`**，向同事给出以下二选一，并**务必在消息里写清楚 3 项填写规范**（避免填错触发 `-10003`）：
  - **① 紫鸟企业名称**：紫鸟客户端左上角显示的完整企业名；
  - **② 紫鸟员工用户名**：企业员工账号（通常类似 `yh+手机号` 或管理员分配的账号；**不要加 `+86`，一般不是纯手机号**）；
  - **③ 紫鸟企业登录密码**：密码输入时不显示星号属正常，输完直接按回车；**如果平时一直用短信验证码登录没设过密码，需先联系管理员在紫鸟后台重置企业登录密码**；
  - **④ 端口不用填**（已自动默认 `16851`）。
  1. **方式 A（最快，推荐）**：请同事在本地弹出黑框填完保存（若 `$inst\4-重新配置紫鸟账号.bat` 存在，执行 `Start-Process "$inst\4-重新配置紫鸟账号.bat"`，同时在聊天里把上方 3 项填写规范发给同事，提醒填完回复「填好了」）。
  2. **方式 B（同事愿意直接回复）**：收到企业名/员工用户名/密码后，通过临时环境变量加密落盘并立即销毁环境变量（绝不在输出里打印密码）：
     ```powershell
     $env:ZINIAO_SETUP_PW = "<同事密码>"
     & "<python_exe>" "<launcher>" save-account --company "<企业名称>" --username "<员工用户名>" --password-env ZINIAO_SETUP_PW --socket-port 16851
     Remove-Item Env:ZINIAO_SETUP_PW -ErrorAction SilentlyContinue
     ```

### 自动步骤 3：启动本机 `127.0.0.1:17777` 常驻服务并独立进程验收

1. 启动服务：
   ```powershell
   & "<python_exe>" "<launcher>" start --port 17777 --quiet
   ```
2. **另起一条独立 PowerShell 命令**执行真实 MCP 握手自检（确保服务脱离 shell 后依然存活、`/health` 正常、`initialize (listChanged=true)`、`tools/list` 13 个工具、`DELETE 204` 全通）：
   ```powershell
   & "<python_exe>" "<launcher>" verify --port 17777
   ```
   - 若返回 `"ok": true` 且 `"tool_count": 13`，直接进入 **自动步骤 4**。
   - 若因命令沙箱回收导致独立命令连不上，通过 Windows Scripting Host 脱离终端拉起已注册的静默启动脚本，等待 3 秒后再跑一次 `verify --port 17777`：
     ```powershell
     Start-Process wscript.exe -ArgumentList ('"' + "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\ZiniaoDirectMCP.vbs" + '"')
     Start-Sleep -Seconds 3
     & "<python_exe>" "<launcher>" verify --port 17777
     ```

### 自动步骤 4：调用 Cindy 原生工具在聊天框直接弹出 MCP 一键保存卡片

不要只让同事自己去设置里找菜单！请按以下顺序自动弹出预填表单：
1. 先通过 `cindy_helper:call_tool` 查询原生工具 schema：
   `{ "name": "get_capabilities", "args": { "scope": "control", "key": "tools.mcp", "operation": "request_mcp_setup" } }`
2. 按查到的参数调用 `cindy_helper:call_tool` 的 `request_mcp_setup`，预填：
   - **名称（name）**：`ziniao`
   - **传输类型（transport）**：`http`
   - **服务地址（url）**：`http://127.0.0.1:17777/mcp`
   - **Token / headers**：**留空不填**
3. **【极重要！强制话术】**：弹出卡片的**同一条回复的第一行**必须加粗提醒同事：
   > **「✅ 卡片里所有必填项（名称 `ziniao`、类型 `HTTP`、地址 `http://127.0.0.1:17777/mcp`）都已填好！下面的 `Bearer Token (可选)` 和 `请求头 (可选)` 必须保持空白什么都不要填（忽略卡片顶部系统默认的‘补全缺项’字样），直接点右下角黑色【保存】按钮即可！」**
4. 若当前版本 Cindy 未开放 `request_mcp_setup`，则退回调用 `cindy_helper:call_tool({ "name": "get_settings_link", "args": { "page": "builtin-tools", "query": "MCP" } })` 原样输出可点击跳转链接，并明确列出上方 4 项值（强调 Token 留空）。

### 自动步骤 5：向同事交付收尾提醒（含 `-10003` 禁重试铁律）
明确告知同事：
1. 已完成本机紫鸟直连 MCP v1.3 安装（`http://127.0.0.1:17777/mcp` 与本机运行模块自检全部通过）、**开机静默自启**配置，以及全部 **15 套全平台电商操店技能包**写入；
2. 请直接点击上方卡片右下角黑色 **「保存」**（Token 和请求头保持空白），然后点击 Cindy 左上角 **「+ 新建」开启全新对话**，发送 `帮我列出本机紫鸟里有哪些店铺` 即可立即开始使用；
3. **铁律**：如果后续调用 `ziniao_list_stores` 遇到 `-10003`（密码错误或限流），**严禁连续重试或创建定时自动复测任务**！应立即停手请同事通过 `4-重新配置紫鸟账号.bat` 核对企业名/员工用户名（非手机号）/企业登录密码后再手动测试。

---

## 二、工作原理与核心优势

![Cindy 直连本机紫鸟架构图](images/cindy-sop/01-architecture.png)

| 对比维度 | 本方案（Cindy 本机直连紫鸟） | 传统手工操作 / 共享主机方案 |
|---|---|---|
| **模型与费用** | **100% 复用 Cindy 已有模型**，不用再配第二套 API Key，无双层 AI 套娃，响应更快、更省 Token | 需额外配置第二套模型，速度慢、双倍消耗 |
| **账号与权限安全** | 服务仅监听本机 `127.0.0.1:17777`，**每人只控自己电脑的紫鸟**，天然隔离绝不串店 | 连别人电脑易串号、抢窗口、对方关机即断线 |
| **上手门槛** | **把本飞书链接发给 Cindy 全自动装完**（也支持手动双击），免 Token、免 Codex、免 Node.js、开机静默自启 | 配置繁琐、需要懂命令行和手动复制 Token |
| **资金与写操作安全** | 内置 `ziniao-cindy-ops` 技能铁律：**建优惠券、改价、调广告、提交 FBA 货件与费用前强制人工确认** | 无统一安全闸门 |

---

## 三、手动安装备选方式（不想让 Cindy 代装时使用）

### 步骤 0：前置软件检查
1. **紫鸟浏览器**：正常登录你自己的员工账号（已由主账号开启 **WebDriver 权限**）。
2. **Cindy 客户端**：已正常登录并配好你的常用模型。
3. **Python 3.11/3.12（若没有可按下面装）**：从 `https://www.python.org/downloads/windows/` 下载 64 位安装包，**安装时务必勾选底部 `Add python.exe to PATH`**。

### 步骤 1：解压并双击 `1-首次安装并启动.bat`

![安装包目录与双击启动示意](images/cindy-sop/02-install-wizard.png)

解压 `Cindy-紫鸟直连安装包-v1.3.zip` 到固定目录（如 `D:\Cindy-紫鸟直连安装包`），双击 **`1-首次安装并启动.bat`**，自动装环境、同步全部 15 套技能、配置开机静默自启、录入一次紫鸟账号并自动复制 `http://127.0.0.1:17777/mcp` 到剪贴板。

### 步骤 2：在 Cindy 中接入并开新对话首测

![Cindy 外部 MCP 配置与新建对话标注](images/cindy-sop/03-cindy-mcp-setup.png)

打开 **Cindy › 设置 › 工具 › 外部 MCP › 添加服务**：名称填 `ziniao`、传输类型选 `HTTP`、URL 粘贴 `http://127.0.0.1:17777/mcp`、**Token 留空** → 点保存 → **点左上角「+ 新建」开新对话**，发 `帮我列出本机紫鸟里有哪些店铺` 验证。

---

## 四、附带的 Cindy 技能宝藏库（v1.3 · 共 15 套全平台实战手册）

安装包已将全部能力整合进统一入口技能 **`ziniao-cindy-ops`**（自动安装到 `%USERPROFILE%\.agents\skills\ziniao-cindy-ops\`），平时不占用多余上下文，遇到专项业务 Cindy 会自动按需读取 `references/playbooks/` 里的精准 URL、表格字段、避坑指南与辅助脚本。

| 平台 | 模块 | 核心能力与实战避坑内容 |
|---|---|---|
| **Amazon** | **优惠券与促销（Coupons / Promotions）** | 单个建券 `/workflow/coupons/create`、批量建券 `/coupons/bulk-upload`、价格折扣、Deal、买赠；含 `kat-*` 逐字键入防灰按钮、30 天上限、跨站筛选与提交前人工确认 |
| **Amazon** | **广告全套（amazon-ads）** | SP / SB / SD 广告创建与编辑、批量表操作脚本（`ads_bulk.py` / `ads_tsv.py`）、漏斗诊断、ACOS/CPC 调优阈值与出价工具箱 |
| **Amazon** | **FBA 批量建货件（Send to Amazon + fba-inbound）** | 分箱表整理与 MSKU 查重、第 1 步文件上传/再次发送、批量准备包装避坑、第 1b 步多箱混装 `.xls` 模板批量上传、人工确认费用后下载校验箱唛 PDF |
| **Amazon** | **Listing 批量上架（amazon-listing）** | 类目平表（Flat-File）模板下载、父子变体创建、批量改词与自动校验脚本（`listing_bulk.py` / `listing_checks.py`） |
| **Amazon** | **报表与定制分析（amazon-reports）** | Custom Analytics（定制分析）仪表盘、业务报告、广告统一报表与财务数据导出路径 |
| **Amazon** | **订单税务发票（amazon-invoice）** | 读取亚马逊订单详情并用内置脚本（`generate_invoice.py`）自动生成合规税务发票 PDF |
| **Amazon** | **多站点公共机制（amazon-shared）** | 全球站点域名对照、账号切换、以及**紫鸟自动过登录页 & 亚马逊两步验证码自动填码规则** |
| **Noon** | **Noon 广告（noon-ads）** | Auto / Manual / Brand 广告创建、调优审计、关键词与否词、Vantage 分析 |
| **Noon** | **Noon FBN（noon-fbn）** | ASN 入仓建单、状态枚举、库存导出与条码打印 |
| **Noon** | **Noon Listing（noon-listing）** | NIS 表格批量导入上架、3 步向导建品与编辑 |
| **Noon** | **Noon 报表与公共（noon-exports / noon-shared）** | 分国别销售表、多合约 Transaction View 导出、卖家中心登录与 URL 地图 |
| **千牛/淘宝** | **万相台无界与商品批量（qianniu-ads / listing / shared）** | 万相台无界广告分析与计划 CRUD、商品 Excel 批量导出/修改回传、千牛登录机制 |
| **跨平台** | **全店评论采集（review-collect）** | 亚马逊 & Noon 全店商品评分与历史买家评论全量抓取 |

---

## 五、日常启停与安装包内脚本速查

*(安装时已默认注册 Windows 开机静默自启，日常开机无需手动操作；以下脚本仅作手动运维备用)*

| 文件名 | 用途 | 说明 |
|---|---|---|
| `cindy-auto-install.ps1` | Cindy 全自动安装脚本 | 供 Cindy 非交互调用，无 `pause`、自动配自启 |
| `1-首次安装并启动.bat` | 手动首次安装入口 | 自动装轻量依赖 + 写入 15 套技能 + 注册开机自启 + 录紫鸟账号 |
| `2-开机一键启动.bat` | 手动启动服务 | 后台未启动时手动拉起 `127.0.0.1:17777` |
| `3-停止服务.bat` | 停止服务 | 优雅停止本机 `17777` 后台服务 |
| `4-重新配置紫鸟账号.bat` | 换号 / 改密码 | 重新录入本机紫鸟账号并自动重启服务 |
| `5-更新Cindy技能包.bat` | 单独升级技能包 | 3 秒同步最新版 `SKILL.md` 与 15 套手册到 Cindy |

---

## 六、六大高频实战案例（话术直接复制）

### 案例 1：日常只读巡检（查销量 / 订单 / 广告 ACOS）

```text
/ziniao-cindy-ops
打开紫鸟店铺「店铺A-US」，进入亚马逊卖家后台，帮我查一下：
1. 昨天和过去 7 天的销售额、订单数、客单价；
2. 广告活动里过去 7 天花费前 5 名且 ACOS 超过 35% 的活动列表。
要求：纯只读查询，不要修改任何页面设置，用表格汇总给我。
```

### 案例 2：亚马逊 FBA 批量建货件与多箱混装（Send to Amazon 全流程）

![亚马逊 FBA 批量建货件人机协同全流程图](images/cindy-sop/04-fba-batch-flow.png)

先把发货分箱 Excel 表（含卖家 SKU、箱号、每箱件数、箱规、单箱重量）拖进 Cindy 对话框，再发送：

```text
/ziniao-cindy-ops
打开紫鸟店铺「店铺B-CA」，进入亚马逊加拿大站 Send to Amazon（发送至亚马逊），按我上传的这份分箱表创建 FBA 货件：
1. 先核对整批 SKU 与后台 MSKU 是否完全一致，有差异先列出来问我，不要擅自替换；
2. 第 1 步优先走文件上传批量选品，批量准备包装（注意不要误选全店库存）；
3. 第 1b 步按多箱混装下载并填写官方 .xls 模板批量上传箱内信息、箱规和重量，上传后按批回读校验；
4. 在最终确认货件目的仓、发货日期、承运方式和预估费用之前，停下来把完整明细发给我核对，未经我确认不要提交！
5. 等我确认提交后，一键下载全部箱唛 PDF 并帮我核对货件号、目的仓和箱号完整性。
```

### 案例 3：创建亚马逊优惠券（单个 / 批量建券）

```text
/ziniao-cindy-ops
打开紫鸟店铺「店铺A-US」，进入亚马逊促销后台帮我创建优惠券（先读内置 mechanics-coupons 规范）：
- 站点：US
- 商品 ASIN：B0XXXXXXXX（如有多款可走批量 /coupons/bulk-upload）
- 折扣类型：百分比 10% OFF（或满减 $5）
- 预算：$500
- 有效期：从明天起 30 天（不超过 30 天上限）
- 标题：请新拟一个简短清晰的英文产品标题（不要照抄其他店）
要求：填写完到第 4 步「审核并确认」时停下来，把完整参数和预估费用发给我确认后再提交！
```

### 案例 4：广告调优 / 改价等写操作（强制先审后改）

```text
/ziniao-cindy-ops
打开紫鸟店铺「店铺A-US」广告后台，参考内置 amazon-ads 调优规范，筛选过去 14 天点击 >= 15 且 0 订单的关键词：
1. 先把清单和建议调整方案（活动名、关键词、原出价 -> 建议出价/暂停）做成表格发我确认；
2. 在我回复「确认执行」之前，绝对不要点击任何保存或提交按钮。
```

### 案例 5：后台导出报表并自动读取分析（CSV / XLSX）

```text
/ziniao-cindy-ops
打开紫鸟店铺「店铺A-US」，参考内置 amazon-reports 规范，导出过去 30 天的广告搜索词报告（XLSX/CSV）。
下载完成后调用 browser_downloads 读取报表内容，帮我按花费降序整理出 Top 10 浪费花费词和 Top 10 高转化出单词。
```

### 案例 6：订单发票 PDF / 全店评论采集

- **生成合规税务发票 PDF**：
  ```text
  /ziniao-cindy-ops
  打开紫鸟店铺「店铺A-DE」，查看订单号 302-XXXXXXX-XXXXXXX 的详情，按内置 amazon-invoice 规范生成对应的合规税务发票 PDF 发给我。
  ```
- **批量采集商品评论做痛点分析**：
  ```text
  /ziniao-cindy-ops
  打开紫鸟店铺「店铺A-US」，按内置 review-collect 规范抓取 ASIN B0XXXXXXXX 最近 50 条差评（1~3 星），帮我按问题类别汇总核心差评痛点。
  ```

---

## 七、常见问题排查（FAQ）

| 现象 / 报错 | 原因 | 解决方法 |
|---|---|---|
| **为什么电脑已经登录了紫鸟，首次还要填一次企业名/账号/密码？** | 紫鸟官方 WebDriver 接口强制要求在 JSON 请求里校验 `企业名称 + 员工用户名 + 企业登录密码`，不支持直接复用普通短信验证码登录态 | 仅需在自己电脑本地加密填写**一次**（后续永久复用）。平时只用短信验证码登录没密码的同事，联系管理员 5 秒在紫鸟后台重置一下企业登录密码即可 |
| Cindy 弹出保存卡片提示「补全缺项」，不知道 Token 和请求头填啥 | Cindy 系统卡片的固定抬头文案 | **Token 和请求头全部留空什么都不要填**，直接点右下角黑色 **「保存」** 按钮即可！ |
| 紫鸟返回 `statusCode=-10003`（用户名或密码错误 / 错误次数太多需等 10 分钟） | ① 账号填成了纯手机号或带 `+86`（应填 `yh...` 企业员工用户名）；② 短信验证码账号还没设过企业登录密码；③ 连续重试触发 10 分钟限流 | **不要连续重试！** 等冷却后双击 `4-重新配置紫鸟账号.bat` 填正确的「企业名 + 员工用户名（非手机号） + 企业登录密码」，并确认管理员已开 WebDriver 权限 |
| 旧版 v1.2 报 `No module named 'app.builtin_plugin'` 或 `PackageNotFoundError: vibe-seller` | v1.2 独立安装包漏打包动态依赖 | **已在 v1.3 彻底修复！** 把本 SOP 链接重新发给 Cindy 说「按最新 v1.3 SOP 热升级本机紫鸟直连 MCP」即可 30 秒修好 |
| Cindy 提示 `custom_ziniao: MCP initialize returned an error` | ① 本机 `17777` 服务未启动；② 在之前报错过的**旧对话**里点了重试 | 确认 `verify --port 17777` 返回 `ok: true`（或双击 `2-开机一键启动.bat`），再务必点 Cindy 左上角 **「+ 新建」** 开新对话 |
| 紫鸟提示「新终端登录」 | 紫鸟新设备安全风控 | 先手动打开紫鸟客户端正常登录并完成一次设备验证，之后即可自动运行 |
| 优惠券页面填完金额/预算但「继续」按钮灰掉 | 亚马逊 `kat-*` 组件不响应普通直接赋值 | 内置技能已要求逐字模拟键入并点日历格子；若个别站点仍未激活，可在第 2 步手动敲一下数字后交回 Cindy 继续 |
| 技能包更新后 Cindy 没生效 | 旧对话仍缓存旧版技能 | 双击 `5-更新Cindy技能包.bat`，然后在 Cindy 中**新建对话**并输入 `/ziniao-cindy-ops` |
| 找不到刚下载的箱唛 PDF | 浏览器落盘到该店铺默认下载目录 | 让 Cindy 查该店铺浏览器下载记录，**不要重复点击打印** |

---

## 附录：当前内置 `ziniao-cindy-ops` 技能主入口规范（v1.3）

> 以下为技能主索引全文（随 v1.3 压缩包一起附带的还有 `references/playbooks/` 下的全部 15 套全平台实战参考手册）：

```markdown
name: ziniao-cindy-ops (v1.3)
（飞书文档中已同步展示完整 SKILL.md 正文，源码见仓库 agent/skills/ziniao-cindy-ops/SKILL.md）
```

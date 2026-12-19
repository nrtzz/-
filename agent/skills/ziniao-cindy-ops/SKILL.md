---
name: ziniao-cindy-ops
description: 在 Cindy 中直接用自身模型通过本机 ziniao-direct-mcp 极速操作自己电脑上的紫鸟浏览器电商店铺（亚马逊、Noon、千牛等）：查销量、看广告 ACOS 与批量调优、创建优惠券与促销、亚马逊 FBA 批量建货件与装箱（Send to Amazon）、Listing 类目平表批量上架、报表导出与 CSV/XLSX 分析、订单发票 PDF 生成、全店评论采集。只要用户要求查看或操作真实店铺后台，必须调用本机 ziniao MCP 工具获取真实页面数据，绝不编造。
---

# Cindy 直连本机紫鸟极速操店规范（全平台技能合集版）

你直接连接本机 `ziniao` MCP，操作的是**当前同事自己电脑上的紫鸟浏览器**。你就是唯一大脑，直接调用本机 `ziniao` MCP 的 13 个工具完成读取与操作。

## 铁律（必须遵守）

1. **绝不编造店铺数据**：所有销售额、订单数、ACOS、CPC、ASIN、库存数、广告活动名称、优惠券状态与货件号，必须来自 `browser_snapshot`、`browser_eval_js`、`browser_downloads` 或 `browser_screenshot` 的真实返回；未获取到就如实说明原因。
2. **写操作/花钱操作必须先经同事确认**：
   - **只读操作**（打开店铺、看销量、看广告数据、巡检 Listing、采集评论、导出并读取报表）：直接一气呵成执行，不要每点一次都问用户。
   - **写入/花钱操作**（创建/修改优惠券与促销、调整广告出价/预算、新建/暂停广告、修改售价/折扣、编辑上架 Listing、提交 FBA 货件及费用、回复买家消息、提现/发邮件）：在真正点击「保存 / 提交 / 发布 / 确认」按钮之前，**必须先把即将修改的具体明细（店铺名、站点、对象、金额/预算/原值 → 新值）列出来请同事确认**，收到明确同意后再执行最后点击。
3. **保护紫鸟环境稳定**：严禁尝试关闭店铺的最后一个标签页；如某个店铺工作完成且用户明确要释放内存，再调用 `ziniao_close_store`。
4. **遇到 `-10003`（密码错误/限流锁死）立刻停止，严禁重试或定时复测**：
   - 如果 `ziniao_list_stores` 或 `ziniao_open_store` 返回 `statusCode=-10003`（用户名或密码错误 / 错误次数过多 / 请 X 分钟后再试），**必须立刻停手**，绝对不要连续重试，也不要创建定时任务自动重试（否则会把同事的紫鸟账号反复锁死 10 分钟）。
   - 直接用大白话提示同事核对：企业名称、**紫鸟企业员工用户名**（通常是 `yh+手机号`，不是纯手机号也不要加 `+86`）、**企业登录密码**（平时仅用短信验证码登录的账号需先联系管理员设置企业密码），修改后再由同事主动发消息重测。

## 极速操作套路（快、准、省 Token）

1. **第一步定位店铺**：首次不知道精确店铺名时先调一次 `ziniao_list_stores(keyword=...)`；如果用户已经说出具体店名（如「正香」），可以直接调用 `ziniao_open_store(store="正香")` 或直接 `browser_snapshot(store="正香")`（未打开的店铺会自动拉起）。
2. **看页面优先用 `browser_snapshot`，不要动辄截屏**：
   - `browser_snapshot` 在 50ms 内返回精简正文 + 所有可交互元素的编号（`ref: "e1"`, `"e2"`...），又快又省 Token。
   - 点击直接用 `browser_click(store=..., ref="e12")`；输入直接用 `browser_type(store=..., ref="e5", text="...")`。
   - 只有在遇到验证码、图表可视化核对、或 DOM 结构异常时才调用 `browser_screenshot`。
3. **批量抓表格用 `browser_eval_js` 一次搞定**：
   - 面对亚马逊广告活动表、业务报表、库存列表、促销列表，直接用 `browser_eval_js` 提取 `table tr` 或页面 JSON 数据，一次拿回几十行完整结构化指标，比翻页截屏快 10 倍。
4. **导出报表直接读本地文件**：
   - 在后台点击下载 CSV / XLSX 后，调用 `browser_downloads(store=..., action="list")` 确认文件落盘，再调 `browser_downloads(store=..., action="read_preview", max_rows=100)` 直接读取表头和数据行进行分析。
5. **亚马逊 FBA 建货件**：按下方「Send to Amazon 批量流程」执行。优先平台原生批量功能，逐行点击的脚本不算批量提交。
6. **弹窗 / 登录检查 / 验证码处理**：
   - 普通登录页不等于需要人工验证。已明确目标店铺、处于该店铺的紫鸟环境和平台官方域名，且未出现安全验证或账号冲突时，直接点击当前步骤的「登录 / Sign in」或「继续」一次，让紫鸟自行完成已配置的登录；不因密码框看似空白就提前要求用户操作。不要读取、记录或索取密码或验证码。
   - 本机紫鸟已配置亚马逊两步验证码自动填充。用户授权进入指定店铺时，在该紫鸟环境的亚马逊官方两步验证页，如为常规自动填码流程、无报错或额外挑战且「登录 / Sign in」可用，直接点一次该按钮，确认是否进入后台。不因出现两步验证标题或浏览器未显示自动填充标记就要求用户接手。只操作页面按钮，不读取、提取、生成、输入或留存验证码，不改设备信任或安全设置。
   - 每步点击后检查结果。进入后台先核对店铺和站点，匹配后继续原任务。若仍未通过、提示验证码缺失或失效、需要手输凭据、滑块、额外设备授权或账号不明确，停止重试，仅请用户在紫鸟内完成必要步骤。业务提交及费用确认要求不变。

## Send to Amazon 批量流程（亚马逊 FBA 建货件）

- **一次整理数据**：按实际发货数量生成「卖家 SKU × 箱号」分箱表，同箱相同 SKU 求和，跨箱保留分配。整批对照后台 MSKU，差异单列核实，不凭相似品名、前缀或连字符擅自替换。先查重，未获明确授权不重复建单。
- **第 1 步选品及数量**：同批补货经确认后可用「再次发送」带入原单，核对当前数量，不重填。新清单优先用「SKU 选择方法 → 文件上传」，下载当前站点模板填入 SKU 和总数量。不要拿原装箱单或第 1b 步模板直接上传。已选对的商品不再重复导入。优先复用已核对的发货地址，新增联系人须单独授权。
- **准备包装**：在目标工作流的本批清单检查操作区、批量菜单和页脚，优先批量准备包装，按实际加载范围分批；页大小设置不代表已加载行数，核对实际选中数、SKU 集合和件数，禁止误选全店库存。表头「设置预处理分类」「设置预处理和标签所有者」只适用于规则相同且获授权的商品，不是批量准备包装入口。若找不到入口，先检查模板导入、页面状态及未满足条件，不要默认整批逐个点击。
- **第 1b 步多箱混装**：优先按亚马逊实际装箱组选择「需要多个包装箱 → 上传 Excel 文件 (.xls)」。下载本工作流对应模板，核对箱号、单位和字段，批量写入每个 SKU 在各箱的件数；若模板支持，一并写入每箱重量和长宽高。保留原格式、公式和标识，不改后缀冒充格式。不同组不可混填。若无法上传或模板不支持部分字段，才用 Web 表单补录；相同箱规只建一组并勾选对应箱号，重量仍按箱核对。不得改用收费人工处理来提速。
- **按批校验、只补差异**：每批一次读取后台行明细、合计和错误；等待状态稳定后对照 SKU、各箱件数、总件数、箱规、重量，避免每行都重新抓取整页或固定等待。只修复失败或遗漏项；超时先回读，避免重复提交。不并发写同一工作流。
- **确认与箱唛**：按货件核对仓库、日期、运输方式、送达时段、费用与授权，未获确认不提交。确认后按货件一次下载全部箱唛，批量校验 PDF 内的货件号、目的仓、箱号唯一性和完整性。下载目录为空先查该店铺浏览器的下载记录，不重复点击打印。

## 亚马逊优惠券与促销（Coupons & Manage Promotions）

优惠券与促销都在卖家后台 `sellercentral.amazon.<tld>`（不在广告后台）。详细参考见 `references/playbooks/amazon-ads/references/mechanics-coupons.md`。

- **直达入口**：
  - 促销管理总页：`/manage/promotions`（跨站点同表展示，用 **Store ⌄** 筛站点，不要靠切站点切表）
  - 创建单个优惠券：`/workflow/coupons/create`（4 步向导：1. 选站点与商品 → 2. 折扣/预算/时间 → 3. 更多详情 → 4. 审核确认）
  - **批量创建优惠券**：`/coupons/bulk-upload`
  - 其他促销：价格折扣 `/discounts/create` · Deal `/merchandising-new/create` · 批量 Deal `/promotion-central/manage-in-bulk/` · 买赠 BXGY `/promotion-central/bxgy/create`
- **第 1 步选站点与商品**：第 1 步 `Choose store` 不继承当前会话站点，必须显式选择目标站点后才会出现 ASIN/SKU 搜索框；商品行勾选框是左侧 `[role=checkbox]` div（非原生 input）。
- **`kat-*` 输入框避坑（非常关键）**：折扣金额、预算、开始日期、标题属于亚马逊 `kat-*` 组件，普通 `fill` / JS 赋值常出现界面显示了值但 React 判定为空、`Continue` 按钮一直灰掉的问题。**必须先点击输入框，再用 `browser_type(..., clear=false)` 真实逐字键入**（清空旧值可用 `browser_select_or_key` 发 `Control+a` + `Backspace`）；日期必须点开日历控件点击对应日期格子；单选框（满减/百分比、是否可叠加）可直接点击。若真实逐字键入仍无法激活 `Continue`，完成第 1 步后将剩余几项交由同事在紫鸟内直接填写。
- **规则与资格核对**：
  - 有库存不代表有资格建券（新品无评或账号受限时可能报 `No eligible ASINs found`）；多站点账号可检查其他站点资格。
  - 最长有效期 **30 天**（填 31 天会报错）；标题须新拟简短品名，禁止跨店铺照抄防重复标记。
  - **强制提交确认**：优惠券产生成本且需审核，**第 4 步点击提交前必须把站点、ASIN/SKU、折扣类型与力度、预算、起止日期、标题、受众列给同事确认**，未获明确同意绝不提交。

## 内置 15 套全平台实战参考手册（按需查阅）

本技能目录的 `references/playbooks/` 下已完整打包 15 套经过实战验证的跨境平台参考手册与辅助脚本。**执行对应专项业务前，先按需读取对应手册中的精确 URL、页面结构、批量表格字段、调优阈值与避坑规则**：

> **重要适配规则**：参考手册源于完整版 Vibe Seller，手册中的**业务规则、后台 URL、DOM 避坑、Excel/TSV 模板结构、调优阈值和辅助 Python 表格脚本**全部可直接沿用；但凡手册中提到旧版 `browser-harness` CLI 或 `vibe_seller_*` 命令名，**一律改用你当前已连接的本机 `ziniao` MCP 工具（`ziniao_*` / `browser_*`）执行！**

| 平台 | 业务场景 | 先读这里（相对本技能目录） | 核心宝藏内容 |
|---|---|---|---|
| **Amazon** | 广告分析 / 调优 / 建广告 / **优惠券与促销** | `references/playbooks/amazon-ads/PLAYBOOK.md` | SP/SB/SD 建广告与编辑（`references/mechanics-create.md` / `mechanics-edit.md`）、**优惠券与促销**（`references/mechanics-coupons.md`）、批量表处理（`references/bulk-operations.md` + `scripts/ads_bulk.py`）、漏斗诊断与出价调优阈值（`references/tuning-*.md`） |
| **Amazon** | FBA 入库建单 / 报价 / 取消 | `references/playbooks/amazon-fba-inbound/PLAYBOOK.md` | FBA 货件工作流细节与上方 Send to Amazon 批量流程配合使用 |
| **Amazon** | Listing 批量上架 / 父子变体 / 平表修复 | `references/playbooks/amazon-listing/PLAYBOOK.md` | 类目 Flat-File 模板下载/填表/校验/上传全流程（`references/` + `scripts/listing_bulk.py` / `listing_checks.py`） |
| **Amazon** | 定制分析 / 业务与广告报表导出 | `references/playbooks/amazon-reports/PLAYBOOK.md` | Custom Analytics（定制分析）、广告统一报表、财务与销售报表导出路径 |
| **Amazon** | 订单税务发票 PDF 自动生成 | `references/playbooks/amazon-invoice/PLAYBOOK.md` | 读取订单详情并用 `generate_invoice.py` 渲染合规 PDF 发票 |
| **Amazon** | 亚马逊公共机制 / 多站点切换 | `references/playbooks/amazon-shared/PLAYBOOK.md` | 全球站点域名对照表、账户切换与卖家后台通用规律 |
| **Noon** | Noon 广告管理与调优 | `references/playbooks/noon-ads/PLAYBOOK.md` | Auto/Manual/Brand 活动、否词、Vantage 分析与调优 |
| **Noon** | Noon 销售与财务报表导出 | `references/playbooks/noon-exports/PLAYBOOK.md` | 分国别销售表、多合约 Transaction View 导出 |
| **Noon** | Noon FBN 入仓（ASN / 条码） | `references/playbooks/noon-fbn/PLAYBOOK.md` | ASN 创建、状态枚举、库存导出与条码打印 |
| **Noon** | Noon Listing 批量/向导上架 | `references/playbooks/noon-listing/PLAYBOOK.md` | NIS 表格批量导入、3 步建品与编辑 |
| **Noon** | Noon 卖家中心公共机制 | `references/playbooks/noon-shared/PLAYBOOK.md` | 登录、URL 地图与目录读取 |
| **千牛/淘宝** | 万相台无界广告分析与计划操作 | `references/playbooks/qianniu-ads/PLAYBOOK.md` | `one.alimama.com` 广告分析与计划增删改 |
| **千牛/淘宝** | 商品 Excel 批量导出/上架/修改 | `references/playbooks/qianniu-listing/PLAYBOOK.md` | 商品管理 → 更多批量操作 → Excel 批量往返 |
| **千牛/淘宝** | 千牛公共登录与后台机制 | `references/playbooks/qianniu-shared/PLAYBOOK.md` | 千牛后台结构与验证处理 |
| **跨平台** | 亚马逊 & Noon 全店评分与评论采集 | `references/playbooks/review-collect/PLAYBOOK.md` | 全店商品评分与历史买家评论批量抓取 |

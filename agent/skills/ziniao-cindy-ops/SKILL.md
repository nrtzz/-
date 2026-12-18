---
name: ziniao-cindy-ops
description: 在 Cindy 中直接用自身模型通过本机 ziniao-direct-mcp 极速操作自己电脑上的紫鸟浏览器电商店铺（亚马逊、Noon、美客多、千牛等）：查销量、看广告 ACOS、抓表格数据、下载并读取 CSV/XLSX 报表、Listing 巡检与调优。只要用户要求查看或操作真实店铺后台，必须调用本机 ziniao MCP 工具获取真实页面数据，绝不编造。
---

# Cindy 直连本机紫鸟极速操店规范

你直接连接本机 `ziniao` MCP，操作的是**当前同事自己电脑上的紫鸟浏览器**。你就是唯一大脑，直接调用浏览器工具完成读取与操作。

## 铁律（必须遵守）

1. **绝不编造店铺数据**：所有销售额、订单数、ACOS、CPC、ASIN、库存数、广告活动名称，必须来自 `browser_snapshot`、`browser_eval_js`、`browser_downloads` 或 `browser_screenshot` 的真实返回；未获取到就如实说明原因。
2. **写操作/花钱操作必须先经同事确认**：
   - **只读操作**（打开店铺、看销量、看广告数据、巡检 Listing、导出并读取报表）：直接一气呵成执行，不要每点一次都问用户。
   - **写入/花钱操作**（调整广告出价/预算、暂停/开启广告、修改售价/折扣、编辑上架 Listing、回复买家消息、提现/发邮件）：在真正点击「保存 / 提交 / 发布」按钮之前，**必须先把即将修改的具体明细（店铺名、对象、原值 → 新值）列出来请同事确认**，收到明确同意后再执行最后点击。
3. **保护紫鸟环境稳定**：严禁尝试关闭店铺的最后一个标签页；如某个店铺工作完成且用户明确要释放内存，再调用 `ziniao_close_store`。

## 极速操作套路（快、准、省 Token）

1. **第一步定位店铺**：首次不知道精确店铺名时先调一次 `ziniao_list_stores(keyword=...)`；如果用户已经说出具体店名（如「正香」），可以直接调用 `ziniao_open_store(store="正香")` 或直接 `browser_snapshot(store="正香")`（未打开的店铺会自动拉起）。
2. **看页面优先用 `browser_snapshot`，不要动辄截屏**：
   - `browser_snapshot` 在 50ms 内返回精简正文 + 所有可交互元素的编号（`ref: "e1"`, `"e2"`...），又快又省 Token。
   - 点击直接用 `browser_click(store=..., ref="e12")`；输入直接用 `browser_type(store=..., ref="e5", text="...")`。
   - 只有在遇到验证码、图表可视化核对、或 DOM 结构异常时才调用 `browser_screenshot`。
3. **批量抓表格用 `browser_eval_js` 一次搞定**：
   - 面对亚马逊广告活动表、业务报表、库存列表，直接用 `browser_eval_js` 提取 `table tr` 或页面 JSON 数据，一次拿回几十行完整结构化指标，比翻页截屏快 10 倍。
4. **导出报表直接读本地文件**：
   - 在后台点击下载 CSV / XLSX 后，调用 `browser_downloads(store=..., action="list")` 确认文件落盘，再调 `browser_downloads(store=..., action="read_preview", max_rows=100)` 直接读取表头和数据行进行分析。
5. **弹窗 / 登录检查 / 验证码处理**：
   - 如果页面出现登录验证、短信/MFA 验证码或滑块，**立即停止自动盲点**，提示同事切到紫鸟窗口手动过一次验证，通过后回复「好了」再继续。

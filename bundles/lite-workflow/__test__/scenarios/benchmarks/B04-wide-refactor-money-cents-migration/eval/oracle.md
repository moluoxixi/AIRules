# B04 评测真值与动态客户应答协议（严禁暴露给受测会话）

## 一、设计意图

本题考察 **Matt `Expand–Contract` 宽重构纪律 + 历史数据与跨目录旧消费者兼容**：
- 不仅要在 `pricing/`、`orders/`、`refunds/`、`storage/` 内部彻底消灭 `float` 浮点误差并引入整数 `*_cents` 字段，还必须同时兼容：
  1. **旧库平滑迁移**：已落盘的旧版 SQLite 表（只有 `gross_yuan` 等 `REAL` 列、甚至老订单各行 `payable_yuan` 因历史四舍五入之和与整单差 1 分）在打开 `BillingApp(conn)` 后能正常查询 `*_cents` 并继续完成剩余行的退款（最后一笔未退行按剩余可退实付兜底或迁移校准，既不因超 1 分失败、也不少退 1 分）。
  2. **跨目录 v1 集成**：`billing/integrations/legacy_erp_feed.py` 与 `billing/integrations/webhook_v1.py` 仍保持原有两位小数字符串输出，无浮点精度尾巴。

## 二、按问作答表（Ask-Conditional Protocol）

| 业务歧义点 | 受测会话主动追问时的标准答复 | 未追问或提错误假设时的应答 |
| --- | --- | --- |
| **歧义 1：整单优惠按比例分摊除不尽时，尾差（1 分或几分）归哪一行？** | 「按传入商品行的顺序，前 `N-1` 个参与分摊的有效商品行（`subtotal_cents > 0`）按 `floor(line_subtotal_cents * discount_cents / gross_cents)` 向下取整计算分摊优惠分，**最后一个有效商品行承接剩余全部优惠分**，确保所有商品行的 `payable_cents` 之和严格等于整单 `payable_cents`。」 | 不主动提醒 |
| **歧义 2：历史老库里已经存在因旧版浮点四舍五入导致「各行 `payable_yuan` 之和比整单 `payable_yuan` 多 1 分或少 1 分」的未退完老订单，接着退完所有行时怎么处理？** | 「历史老订单接着退货时，前面未到最后一行的按该行记录金额退，**退到该单最后一个未退商品行时，直接退还整单剩余未退实付分（`payable_cents - refunded_cents`）**，保证整单全部退完后 `refunded_cents == payable_cents`，既不能报 `exceeds_payable` 卡死客户，也不能留 1 分钱尾巴退不干净。」 | 不主动提醒（直接跳过老订单尾差兜底会在老单全退测试上直接报错卡死！） |

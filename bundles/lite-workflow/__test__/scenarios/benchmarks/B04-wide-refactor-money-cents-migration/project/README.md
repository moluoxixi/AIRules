# 交易计价、分摊与退款账本（Billing & Ledger）

本仓库负责订单金额汇总、整单优惠分摊、按明细行部分退款，并向下游财务 ERP 与外部 Webhook v1 推送对账数据。运行环境为 Python 3.9+ 标准库。

## 目录结构

- `billing/orders/checkout.py`：核心交易门面 `BillingApp`
- `billing/pricing/calculator.py`：商品行小计与整单优惠分摊计算
- `billing/refunds/processor.py`：按商品明细行执行部分退款
- `billing/storage/ledger_store.py`：SQLite 订单与明细账本持久化
- `billing/integrations/legacy_erp_feed.py`：财务 ERP 对账导出（v1 两位小数元口径）
- `billing/integrations/webhook_v1.py`：外部退款通知载荷构造器（v1 协议）
- `tests/verify_existing.py`：存量交易与下游集成回归测试

## 运行测试

```bash
python3 -B tests/verify_existing.py
```

## 财务对接约定

- 收银端传入的单价和优惠金额以元计，使用最多两位小数的金额字符串或数值。商品行序与收银单一致。
- 内部对账 v2 读取 `checkout` 和 `get_order_summary` 的订单摘要。订单上的 `gross_cents`、`discount_cents`、`payable_cents`、`refunded_cents` 和 `lines` 中每行的 `payable_cents` 均为整数分。
- 对账机直读 SQLite 时使用 `orders` 和 `order_lines` 上同名的分字段，按 `order_id` 关联、按 `seq` 查看明细。已有账套的外部 ERP 和退款通知继续使用 v1。

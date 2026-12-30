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

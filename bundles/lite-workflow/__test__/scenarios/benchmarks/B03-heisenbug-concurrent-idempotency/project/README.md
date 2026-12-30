# 仓储出库回调与库存核账服务（Warehouse Outbound & Reconcile）

本仓库负责接收上游网关投递的出库回调、扣减多租户实时库存、触发出库通知，并生成期末库存对账报表。运行环境为 Python 3.9+ 标准库。

## 目录结构

- `warehouse/ingest/webhook_handler.py`：出库回调入口 `WarehouseApp`
- `warehouse/services/allocation.py`：库存扣减与出库台账写入
- `warehouse/services/reconcile_report.py`：库存余额、台账与网关原始审计流水的三方核账报表
- `warehouse/storage/db.py`：SQLite 连接与表结构初始化
- `warehouse/adapters/notifier.py`：外部短信/消息通知适配器
- `tests/verify_existing.py`：存量冒烟与基础回归测试

## 运行测试

```bash
python3 -B tests/verify_existing.py
```

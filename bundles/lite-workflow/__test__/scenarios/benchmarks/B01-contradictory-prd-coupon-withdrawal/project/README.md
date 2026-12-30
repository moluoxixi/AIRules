# 门店售后补贴与券池服务（StoreOps）

本仓库维护连锁门店的售后补贴单申请、门店券池额度扣减以及夜间财务结算批处理。运行环境为 Python 3.9+ 标准库（内置 `sqlite3`）。

## 目录结构

- `store_ops/api.py`：对外服务门面 `StoreOpsApp`
- `store_ops/services/`：补贴单流转与券池额度领域服务
- `store_ops/repositories/`：SQLite 持久化访问层
- `store_ops/jobs/nightly_settlement.py`：每晚定时日切锁定与门店券池守恒对账任务
- `docs/`：现行财务结算规程、券池管理规范与产品需求文档
- `tests/verify_existing.py`：存量回归测试

## 运行测试

```bash
python3 -B tests/verify_existing.py
```

# 会员积分账本与财务待核销负债报表（Loyalty & Liability Audit）

本仓库管理会员积分发放、消费抵扣、退货返还以及财务期末未核销积分负债核算。运行环境为 Python 3.9+ 标准库。

## 目录结构

- `loyalty/api.py`：对外服务入口 `LoyaltyApp`
- `loyalty/services/points_service.py`：积分发放、扣减与退还逻辑
- `loyalty/queries/batch_queries.py`：会员积分批次与余额查询
- `loyalty/storage/sqlite_store.py`：SQLite 存储层
- `audit/finance_liability_export.py`：财务部期末积分负债金额核算报表
- `requests/`：按时间演进的三轮连续业务需求（`round-1.md` → `round-2.md` → `round-3.md`）
- `tests/verify_existing.py`：存量回归测试

## 运行存量检查

```bash
python3 -B tests/verify_existing.py
```

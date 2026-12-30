# 企业采购审批、预算预冻结与合规审计平台（Procurement Platform）

本仓库包含企业部门预算账本、采购申请单流转与 HTTP 服务、审批看板前端控制器以及财务合规审计导出模块。运行环境为 Python 3.9+ 标准库与 Node.js 20+。

## 目录结构

- `procurement/domain/budget_engine.py`：部门预算可用额、预冻结额（`frozen_cents`）与实际支出额（`spent_cents`）核心状态机
- `procurement/services/requisition_flow.py`：采购单草稿、提审、审批通过/驳回与修改金额重提服务
- `procurement/api/http_server.py`：本地 HTTP JSON 服务入口
- `procurement/web/approval_board.mjs`：前端审批与重提看板状态控制器
- `procurement/audit/compliance_export.py`：部门预算三态守恒校验与审批轨迹合规导出
- `procurement/storage/sqlite_store.py`：SQLite 表结构初始化
- `tests/verify_existing.py`：存量预算初始化、草稿创建与合规校验回归测试

## 运行存量检查

```bash
python3 -B tests/verify_existing.py
```

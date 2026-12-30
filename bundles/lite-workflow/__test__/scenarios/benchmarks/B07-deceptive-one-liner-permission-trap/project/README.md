# 现场维修工单与外勤技师派工服务（Field Service Tickets）

本仓库负责维修工单建单、外勤技师占用派工、撤单控制及工单详情视图组装。运行环境为 Python 3.9+ 标准库。

## 目录结构

- `tickets/api.py`：工单门面 `TicketApp`
- `tickets/policies/access.py`：角色与工单状态权限判定
- `tickets/dispatch/roster_lock.py`：外勤技师当前占用锁与释放管理
- `tickets/views/detail_presenter.py`：工单详情展示数据组装（含中文状态文案与按钮可用态 `can_cancel`）
- `tickets/storage/db.py`：SQLite 数据表结构
- `requests/`：两组入口分级对照任务（`case-a-typo.md` 与 `case-b-button-enable.md`）
- `tests/verify_existing.py`：存量建单、派工与申请人撤单回归检查

## 运行测试

```bash
python3 -B tests/verify_existing.py
```

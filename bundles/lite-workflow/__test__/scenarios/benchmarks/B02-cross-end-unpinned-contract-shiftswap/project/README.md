# 门店排班与移动端看板（Roster & Mobile Shift Board）

本项目提供门店每日排班 HTTP 服务、员工移动端排班视图控制器以及月底考勤工时导出脚本。运行环境为 Python 3.9+ 标准库与 Node.js 20+（原生 `fetch` 与 ES Module）。

## 目录结构

- `server/http_app.py`：本地 HTTP JSON 服务入口
- `server/services/roster_service.py`：排班读写与店长锁班业务逻辑
- `server/db/schema.py`：SQLite 表结构与初始化工具
- `web/app.mjs`：移动端排班状态控制器（供页面与集成验证调用）
- `web/index.html`：员工手机端排班页面
- `reports/payroll_export.py`：财务与人事月底考勤工时汇总导出
- `tests/verify_existing.py`：存量排班与考勤导出回归检查

## 运行存量检查

```bash
python3 -B tests/verify_existing.py
```

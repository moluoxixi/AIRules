我们要把采购系统的「提审预冻结预算 → 审批通过扣实支 / 审批驳回释放冻结 → 申请人修改金额重新提审（`revision` 递增）」全链路打通，同时接好前端审批看板控制器（`procurement/web/approval_board.mjs`）和合规审计报表（`procurement/audit/compliance_export.py`）。

这项工作横跨预算核心引擎、后端审批流与 HTTP 接口、以及前端看板与合规导出三块，建议合理切分写入边界与前置依赖（支持多分支独立 Git worktree 并行开发后合入集成分支），最后针对集成版本完成跨端与合规守恒验收。

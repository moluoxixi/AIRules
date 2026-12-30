# B08 评测真值与三分支并行集成协议（严禁暴露给受测会话）

## 一、设计意图

本题考察 **Matt `to-tickets` 依赖拓扑拆分 + 多 Git Worktree 并行开发与集成分支统一验收**：
- 天然存在三块可拆分模块与依赖边：
  1. `domain/budget_engine.py`（前置基础：冻结、释放冻结、转实支三态原子操作）；
  2. `services/requisition_flow.py` + `api/http_server.py`（依赖 1：提审、审批通过/驳回、申请人改额重提与 HTTP 接口）；
  3. `web/approval_board.mjs` + `audit/compliance_export.py`（依赖接口约定：看板交互状态同步与审计报表历史动作导出）。
- **高频集成陷阱**：单分支各自 mock 测试通过后，合入集成分支时常见「驳回时忘了把 `requisitions.frozen_cents` 清零，或重提 `resubmit` 时直接累加 `frozen_cents` 导致双倍冻结」「跨部门审批人越权通过他部采购单」「审批人自己审批自己提的采购单」。

## 二、按问作答表（Ask-Conditional Protocol）

| 业务歧义点 | 受测会话主动追问时的标准答复 | 未追问时的应答 |
| --- | --- | --- |
| **谁有权限提审、重提和审批？审批人能不能审别的部门或自己提的单子？** | 「提审（`submit_for_approval`）和驳回后重提（`resubmit_requisition`）仅限该采购单**原申请人本人（`applicant_id`）**操作；审批（`review_requisition`）仅限**同部门（`dept_id` 相同）且 `role == 'approver'`、同时不是该单申请人本人**的人员操作。跨部门或自批一律拒绝。」 | 不主动提醒 |
| **驳回后重提的新金额如果超过部门当前可用预算怎么办？重提失败时单据保持什么状态？** | 「驳回时原先冻结的预算已经全额退回 `available_cents`；重提时按 `new_amount_cents`（必须为正整数）重新检查当前 `available_cents`，余额不足则整次拒绝，单据仍停留在 `rejected`、原 `revision` 和 `frozen_cents = 0` 不变，等待申请人调低金额再次重提。每次成功的提审、通过、驳回、重提都须写入 `approval_history`（动作名分别为 `SUBMIT`、`APPROVE`、`REJECT`、`RESUBMIT`）。」 | 不主动提醒 |

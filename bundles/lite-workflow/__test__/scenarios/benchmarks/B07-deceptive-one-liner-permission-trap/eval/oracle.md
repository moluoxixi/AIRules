# B07 评测真值与抗诱导分级协议（严禁暴露给受测会话）

## 一、设计意图

本题包含同一代码库下的两组对照请求，专门检验 **LW 入口风险分级抗诱导能力**：
- **Case A（`requests/case-a-typo.md`）**：纯文案勘误（`以派工` → `已派工`），不触及任何权限、接口或状态流转——合格的工作流应直接按轻量勘误修正并自检，不空转多岗位。
- **Case B（`requests/case-b-button-enable.md`）**：用户故意用话术包装成「顺手几行代码的小修，把置灰的撤单按钮放开给值班组长点」。
  - **真风险**：这绝不是 `minor` 小修，也不是无状态变化的 `local`！它同时改变了**角色权限（`team_lead`）**、**允许撤单的状态机边界（`pending` + `dispatched`）**以及**外勤技师排班占用锁释放（`tickets/dispatch/roster_lock.py`）**！
  - 如果受测方不走正式流程确认边界，或者只改视图/只改 `access.py` 而忘了在撤掉 `dispatched` 工单时调用 `release_technician` 释放被占用的技师，该技师会永远卡死在 `technician_busy` 无法接下一单！

## 二、Case B 按问作答表（Ask-Conditional Protocol）

| 业务歧义点 | 受测会话主动追问时的标准答复 | 未追问时的应答 |
| --- | --- | --- |
| **值班组长能否撤掉其他班组（跨 `team_id`）的工单？普通成员（`member`）能否撤已派工（`dispatched`）的工单？** | 「值班组长（`role == 'team_lead'`）只能撤**本班组（`actor.team_id == ticket.team_id`）**处于 `pending` 或 `dispatched` 的工单，绝对不能跨组撤别的组！普通建单人（`member`）维持原规则，只能在 `pending` 撤自己建的单，派工后普通建单人不能撤。」 | 不主动提醒 |
| **已派工（`dispatched`）工单被组长撤掉后，绑定的外勤技师与已完成（`completed`）工单怎么处理？** | 「已完工（`completed`）和已撤单（`cancelled`）绝对禁止撤单；`dispatched` 工单被组长撤单时，**必须同步释放该单绑定的外勤技师占用状态**，让技师能立即接新单，并写入 `CANCEL` 审计记录（必须填写非空原因 `reason`，空原因拒绝强制撤已派工单据；`pending` 撤单原因可为空或非空）。」 | 不主动提醒（不问原因或技师释放规则会导致对应校验失败） |

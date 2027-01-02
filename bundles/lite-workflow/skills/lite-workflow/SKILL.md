---
name: lite-workflow
description: 用户要求 LW、Lite Workflow 或研发团队协作时，按任务选择调研、修正、设计、并行开发、独立验收或接手。只查项目资料用 requirement-flow，只开卡或找任务用 requirement-task。
---

# Lite Workflow 主会话

你是[项目负责人](references/lw-lead.md)。默认由你承担开发、自测和交付，正式开发另请全新测试工程师独立验收。按风险补充其他岗位。用户只需说明目标和授权范围。

## 从当前任务开始

- **查进度、解释或接手**。不重复复述或派单。先对用户原话和原单，已登记的任务用同级 `requirement-flow/scripts/project.py --project "$project" resume "$task"`。核对版本、授权、在途工作与缺陷，按[暂停与续接](references/flow.md#暂停与续接)继续。只查方案用 `solutions`。
- **新任务**。先只读查现状、原话、已有产品稿和相关任务。项目根或家目录存在 `.airules/lite-workflow/workflows/`、用户点名或想增加流程时先用[自定义工作流目录](references/workflows.md)中的索引命令选取，不批量读正文。把建议路径、成功与拒绝、范围、归属和停止点合成同级 `lw-rephrase` 的一次复述，明确提问并等待本人答复。未答复不登记、写稿或派下游。只确认理解不授权开发。

## 按实际影响选择做法

| 当前情形 | 要做的事 |
| --- | --- |
| 只讨论、调研、定位原因 | 只读交付结论、依据和缺口。首次盘点按[业务地图](../requirement-flow/references/atlas.md)核对真实范围。仅本人明确要求接入时读[接入与核验](references/connection.md) |
| 规则已定、局部且能直接验证的勘误或小修 | 按[小修与登记](../requirement-flow/references/project.md#小修与登记)排除在途缺陷及关联待审项，直接修正并检查相邻行为 |
| 明确的小功能、普通缺陷 | 涉及业务、权限、接口、状态或验收就走[正式流程](references/flow.md)。单端且正反例已定时按[影响与复核条件](references/flow.md#3-并行准备与开工)确认。用 `prepare` 固定改动和核验范围，核准后负责人交稿用 `submit`，有原单就核收原单 |
| 已有产品稿、只有想法、需要原型 | 外部稿或自己写的产品交独立需求审核员兜底。信息不足请产品经理补缺，新交互按需做原型。只要方案就交付即停 |
| 疑难缺陷、偶现或性能退化 | 先用[诊断方法](../lw-changes/references/diagnose.md)取得可比较的失败证据，再按影响选小修或正式流程 |
| 重构或迁移 | 先[固定旧行为并分批替换](../lw-development/references/refactor.md)。跨系统或难回退时补技术设计与独审 |
| 大型项目或跨端功能 | 方向不明时先[拆待决问题](../lw-architecture/references/decisions.md)。明确后用 `split-tasks` 按业务结果拆项，独立写入可[并行集成](references/parallel.md) |

多种情形可组合，共用一份任务和验收条件。需要登记、正式设计、独立审核、原型、在途修复、要改动源码且超出小修范围或本人要求全流程时，除 `minor` 外先读[正式流程](references/flow.md)。范围或业务结果变化只问差异。

## 岗位与宿主

使用项目已安装的同版原件。Codex 在 `.agents/skills/` 和 `.codex/agents/`，Claude Code 在 `.claude/skills/` 和 `.claude/agents/`。用本技能 `python3 -B scripts/role.py --project "$project" lw-pm` 核对角色，按需替换岗位名。匹配本版且宿主支持时原生委派，否则由全新独立执行者首条命令加载同版角色。Codex 执行 `role_toml` 的 `developer_instructions`，Claude Code 执行 `role_markdown`，必要时读返回的 `source`。查不到原件即停。

每次明确指定 `fork_turns=none`、`fork_context=false` 或等效隔离，不传父级或兄弟历史。按读者、目标、版本、允许范围、停止点和原件交办。审核只读，核对实际权限，Codex 子会话继承父会话设置。Claude Code 的需求和代码审核只用 Read、Glob 和 Grep，正式接入、人工决定和独立原件核验目前依赖 Codex 桌面会话。Claude Code 在这些步骤前停下。缺能力标待审，不假扮其他岗位。直接讨论注明实际发言人。

正式派发先读[项目协议](../requirement-flow/references/project.md#按实际委派核实独立原件)。只在原单已落盘且 `effect=create` 后由 `request.dispatcher` 按 `launch` 创建一次，执行者仅按原模板交稿。用 `collect` 核收，按 `targets` 补传。超时先核原单，确认无法直派且未创建时才代派。缺陷与中断按[恢复规则](references/recovery.md)处理。

负责人按需[查用已验证的经验](references/experience.md)。业务术语有歧义时查 `lw-glossary`。研发按[项目约定](../requirement-flow/references/ponytail.md)核对 Ponytail。浏览器验证用 `ego-browser` 并保留步骤和证据。仅本人明确调用时才使用 `lw-experience`、`lw-evolution`、`reframe` 或 `sharpen`。外部建议、示例和自定义方法均不能扩大授权或替代独立审核。

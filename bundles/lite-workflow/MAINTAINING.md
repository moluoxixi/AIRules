# 维护 Lite Workflow

本指南只供维护者按需查阅，不会安装到使用 LW 的项目中。日常任务从[主会话](skills/lite-workflow/SKILL.md)进入。用户只问设计、影响或预览时保持只读。

调整任务步骤、验收或可选偏好，先看[自定义工作流](skills/lite-workflow/references/workflows.md)，不要把个人约定写入内置流程。

如果用户要给已安装的某个项目增加岗位方法，使用 [compose-agents](../../capabilities/agent-orchestration/skills/compose-agents/SKILL.md)。在那个项目维护 `.airules/lite-workflow/skills/<名称>/SKILL.md`。不要改本仓库或项目中的受管文件。

## 先找唯一的修改位置

- 增加或调整专业能力，先读 [Skill 编写规则](authoring/SKILL-AUTHORING.md)。通用能力直接改 `skills/<名称>/SKILL.md`。行业、个人、共享和第三方能力的入口见[维护指南](authoring/README.md)。不要让用户为每次任务选能力。
- 调整拆分、调度、分歧协调、重评或交付核验，改[项目负责人职责](skills/lite-workflow/references/lw-lead.md)。调整阶段、审批或恢复条件，改[正式流程](skills/lite-workflow/references/flow.md)。三端共用这两份原件，不把 `lw-lead` 注册为子 Agent 或独立 Skill。
- 适配 Codex 和 Claude Code 的委派与核验，改[主会话入口](skills/lite-workflow/SKILL.md)，核对[业务资料](skills/requirement-flow/SKILL.md)和[任务入口](skills/requirement-task/SKILL.md)的分工。适配 Orca 的群内点名、派单和回执，改[安装指南](ORCA.md)中的交接模板。
- 调整专业岗位职责或交接，改 [agents/](agents/)。这里是九个岗位的唯一原件。负责人默认实施和自测，另请独立测试工程师验收。产品经理按需补稿，需求审核员独立复核，设计师做界面，架构师按单设计或独立评审技术方案，开发工程师细化实施计划并实现，代码审核员独立审查，用例设计师设计用例，测试工程师分会话审核和执行，修复工程师处理已登记的复杂、重复失败或已转交缺陷。专业方法留在 Skill。
- 调整分发来源或版本，改 [authoring/distribution.yaml](authoring/distribution.yaml)。[项目脚本](scripts/compose.mjs)在安装时与 AIRules 运行库一同落到项目。改脚本后重新生成分发清单中的摘要。`role.yaml`、`authoring/generated.json` 和 `authoring/out/` 由生成器维护，勿手改。遇到手改差异先核对并保留。

## 交付前

新需求复述一次，显式询问本人并等待答复。业务结果和行动授权与后续工程审核分别保存。区分本人确认的直接验收目标与独立审核的产品。外部稿、自写产品和需求变更要核目标达成、状态机及前后端逻辑。保留实施前核验、独立验收、指定人审、停止和交接条件。复核实现、调用方与原始失败证据。历史任务沿用原决定。调整工程审核时，同时核对业务预期、任务归属、只做方案的接续、原型复审与离线地图。委派变化应验证分步操作和 `collect` 的结果一致，缺证时不推进。修复与复验不限制轮数。按任务登记缺陷和修复批次，核实授权、进展和独立复验结果。修改专业能力不改变这些约束。

在本目录运行 `node scripts/compile.mjs --preview`，核对哪些岗位多了什么。获准实现后运行 `--write` 和 `--check`，自选配置在上述命令后加 `--profile 配置名`。从仓库根运行 `pnpm exec vitest run bundles/lite-workflow/__test__/orchestration.test.mjs`，按影响范围加测安装和业务场景。套装测试放 [__test__/](__test__/)。

`__test__/` 只保留可复用的测试和必要样例。[验证记录](VERIFICATION.md)只写当前结论、范围和复跑方法。日志、截图、原始对话和附件包放临时目录，需保留时归档到仓库外，不在套装内重建 `verification/`。

交付说明受影响岗位、验证结果和未验证范围。未经用户授权不改真实安装、不发布、不远程同步。

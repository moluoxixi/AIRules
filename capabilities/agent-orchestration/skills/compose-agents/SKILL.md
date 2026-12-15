---
name: compose-agents
description: 用户要给当前项目新增或调整专业 Skill、按行业或成员配置能力，或修改指定 Agent 的触发条件时使用。日常业务执行跳过。
---

# 维护项目的 Agent 编排

只处理用户选定的项目与套装。用户询问设计或只要预览时保持只读。用户已要求实现时，代为编写、预览、应用和验证。日常运行无需执行这些命令。

1. 在项目根查找 `.airules/<套装>.runtime/compose.mjs`。先运行 `node .airules/<套装>.runtime/compose.mjs --preview`。从 `source`、`field` 和 `availableAgents` 核对修改位置、头部字段和岗位名。多个套装时按目标岗位定位。如果预览已有其他待应用改动，先核对范围。缺工具时核对安装版本。不要改受管的 `.runtime`、安装清单、宿主 Agent 或已投影的 Skill。
2. 先查 `.airules/<套装>/skills/`、已启用的行业与个人方法，优先改原件。新方法只需 `.airules/<套装>/skills/<名称>/SKILL.md`。名称与目录同名，以小写字母开头，使用小写字母、数字和短横线，最多 64 个字符。不要与内置 Skill、命令或项目其他技能重名。
3. 在同一份文件里写条件和方法。下面以 Lite Workflow 为例。其他套装用其 `field` 与岗位名。

```markdown
---
name: warehouse-handover
description: 仓管人员换班交接和盘点差异处理。
x-lw:
  version: 1
  triggers:
    - agent: lw-pm
      when: 编写仓库换班交接说明时
    - agent: lw-test-designer
      when: 设计仓库交接差异用例时
---

交接双方以当班盘点和在途单据为准。缺盘点时间先标明待确认。产品稿列出交接时间、责任人和未结单据。用例覆盖跨班次在途单据，检查只入账一次。普通排班不适用。
```

每个岗位最多一个 2 至 64 字的单行条件。方法、事实依据、例外和交付物写正文。可在本技能下放 `references/`、`assets/`、`scripts/`。不添加审批、派发和写入权限。个人代号只控制方法选择，正文会分发给同项目成员。

4. 仅在需要选择时使用 `.airules/<套装>/profile.yaml`，例如下方配置。行业方法放在同级 `industries/retail/<名称>/SKILL.md`，个人方法放在 `personal/writer/<名称>/SKILL.md`。未选目录不参与。个人方法仅为分配给该代号的岗位生效。

```yaml
version: 1
industries: [retail]
personal:
  lw-pm: writer
```

5. 在项目根运行 `node .airules/<套装>.runtime/compose.mjs --preview`。检查变动岗位、条件、资源与删除项。只改正文时岗位不应发生变化。出现同名、重复条件、无效路径、受管文件手改等冲突时保留现场，指出具体文件。获准实现后用同一路径依次运行 `--write`、`--check`。仅更新已安装的平台。用一个应命中和一个不应命中的情境核对结果。区分规则已写入和模型确实调用。
6. 撤销时恢复自己的源文件或取消选择，再预览、应用和校验。卸载和重装保留自定义源。不要清空用户目录。

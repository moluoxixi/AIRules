# Skills Organization

共享 skills 的源码统一放在 `capabilities/<能力>/skills/`，套装专属 skills 放在 `bundles/<role>/skills/`。完整能力目录、供应商声明与 MCP 清单格式见 [capabilities/README.md](capabilities/README.md)。

```text
capabilities/common/skills/
├── create-skill/
└── spec-organization/

capabilities/hindsight/skills/
└── hindsight-deployment/

bundles/<role>/skills/
└── init-project/
```

每个 skill 的 `SKILL.md` 使用 YAML 头，包含 `name` 和 `description`。按需添加 `scripts/`、`references/`、`assets/` 等资源。新建或修订 skill 时使用 [create-skill](capabilities/common/skills/create-skill/SKILL.md) 指南。

参与 [Lite Workflow 编排](bundles/lite-workflow/authoring/README.md)的自研专业能力和共享能力直接在同一头部写 `x-lw.triggers`。共享能力按套装已选择的来源发现，无需复制到套装。未参与编排的共享能力保留原头部。安装器只在自研分发副本移除编排字段，第三方的编排关系由 LW 另行维护。

维护已安装项目时使用 [compose-agents](capabilities/agent-orchestration/skills/compose-agents/SKILL.md)。项目自定义源在 `.airules/<套装>/skills/`。AIRules 执行[套装声明的必需脚本](capabilities/agent-orchestration/README.md)，把可复用脚本放在 `.airules/<套装>.runtime/`，按已安装宿主生成岗位和技能。不要直接编辑宿主里的受管副本。

套装在 `role.yaml` 中选择能力。共享 skill 的 `namespace` 投影由对应能力的 `capability.yaml` 声明，递归发现包含 `SKILL.md` 的目录；已有投影会自动包含新增 skill。第三方 skills 通过能力声明中的固定上游 commit 远程同步，套装无需重复维护供应商配置。

安装后的 skill 按名称展平到 `vendor/skills/<skill>/`，再投影到用户的 `~/.agents/skills/` 和宿主目录。共享源码来自 AIRules 的远程 checkout，保持与套装资产相同的远程分发机制。

共享资产的修改需兼顾所有选择该能力的套装。公共投影测试放在 `scripts/lib/__test__/`，套装专属测试放在 `bundles/<role>/__test__/`。

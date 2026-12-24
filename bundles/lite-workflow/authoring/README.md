# 给九个岗位增加专业能力

日常使用只需说清要做什么、给谁用、做到哪一步。比如“总部改了提前预约时限，门店可以单独设，旧预约继续沿用原值。请算出各店应该显示什么”。产品经理会根据任务选择适用方法。只让它写店员操作说明时，就按指定读者交稿。用户不用选择业务型、平台型、To B 或 To C，也无需记住 Skill 名。

## 给已安装的项目扩展能力

对 AI 说「用 `compose-agents` 把仓库换班交接方法加进当前项目。产品经理编写交接说明时用，用例设计师检查盘点差异时也用。完成后告诉我更新了哪些岗位」。项目内的[维护 Skill](../../../capabilities/agent-orchestration/skills/compose-agents/SKILL.md)附带完整样例。已有方法优先改原件。项目自定义可以增删自己的方法。跟内置技能同名时会停止并指出冲突。

| 相对目标项目的路径 | 用法 |
| --- | --- |
| `.airules/lite-workflow/skills/<名称>/SKILL.md` | 直接生效的项目方法。写一个 YAML 头和专业正文，按下方命令应用 |
| `.airules/lite-workflow/industries/<行业>/<名称>/SKILL.md` | 可选行业方法。可参考[零售促销](industries/retail/retail-promotion/SKILL.md) |
| `.airules/lite-workflow/personal/<代号>/<名称>/SKILL.md` | 可选个人方法。按岗位选择，见[一线说明](personal/example-writer/operator-guide/SKILL.md) |
| `.airules/lite-workflow/profile.yaml` | 仅选择行业和个人时需要。格式同[配置示例](profiles/example.yaml)，只选项目里实际放入的目录 |

AI 在项目根执行以下命令。预览不落盘。应用会同时更新已装的宿主和安装清单。只需本机的 Node.js，运行库随套装安装，不拉代码、不下载依赖。日常派单不执行编排脚本。

```bash
node .airules/lite-workflow.runtime/compose.mjs --preview
node .airules/lite-workflow.runtime/compose.mjs --write
node .airules/lite-workflow.runtime/compose.mjs --check
```

检查输出中的 `agents`、`changed`、`deleted`。例如只改正文，`agents` 应为空。希望撤销时恢复或移走自定义原件，再执行以上步骤。重新安装自动应用项目自定义。卸载移除受管脚本和投影，保留用户的自定义目录。不要手改 `.airules/lite-workflow.runtime/`、`.airules/lite-workflow.json` 或投影的角色和技能。若校验指出手改，保留改动并核对差异。

## 维护 AIRules 分发源

| 相对此目录的路径 | 维护内容 |
| --- | --- |
| [../skills/](../skills/) | 默认通用能力的唯一源码。`lite-workflow`、`requirement-flow`、`requirement-task` 是三个流程入口，只用基础头 |
| [负责人职责](../skills/lite-workflow/references/lw-lead.md) · [正式流程](../skills/lite-workflow/references/flow.md) | 三端共用，随 `lite-workflow` 入口分发。无需配置 `x-lw` 或新增岗位 |
| [industries/](industries/) | 一个行业一个目录，可组合 |
| [personal/](personal/) | 一个代号一个目录，按岗位分配方法 |
| [profiles/](profiles/) | 项目选择的行业与各岗位使用的个人方法 |
| [共享能力](../../../capabilities/workflow-tools/skills/) | 仓库自研的共享 Skill 在原件里写可选的 `x-lw`。例见[架构审核](../../../capabilities/workflow-tools/skills/review-architecture/SKILL.md) |
| [external/](external/) | 仅第三方的 `grilling`、`tdd` 和 `codebase-design` 用同名目录下的 `lw.yaml`，保留固定上游原件 |
| [../agents/](../agents/) | 九个岗位的唯一原件。只维护职责、权限、停止和交接。新增能力通常无需改岗位 |
| [../scripts/compose.mjs](../scripts/compose.mjs) | LW 必需脚本。安装时检查选定的技能和外部绑定，安装后从项目内调用 |
| [distribution.yaml](distribution.yaml) | 固定依赖、已选择的共享能力、流程入口和分发版本 |
| [schemas/](schemas/) | [触发字段](schemas/triggers.schema.json)与[配置](schemas/profile.schema.json)的校验标准 |

`../role.yaml`、`generated.json` 与 `out/` 由工具管理。仓库预览只在内存中组合岗位。默认构建补齐缺少的调用策略，记录分发来源和必需脚本摘要。自选配置导出独立的安装输入，保留选中规则的 YAML。安装阶段读取 YAML，组装各宿主的岗位文件，再向宿主分发去掉 `x-lw` 的技能副本。每个条件在岗位中只占一行。其他套装复用共享方法时不会继承 LW 岗位规则。

## 默认会用哪些方法

| 遇到的任务 | 直接查看源文件 |
| --- | --- |
| 问题调研、竞品、优先级、业务目标 | [产品分析](../skills/lw-product/SKILL.md) |
| 多角色交接、共用配置、组织范围 | [业务流程](../skills/lw-business-process/SKILL.md) · [平台设计](../skills/lw-platform-design/SKILL.md) · [权限矩阵](../skills/lw-permissions/SKILL.md) |
| 逻辑、报表口径、PRD 和操作指南 | [规则推演](../skills/lw-rules/SKILL.md) · [指标验算](../skills/lw-metrics/SKILL.md) · [按读者写作](../skills/lw-writing/SKILL.md) |
| 需求找漏、独立反例和常见边界 | [需求审核](../skills/lw-requirements-review/SKILL.md) · [跨岗位场景](../skills/lw-scenarios/SKILL.md) |
| 用户流失、恢复、界面、表单、图表 | [用户旅程](../skills/lw-user-journey/SKILL.md) · [界面设计与核查](../skills/ui-review/SKILL.md) |
| 方案、接口、模型、并发与重试 | [开发与联调](../skills/lw-development/SKILL.md) · [数据一致性](../skills/lw-data-consistency/SKILL.md) |
| 代码审核、兼容性和性能 | [分阶段审核](../skills/lw-code-review/SKILL.md) · [前端](../skills/frontend-review/SKILL.md) · [后端](../skills/backend-review/SKILL.md) |
| 用例设计、独立审核、实测、修复 | [用例方法](../skills/lw-test-cases/SKILL.md) · [测试执行](../skills/lw-test-execution/SKILL.md) · [定位与改动验证](../skills/lw-changes/SKILL.md) |

## 让 AI 新增能力

> 请按[维护规则](SKILL-AUTHORING.md)先检查已有方法。如需要新增，在选定范围维护一份带头部的 SKILL.md。每个相关岗位各写一个可辨认的任务条件。正文写适用边界、各岗位的方法、最小反例、材料不足时的处理和可核对的结果。准备正例、反例、缺资料与组合请求。预览、生成并验证岗位变化，不手改生成文件，不安装到真实项目或发布。

用[零售促销](industries/retail/retail-promotion/SKILL.md)举例。文件放在 `<技能名>/SKILL.md`，文件夹名与 `name` 一致。启用零售时，这份 Skill 仅给产品经理、需求审核员和用例设计师各加一行。会员与库存是另外两份 Skill。修改正文不改变岗位提示。

```yaml
---
name: retail-promotion
description: 零售促销活动设计、规则复核与用例推演。
x-lw:
  version: 1
  triggers:
    - agent: lw-pm
      when: 设计或验算零售促销、满减和优惠叠加时
    - agent: lw-pm-review
      when: 审核零售促销活动规则时
    - agent: lw-test-designer
      when: 设计零售促销测试用例时
---
```

- 标识使用小写英文字母开头，可接数字，用短横线分词。条件为 2 至 64 字符的单行短语，写一个可辨认的任务情境。省略末尾的「时」会自动补齐。
- 同一 Skill 的同一岗位只保留一个条件。相似情况合并表达。两个 Skill 在同一岗位给出相同条件会停止生成，需说明各自适用的区别。不同条件可以同时命中，例外与优先顺序写进 Skill 正文。
- 需要时在技能下放 `references/`、`assets/` 或 `scripts/`。其中的内容会随同安装，避免放入个人数据和临时文件。新增专业技能自动关闭宿主隐式调用。LW 岗位按条件显式读取项目内的 `SKILL.md`。原有 `reframe`、`sharpen`、`lw-evolution`、`lw-experience` 等手动入口不加入岗位。
- 专业方法不产生写入、派发或开工许可。需要用户作决定仍走原有流程。独立审核从原件出发，不继承作者判断。

## 按人、按行业选择

默认配置只用通用能力。以下是可直接预览的组合。每个行业有独立目录，按真实业务需要选择。单凭出现行业关键词不会使未安装的 Skill 进入项目。

| 配置 | 启用的附加能力 |
| --- | --- |
| [retail](profiles/retail.yaml) | [促销](industries/retail/retail-promotion/SKILL.md)、[库存与商品规格](industries/retail/retail-stock/SKILL.md)、[会员与积分](industries/retail/retail-membership/SKILL.md) |
| [ecommerce](profiles/ecommerce.yaml) | [购物车、订单、履约和售后](industries/ecommerce/ecommerce-fulfillment/SKILL.md) |
| [enterprise](profiles/enterprise.yaml) | [企业审批、会签和撤回](industries/enterprise/enterprise-approval/SKILL.md)，组织权限沿用通用能力 |
| [appointment](profiles/appointment.yaml) | [排班、容量、取消与改期](industries/appointment/appointment-capacity/SKILL.md) |
| [example](profiles/example.yaml) | 零售与产品经理个人的[一线说明](personal/example-writer/operator-guide/SKILL.md)、[决策摘要](personal/example-writer/decision-brief/SKILL.md) |
| [store-team](profiles/store-team.yaml) | 零售、电商和预约。产品经理用[逻辑反例](personal/example-analyst/rule-audit/SKILL.md)与[报表对账](personal/example-analyst/metric-reconcile/SKILL.md)，需求审核员用写作方法，设计师用[交互文案](personal/example-designer/interaction-copy/SKILL.md) |

例如 `example.yaml` 的全部内容如下。

```yaml
version: 1
industries: [retail]
personal:
  lw-pm: example-writer
```

即使[这位作者的方法](personal/example-writer/operator-guide/SKILL.md)还写了需求审核规则，未分配给这位作者的审核岗位也不会增加对应指令。换人时修改配置，保留岗位和流程。要使用自己的版本，按示例创建 `profiles/local-team.yaml` 及 `personal/<代号>/<技能名>/SKILL.md`。个人代号与文件夹名一致。除演示目录外，个人源文件、`local-*.yaml` 和自选配置的 `out/` 输出由本地 Git 忽略。

**个人配置控制岗位选用的方法，不提供文件访问隔离。** 选中技能的正文会随项目安装，同项目成员可以读到。只写可共享的方法，勿写姓名、客户资料或凭证。给不同使用者安装不同组合时用各自项目副本。

## 预览、生成、核对

维护套装时，在已安装开发依赖的 AIRules 根目录操作。只改正文也需重新生成摘要。预览和校验命令只读。生成命令不会改岗位原件。

```bash
cd bundles/lite-workflow
node scripts/compile.mjs --preview
node scripts/compile.mjs --write
node scripts/compile.mjs --check
```

以下命令仍在 `bundles/lite-workflow` 下执行。把 `example` 换成 `retail` 或个人配置文件名去掉 `.yaml`。输出写入 `authoring/out/example/bundles/lite-workflow/`，保留默认版。选中的每个岗位与技能组合只增加一条短指令。预览末尾有各岗位触发条数和正文字符数。技能持续增加时请核对数字，合并重叠条件，将同类示例放在同一技能内部。

```bash
node scripts/compile.mjs --preview --profile example
node scripts/compile.mjs --write --profile example
node scripts/compile.mjs --check --profile example
```

删除某项能力时，移除源目录或取消该配置的选择，再按同一配置生成。生成器核对摘要，只移除自己生成且未被手改的旧文件。别名、重复键、未知岗位、错版、冲突、重名和越界路径都会报错。

## 验证与项目试用

在套装目录用以下命令安装到自动创建且用后清理的测试项目。默认版省略 `--profile example`。需要 Git、Python 3 和已安装的仓库开发依赖。默认读取锁定的上游来源，已有本地镜像时在 `--profile` 前传入含 `mattpocock`、`cursor-plugins`、`anthropic-skills` 和 `hindsight-memory` 的镜像父目录。

```bash
node --import tsx __test__/verify_skill_install.mjs --profile example
```

需要在指定项目试用本地候选时，将下方路径换成**已存在且允许写入的项目目录**。命令复用 AIRules 项目安装器，临时源只含编译结果和所需公共能力，仍拉取锁定的外部依赖。不提交工作区或上传项目。可选 `codex`、`claude` 或 `all`。

```bash
node --import tsx scripts/profile.mjs install --profile example --project /path/to/project --host all
node --import tsx scripts/profile.mjs verify --profile example --project /path/to/project --host all
```

要换人或取消行业，先生成目标组合，再对同一项目运行新版的 `install` 和 `verify`。同一个项目共用一份配置，已安装的所有宿主都必须明确选中。两个宿主共用时用 `--host all`。只想移除某个宿主时，按原配置运行 `uninstall` 并指定那个宿主。

本地试用会在 `authoring/out/installed/` 保存按安装回执固定部分索引的分发清单和编排摘要。项目内合法变更的技能与岗位不影响原版本识别，所有受管文件仍逐项校验。保留该目录，直到对应项目升级或卸载。原文件被手改时先核对并保留差异。换了维护机器或丢失旧清单时，先恢复匹配的分发版本，使用原配置卸载后再装。不要手动删除项目安装回执。

要复核减少技能或换人时的行为，先生成默认、`retail`、`example` 和 `store-team` 四个版本，再运行 `node --import tsx __test__/verify_profile_switch.mjs /path/to/mirrors`。它在临时项目中验证跨宿主保护、内容变化、用户改动、岗位换人、配置切换和卸载。

安装后开新会话。正式远程分发仍使用标准套装流程，个人配置不会自动发布。

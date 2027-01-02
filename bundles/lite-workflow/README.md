# Lite Workflow（轻量工作流）

**第一次打开，先看业务地图。** 在 Codex 里说明你想了解的项目、允许查的资料和最关心的动作。只读查阅不会开任务或改项目配置。

| 现在想做什么 | 可以直接这样说 |
| --- | --- |
| 看懂项目 | 「用 `$requirement-flow` 帮我看懂这几个目录。给我一张能点的地图，先看店长撤回。」 |
| 判断做到哪了 | 「查这条需求的电脑和手机端。哪些实际测过，失败在哪，带我看原文。」 |
| 接着做 | 「用 `$requirement-task` 找到上次撤回的任务，告诉我卡在哪、哪些缺陷还要复验。」 |
| 探索方案 | 「想让顾客自己改期，先聊几种办法。失败时原预约必须保留。」先看业务、技术与交互限制，只读讨论 |
| 先设计 | 「把改期方案写完整，独立评审，选定后先保存。暂不开工。」 |
| 独立评审 | 「只看这份方案，找出会让推荐失效的反例。」给出问题和验证办法 |
| 查当时的决定 | 「当初为什么放弃先取消再申请？接入外部门店后要重新评估什么？」 |
| 了解做法 | 「为什么要先写测试？」直接解释，不会因此开工。 |
| 先测再修 | 「这次先写一条能复现问题的测试，再修好。告诉我怎么判断修好了。」 |
| 开始开发 | 「用 `$lite-workflow` 做撤回功能，先查相似需求，到需要我决定时停下。」 |
| 查旧经验 | 「`$lw-experience` 上次提交失败后为什么下一笔写不进去？这次怎么查？」 |
| 总结并保存 | 「`$lw-experience` 总结缺陷 42，把验证过的处理办法存到本项目已授权的记忆库。」 |
| 纠正旧经验 | 「`$lw-experience` 按新版实测纠正第 42 条，先给我看，不保存。」 |
| 改进规则 | 「`$lw-evolution` 这些缺陷反复出现，值得补哪条回归测试？」 |

## 根据实际工作选择步骤

一个 LW 入口，安装时无需选模式。新任务先把目标、关键反例、归属、允许范围和停止点合成一题，等你答复。涉及精简时一并说明会省去哪几步。你可以要求完整流程或指定人审。后续只有实质变化才问差异。

正式开发默认由负责人实现、自测并交回候选版本，另请测试工程师独立验收。外部产品稿、开发者自己编写的产品和实质需求变化须由需求审核员独立校验。产品规则有缺口才请产品经理补足。按[正式流程](skills/lite-workflow/references/flow.md#3-并行准备与开工)核对需要增加的岗位。

| 任务举例 | 如何执行 |
| --- | --- |
| 沿用现有规则展示筛选结果 | 单端只读且权限、契约和原调用行为不变，可按你确认的预期实施。只有独立需求审核和实际差异均确认安全才免首次代码前审。保留独立实测 |
| 修正本地统计重复计数 | 符合直接验收条件时，负责人实施后请代码审核员和测试工程师。需先核产品时保留用例设计 |
| 退订、扣库存、改审批权限或跨端改接口 | 保留需求独审和代码前审。已独审的例子能直接判定结果时可复用，复杂状态、异常或兼容问题另做用例设计和审例。有共同契约时联调并复核差异 |

测试工程师先从原话独立探索，再补齐规定场景，交出可回查的操作原件、未测项和回归结果。原负责人可处理首次单端简单缺陷，复杂或反复失败请缺陷修复工程师。修后须独立复审和复测。符合小修条件的勘误仍可自检。

交付前复核已登记的产品原件、实现、调用方与实测证据。`prepare` 按 `files` 沿项目内 Python 和 ESM 静态导入链补查跨目录调用方。动态调用、别名、契约和配置等需主动填 `inputs`。它们只用于核验。变化后暂停交付，历史轮次不追认未登记的依赖。

同仓多人开发可以各用一个 worktree，指定开发者逐项合入集成分支。独立审核和实测对准最终候选。跨端联调用共同操作标识，独立测试另跑新操作。详见[场景入口](skills/lite-workflow/SKILL.md)与[并行开发](skills/lite-workflow/references/parallel.md)。

### 补充自己的工作流

可以直接说“给本项目加一个退款流程，每次重试前先查原申请，回调重复时只能记一次账”。也可以在项目的 `.airules/lite-workflow/workflows/` 或个人的 `~/.airules/lite-workflow/workflows/` 放普通 Markdown。

```markdown
# 退款核对

## 触发条件
退款、重复支付回调

## 验收
先查原申请。重放回调后核对订单与账务，只能入账一次。
```

新任务按实际场景读取适用内容。可以补充步骤、验收和可选做法。相同内容去重，同名差异显式核对。自定义文件不能代替授权或关掉独审。安装、升级和卸载都保留用户文件。详见[编写和冲突处理](skills/lite-workflow/references/workflows.md)。

## 先看方案，稍后开发

仅要方案时，负责人交实施范围、正反例、只读依赖与回退方式后停止。追加授权或变更规则时，独立复核一次差异，刷新验收例。代码审核员可在隔离副本验证疑点，复现缺陷立即打回。确需下游验证的风险单列，独验先交盲探原件，再逐一实测回读。

你可以先要求「只做方案和用例，用例交我看」。采用用例后仍停在开发前。随后只增加开发许可时，负责人核实原件并沿用有效审核。业务范围变更只确认差异。已有缺陷可以保留现场延期，恢复后继续原批次。

需要独审时，需求审核员会逐条写出成功和拒绝时的预期。用例少验了禁止写入的字段，或把拒绝写成成功，即使审核误判通过也会阻塞开工。业务含义仍需审核员从原话独立推演。具体见[项目操作](skills/requirement-flow/references/project.md)。

## 读懂页面

在**业务地图**选择流程、状态、系统或角色，点击节点看条件、处理方法与异常。**项目进展**显示已交付任务、待核对项和最近变化。**需求中心**分别显示状态机与前后端逻辑闭环审核，一项未过就暂停执行。**任务中心**按需求、功能或阶段筛选，打开详情能查采用版本、依赖、轮次和实测原件。用 `⌘ K` 或 `Ctrl K` 搜索。

| 显示 | 含义 |
| --- | --- |
| 存在缺口 | 明确要求中的任一端有有效实测失败 |
| 部分完成 | 有端实测通过，其他范围仍缺证据 |
| 未验证 | 暂无适用实证，或只有代码、模拟结果及旧图 |
| 已满足 | 全部要求范围均有对应的有效通过记录 |
| 待确认 | 业务要求本身有冲突，保留已知偏差并请有权者判断 |

只读地图的命令、来源选择和分享方式见[业务地图](skills/requirement-flow/references/atlas.md)。原本的项目全景图和单卡阅读方式见下文。

## 协作架构

**一名项目负责人，九个专业岗位。** 在 Codex 和 Claude Code 中，主会话直接担任[项目负责人](skills/lite-workflow/references/lw-lead.md)。在 Orca 群里，默认接话的「LW 项目负责人」Bot 承担同一职责。直接说目标即可，负责人会拆分任务、安排人选、跟进进度，核对风险和交付证据。

需求审核员与代码审核员始终只读。[Claude Code](https://code.claude.com/docs/en/sub-agents) 的两个岗位文件只列出 `Read`、`Glob` 和 `Grep`。在 [Codex](https://learn.chatgpt.com/docs/agent-configuration/subagents) 中，请由发起人提供只读环境。架构师和测试工程师承担审核时也要另开只读会话，不能沿用设计或执行会话。

例如，讨论门店改期时补充一句「现在要允许跨店改期」。负责人会请相关岗位重新核对权限和名额，说明哪些建议仍然适用、哪些需要调整。只做方案时，可以在评审后停下，选定和归档方案后也可以暂不开工。

以下四张图及交互版为 0.25.0 的历史架构示意，仅供理解和追溯；当前 0.33.0 的权限、角色与真实宿主验收，以本套装正式规则和 [VERIFICATION.md](VERIFICATION.md) 为准，图稿不是实际双宿主测试证据。

![LW 协作总览，主会话协调产品与体验、架构与开发、验证与修复三个方向的九个岗位](../../tasks/archive/2026-12-24-pre-v3/lite-workflow-architecture/overview.svg)

<details>
<summary>做方案　从只读讨论到独立评审、选定和归档</summary>

![架构师在不同会话中设计和独立评审技术方案，用户决定是否采用](../../tasks/archive/2026-12-24-pre-v3/lite-workflow-architecture/design.svg)

</details>

<details>
<summary>做开发　从并行准备到开工授权、代码审核、修复和复测</summary>

![用例和实施方案分别确认后开发，经代码审核与实测后核对交付](../../tasks/archive/2026-12-24-pre-v3/lite-workflow-architecture/delivery.svg)

</details>

<details>
<summary>运行架构　宿主、技能、项目记录和只读视图</summary>

![主会话通过任务和业务入口管理同一份项目记录，生成手册和业务地图](../../tasks/archive/2026-12-24-pre-v3/lite-workflow-architecture/runtime.svg)

</details>

下载[交互版架构图](../../tasks/archive/2026-12-24-pre-v3/lite-workflow-architecture/lw-architecture.html)，用浏览器打开即可离线切换四个视图。

## 谁在什么时候决定

[九个专业岗位](agents/)按本次目标分工。产品经理先查归属，需求审核员独立核对规则，需要原型时由界面设计师制作并另请需求审核员复核。架构师按需比较技术路线，另开架构师会话独立评审。按本轮需要由用例设计师准备验收用例，另请测试工程师只读审例。开发工程师负责实施、实现和联调。代码审核员按单核对候选实现，联调后另开会话复核集成差异与实证。测试工程师用全新会话独立实测。发现代码缺陷交修复工程师，每批修改后独立复审和复测。修复不限制轮数，已有授权仍有效且有进展就继续，范围变化或受阻时保留证据并说明下一步。详见[协作入口](skills/lite-workflow/SKILL.md)和[正式流程](skills/lite-workflow/references/flow.md)。

新需求先只读查重。负责人复述一次，明确问你是否同意业务结果、反例、建议归属和本次做到哪里，等答复再登记。只确认理解不授权开发。已有产品稿也要校验，缺稿时由产品经理补齐。在你授权的范围内，专业岗位独立审核并留证。技术修订只重做受影响的审核。业务范围或权限变化只问差异。你和项目要求的额外人审保留。交付结果、证据和未测项即停，不自动归档或上线。

新版适用于新项目以及明确采用新版的项目中的新任务。旧任务沿用原人审和原件。宿主不能核实决定时保留待核对状态。详见[任务授权](skills/requirement-flow/references/project.md#确认需求与授权)。

## 方案如何从讨论走到开发

只聊方向时不建卡。产品经理、架构师和界面设计师可在需求定稿前分别核对用户目标、技术限制和操作代价。负责人综合不同意见，指出推荐方案、适用条件和还缺的证据。只有一条可行路线时解释依据。

跨系统设计、难以回退的变更或明确要求独立技术方案时，按[技术方案与设计决定](skills/requirement-flow/references/solutions.md)管理。目标审核通过后，架构师交稿并请全新的架构师会话只读评审。方案与评审可以直接关联需求，暂不创建开发任务。若只要方案，交付审查后的选项和风险即停。正式归档须另有授权。通过项目全景图或 `project.py solutions` 回看候选、取舍、反例与重评条件。

设计和评审都从[一次真实操作](skills/lw-architecture/references/design.md)出发，追到失败后谁处理、用户看到什么、怎样恢复。按需查[前端](skills/lw-architecture/references/frontend.md)、[后端](skills/lw-architecture/references/backend.md)和[发布与回退](skills/lw-architecture/references/rollout.md)。例如改期已成功却丢失响应，评审要能指出旧端重试会不会多占一个名额、哪个现有指标能发现、关开关后怎样核账。缺关键决定就明示阻塞，普通风险列验法，不为小改动填整套模板。

继续开发时，核对依据、实际基线和决定是否仍适用，把所选版次交给开发工程师和用例设计师。复核独立审核、实施步骤和开工依据。沿用既有约定的局部实现无需创建架构方案。

## 日常任务怎么交给团队

直接说要解决的问题、希望看到的结果和不能改的地方。团队从[常见场景](skills/lw-scenarios/SKILL.md)选择检查方法。一个任务可能同时涉及几个场景。九个岗位按需要参与，技能由团队选择。

| 可以直接这样说 | 团队会检查什么 |
| --- | --- |
| 手机收藏页能不能断网后继续用？先给设计建议 | 先看现有离线能力、用户切换、重连和恢复。只交建议，不开始开发 |
| 导出筛选出的全部本店订单 | 用跨页、排序相同和外店样本逐条核对，防止漏行、重复或多导出 |
| 保存地址有时没生效 | 重新打开看保存结果，检查取消、连点、失败重试有没有误写 |
| 店长只能撤回本店待审单 | 分别换操作者、门店和状态，检查拒绝时数据保持原样 |
| 导入一半中断了，重跑别重复加库存 | 核对有效行、坏行、进度和最终余额。只在获准副本演练 |
| 计费规则改了，老客户的调用别受影响 | 先记录原入口和边界输入，再用[相同条件对照](skills/lw-changes/SKILL.md)新旧结果 |
| 报表太慢，先找原因 | 先定样本与计时范围，区分首次和连续运行，保留原结果和错误行为。没有指标就不擅定达标线 |

范围局部、结果明确、沿用已确认规则且能直接验证的小修，可以直接改并自检。例如把页面或源码字符串中的“以提交”改成“已提交”，或修正已有按钮的文字截断。把“本店可撤回”改成跨店可撤回涉及权限，须先确认规则和用例。关联需求待审、处理在途缺陷或本人要求完整流程时，也要按正式流程处理。

需要登记时，只有[指定的纯文案勘误](skills/requirement-flow/references/project.md#小修与登记)能用 `minor`，其他改动按正式流程登记。纯命令行工具检查参数、输出和退出码，不要求补做页面。

## 给团队增加一种专长

九个岗位沿用同一套标准流程。给产品经理一份店员指南任务，它会按读者写操作说明。要核对改期限制，它会逐项推演条件与反例。业务办理、平台复用、组织用户和个人用户可以同时出现，不需要先给产品贴标签。

装好后，可以直接告诉 AI「用 `compose-agents` 给这个项目加一项仓库交接检查，产品经理写交接说明、用例设计师设计差异用例时使用」。[维护 Skill](../../capabilities/agent-orchestration/skills/compose-agents/SKILL.md) 会指导 AI 写一份 `.airules/lite-workflow/skills/warehouse-handover/SKILL.md`，预览、应用、核对。只给相关岗位各加一行条件。专业方法和例外留在 Skill 正文。日常任务不需要选择技能。

同一项目两端共用一份源文件。可以另外在项目内按行业和个人组合。只想增加一个通用技能时，无需另写配置。详见[项目内扩展](authoring/README.md#给已安装的项目扩展能力)。更新和卸载保留自定义源文件。

查看[套装维护指南](MAINTAINING.md)、[能力清单与可复制示例](authoring/README.md)或[零售促销源文件](authoring/industries/retail/retail-promotion/SKILL.md)。在仓库根目录运行 `node bundles/lite-workflow/scripts/compile.mjs --preview --profile example` 即可预览，不会改动项目。

## 共享技能如何参与

流程共用一次需求确认，额外人审按项目或本人要求执行。默认版包含 3 个流程入口、`lw-glossary` 与 `lw-rephrase` 两个辅助技能、20 个本地专业技能和 12 个[共享技能](../../capabilities/README.md)，其中包括 1 个编排维护入口。行业和个人方法按项目配置启用，不自动配置第三方工单系统。

| 时机 | 实际行为 |
| --- | --- |
| 归属未定 | 主会话把建议归属合入复述，`grilling` 只查未决差异，已确定不发通知就跳过收件人 |
| 需求与拆分 | 明确点名时才用 `reframe` 梳理术语或用 `sharpen` 深化提示词。需要拆分时用 `split-tasks` 给出可验收的任务草案。产品经理按既有流程编写、送审 |
| 选择 TDD | 例如“这次用 TDD 做撤回功能”。独立审核测试入口和可观察结果，实施前核对授权与审核原件，改测试入口要重新审用例 |
| 实现与修复 | 默认核对改动前后行为。遇到模块边界取舍时查 `codebase-design`。本轮选择 TDD 且有适用项才用 Matt 的 `tdd`，先让测试暴露问题，再改到通过。保留独立审核、联调与复验 |
| 专项工作 | `create-verification-skill` 建立项目自己的验证能力，`review-architecture` 评估模块边界。续接使用 `requirement-task` 核实原件 |
| 经验复用 | 负责人按需查旧经验。显式调用 `lw-experience` 可用 `retro` 复盘，`lw-evolution` 只评估哪些经验值得写成规则 |

正式派单从目标项目加载对应岗位。只读取当前条件所需的同版 Skill。只讨论且明确限制了可读材料时，遵守该范围。

### 下次怎样用上经验

已授权[项目记忆](../../capabilities/hindsight/README.md)时，负责人遇到同类问题会[按需查一次](skills/lite-workflow/references/experience.md)，用原文核对适用条件，再把最相关的一条用于自测。无需每次点命令。简单问题跳过，没开库也能正常工作。手动命令默认只回复，保存或跨项目共享要明确范围。项目选用 Basic Memory 时沿用该库。

审核和独验需要隔离共享记忆。新会话或另开工作树可能仍共用同一库。Codex 核收会检查可见的记忆工具调用，无法据此判断宿主是否自动注入或保存会话。须在派发端隔离这些功能。旧经验不能替代本次实测。

你只需要说想看到什么结果。例如“店员撤回后显示已撤回，已经受理的申请不受影响”。团队负责找入口、准备测试和记录证据。分端开发和修复时，每个人只收到适用于自己负责的端的测试项。独立验收仍覆盖全部适用用例。是否适合业务仍由独立审核与本人决定。详见[派单与确认示例](skills/requirement-flow/references/project.md#可选的测试驱动开发)。

## 安装与使用

在 Orca 里使用时，把[安装与验证指南](ORCA.md)交给 AI。它会核对负责人和九位专业成员，按授权设置「LW 研发团队」群并验证交接。群里的角色指引可独立使用。同步角色不会升级电脑上的 AIRules 安装器和项目工具。

### 在目标项目中安装

**0.33.0 为试用版。** 见[安装和项目编排验证](VERIFICATION.md)。从可信发布方取得完整独立包，在已有项目根目录用 Node.js 安装。默认只装 Codex。安装随包资产可以离线完成。缺省记忆为 Hindsight，个人模式加 `--memory basic-memory`。统一使用 [Ego Browser](../../capabilities/ego-browser/skills/ego-browser/SKILL.md) 复现缺陷与验收界面。

```bash
mkdir -p .agents
cp -R /path/to/dist/lite-workflow .agents/
node .agents/lite-workflow/install.mjs
node .agents/lite-workflow/install.mjs verify
```

首次只装 Claude Code 时在安装命令后加 `--host claude`。两端都装可用 `--host all`。再次运行默认更新已装的宿主。Claude Code 提供项目技能、角色、手动命令和只读核对，正式接入、审批和独立审核凭据仍由 Codex 桌面会话核实。

`install.mjs` 与 `airules-install.mjs` 使用同一份安装器和清单。加 `--extensions` 可同时安装 `code-review`、`test-design`，后续更新保留这一选择。若已安装 Matt，它的 `code-review` 与可选扩展同名且内容不同，请直接使用 LW 默认配置。默认已包含九个岗位所需的专业技能、`retro` 和 `compose-agents`。

打开项目中的新 Codex 会话，即可使用 `$lite-workflow`、`$requirement-flow` 和 `$requirement-task`。使用业务地图等 Python 工具时需另备 Python 3。

| 项目内的位置 | 内容 |
|---|---|
| `.agents/lite-workflow/` | 可整体替换的独立包，保留它可离线维护 |
| `.claude/skills/`、`.claude/commands/`、`.claude/agents/` | Claude Code 默认 45 个技能（含 11 个公共技能）、2 个手动命令和 9 个 Agent |
| `.agents/skills/` | Codex 默认 45 个技能（含 11 个公共技能）和 2 个仅手动调用的命令 |
| `.codex/agents/` | 9 个 Agent 的 TOML 文件 |
| `.airules/lite-workflow/` | 用户自定义的 workflows 与 skills，按需创建 |
| `.airules/lite-workflow.runtime/` | 两端共用的编排脚本、运行库、宿主布局和本版岗位与条件数据，由安装器管理 |
| `.airules/lite-workflow.json` | 套装版本、受管文件摘要和安装时新建的目录 |

从 0.24.0 升级时保留项目内的 `.airules/lite-workflow.json`，整包替换后先运行安装命令。安装器会校验旧版记录和实际文件，保留已装宿主与扩展。旧安装只剩部分文件、清单缺失或被改过时，请保留原件和旧包，核对差异后再处理。双端旧版请先升级再单端卸载。

升级前把旧分发目录移到项目外备份，完整换入新版后重跑安装命令。升级失败可换回旧包核验或卸载。卸载用 `node .agents/lite-workflow/install.mjs uninstall`，完成后可移走分发目录。不要手动删除安装清单。遇到同名文件、链接或本地修改时，先按提示备份并核对差异，恢复受管文件后再重试。卸载只清理登记的资产及安装时新建且已空的目录。

### 项目与用户的边界

- 安装不会改写 `AGENTS.md`、`.codex/config.toml` 或 `.requirements/`，也不会在用户目录创建技能、命令、角色或套装缓存。其他套装已安装的同名技能会保留。使用 LW 时按项目内的路径核对来源。
- 项目资料按原路径读取。首次获准保存新版项目结构前请核对[升级、任务与归档](skills/requirement-flow/references/project.md)。
- Ponytail 属于可选增强。安装包离线携带开发、评审、审计和技术债四份官方文本。Codex 研发时优先复用已核验的官方插件。未安装且没有冲突设置时，按需读取包内文本。默认 Full，保留原配置和关闭选择。LW 不注册或升级插件，不改用户缓存或共享设置。来源或配置无法核验时会给出原因和恢复办法，基础能力仍可用。见[取用与诊断](skills/requirement-flow/references/ponytail.md)。
- 仅在明确要求“接入 LW”后，才按[工作根接入说明](skills/lite-workflow/references/connection.md)列出实际目录、拟改配置和影响范围。只读资料仓可以独立选择。已有角色核对来源后调用，未注册时使用套装指令创建全新的独立会话。无法独立委派时保留待审。
- 前端、后端和界面检查技能由对应角色按需使用。小修按[自检与登记条件](skills/requirement-flow/references/project.md#小修与登记)处理。常规讨论、只读接手或退出 LW 后不再额外取用研发增强。

## 迁移注意事项

从 Trellis 等已有工作流切换到轻量工作流与 Ponytail 时，安装新工具不会自动停用项目中原有的流程配置。旧入口仍可能要求建任务、计划审批或固定阶段执行。这属于工作流切换时的配置迁移，不能仅据此判断项目业务代码或本套装存在缺陷。

- 按实际安装情况检查 `AGENTS.md`、项目 README、`.codex/hooks.json`、`.codex/config.toml`、项目级 skills/agents 和旧 workflow。只停用或调整与目标工作方式冲突的部分，保留业务规范、验证要求、无关 hook 和其他配置。
- 保留历史任务、日志和项目规范。停用旧流程不等于删除整个 `.trellis/`，也不应自动改写旧任务的状态或批准记录。
- 修改前保存原配置，便于回退；迁移后开启新会话核对实际生效的入口。Ponytail 的原生 hook 审阅与配置检查仍按上面的安装说明完成。

迁移前可按需运行[工作流冲突只读检查](skills/requirement-flow/references/workflow-conflicts.md)，列出候选冲突及需要人工核对的入口。不自动迁移，也不增加日常开发的必经步骤。

```bash
python3 -B .agents/skills/requirement-flow/scripts/workflow_conflicts.py --project .
```

## 开任务与盘点产品

`$requirement-task 根据这份本地文档新开一张任务卡`，或“继续上次核对门店撤回的任务”。材料可以来自对话、文档或云效。AI 返回任务的全景图入口和结构化记录。

`$requirement-flow 扫描这个模块的现有功能`，或“这份需求刚变了，哪些功能和未完成的任务受影响？”项目模型把任务引用固定到执行时采用的需求和功能版本。最新要求、源码行为、各环境实测可分别查询。项目级模型与离线图页位于 `.requirements/panorama/`。[使用与命令](skills/requirement-flow/references/project.md)

## 已有保障与历史卡

按业务目标和原始工作项找到同一个需求。其结构化模型关联功能、决定、实现、具体验证及下一步。给人看的全景图由它生成，可以从功能钻取实际结果与限制。原始规范、原型、代码、截图和回执继续在项目现有位置维护。历史卡可继续打开，形成新归属时保留指向原件的链接。

需要持久全景图时，按[创建、更新与接手](skills/requirement-flow/references/work.md)使用 `panorama.py`。工具根据预期修订更新一对文件，并提供从模型校验图页的入口。单次局部修改可以直接交付。项目级知识导览沿用[业务说明](skills/requirement-flow/references/business.md)，普通变更记录只承担它本来的用途。

## 阅读需求全景图和项目资料

```bash
python3 -B .agents/skills/requirement-flow/scripts/reader.py --project . --port 8765
```

从项目入口查找需求和功能，打开图页或同版 AI 记录，沿来源核对原件。已有业务 Markdown 可通过 `--entry` 指定，`--tasks` 可指定其他位置。阅读器可显示项目内引用的 PNG/JPEG 截图，逐行查看文本和 `.patch`、`.diff` 补丁，并下载同版 PDF。阅读器仅监听本机，随包提供离线资产，使用 Python 3.9+ 与 Node.js 20.19+。单独读模型、发布新全景图和命令采证只需要 Python。详见[阅读器说明](skills/requirement-flow/references/reader.md)。

在本仓库用保留的合成样例查阅：选择尚不存在的输出目录，准备后启动服务。

```bash
python3 bundles/lite-workflow/__test__/prepare_reader_example.py --output /tmp/requirement-flow-reader-example
python3 bundles/lite-workflow/skills/requirement-flow/scripts/reader.py \
  --project /tmp/requirement-flow-reader-example --entry docs/business/index.md \
  --tasks inventory/docs/copy-decision.md --tasks library/docs/changes --port 8765
```

使用完关闭服务并清理自己创建的样例目录。解析器和浏览器资产的准备配置位于 `reader-build/`，仅维护这些资产时需要安装其中的 npm 构建依赖。

## 可复核的证据

需要保存命令输出或复核输入是否变化时，使用可选的 `scripts/evidence.py`。它只报告执行与显式输入状态，不能代替实际断言或业务验收；原始输出与输入范围、人工环境记录和复验规则见[验证与证据](skills/requirement-flow/references/verification.md)。

当前职责及历史取舍见[设计记录](DESIGN.md)。实际检查、演练和未验证范围见[验证记录](VERIFICATION.md)；文档与组件组合本身不证明跨模型效果。

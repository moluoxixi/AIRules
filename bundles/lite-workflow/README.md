# Lite Workflow（轻量工作流）

**第一次打开，先看业务地图。** 在 Codex 里说明你想了解的项目、允许查的资料和最关心的动作。只读查阅不会开任务或改项目配置。

| 现在想做什么 | 可以直接这样说 |
| --- | --- |
| 看懂项目 | 「用 `$requirement-flow` 帮我看懂这几个目录。给我一张能点的地图，先看店长撤回。」 |
| 判断做到哪了 | 「查这条需求的电脑和手机端。哪些实际测过，失败在哪，带我看原文。」 |
| 接着做 | 「用 `$requirement-task` 找到上次撤回的任务，告诉我卡在哪、还剩几轮修复。」 |
| 开始开发 | 「用 `$lite-workflow` 做撤回功能，先查相似需求，到需要我决定时停下。」 |
| 只总结经验 | 明确调用 `lw-experience` 并指定任务或问题。默认在对话里交付，保存另选范围。 |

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

## 谁在什么时候决定

当前会话协调[八个角色](agents/)。产品经理先查归属，需求审核员独立核对规则，涉及界面时由设计师制作并再次审核。测试设计师准备验收用例，全新测试工程师只读审用例。开发工程师负责方案、实现与联调，代码审核员分别检查联调前后的版本，另请测试工程师执行。发现代码缺陷交修复工程师，修改后独立复审和复测，同一任务默认共享两轮。详见[协作入口](skills/lite-workflow/SKILL.md)。

本人决定归属、验收用例、方案与开工范围、归档对象。用例与方案可一起确认，需逐项明确。只交调研或设计时停在相应成果。任务、设计和整项需求各有归档范围。正式写入前核对当前项目、版本和原始回复。宿主缺少可信记录时保留待核对状态。

## 安装与使用

在 Orca 里使用时，把[安装与验证指南](ORCA.md)交给 AI。它会核对负责人和八位专业成员，设置「LW 研发团队」群，并检查消息能否交回负责人。

本地 0.18.0 为试用候选，发布情况见[验证记录](VERIFICATION.md)。下列命令安装已发布的工具并读取分发源，取得的版本以实际回读为准。本地未发布的文件不会随命令自动进入项目。

```bash
npm install --global moluoxixi-ai-rules@latest
airules install lite-workflow --host codex
airules verify lite-workflow --host codex
python3 -B ~/.agents/skills/requirement-flow/scripts/ponytail.py doctor --lw
```

- 套装 ID 使用 `lite-workflow`。原 `requirement-flow`、`requirement-task` 技能的名称、路径和用法保留。项目资料按原路径读取。首次获准保存新版项目结构前请核对[升级、任务与归档](skills/requirement-flow/references/project.md)。
- 本版安装器随 LW 核对官方 Ponytail。未装原生插件时按需取用核验过的官方文本。已有插件时尊重原配置、关闭和审阅状态。增强失败可先用核心能力，检查警告后重试。`verify` 检查分发，`doctor --lw` 检查资源，真实生效另查对应会话。见[取用与诊断](skills/requirement-flow/references/ponytail.md)。
- 仅限本人另行要求原生插件时才用旧手动入口 `python3 -B ~/.agents/skills/requirement-flow/scripts/ponytail.py setup --default full`。它会改用户共享设置。启动提示若要求审核钩子，请由本人核对命令决定是否信任。原生插件的启用范围由宿主控制。
- 仅在明确要求“接入 LW”后，才按[工作根接入说明](skills/lite-workflow/references/connection.md)列出实际目录、拟改配置和影响范围。只读资料仓可以独立选择。已有角色核对来源后调用，未注册时使用套装指令创建全新的独立会话。无法独立委派时保留待审。
- 前端、后端和界面检查技能由对应角色按需使用。局部、结果唯一且不改规则的小修可直接处理和自检。常规讨论、只读接手或退出 LW 后不再额外取用研发增强。

## 迁移注意事项

从 Trellis 等已有工作流切换到轻量工作流与 Ponytail 时，安装新工具不会自动停用项目中原有的流程配置。旧入口仍可能要求建任务、计划审批或固定阶段执行。这属于工作流切换时的配置迁移，不能仅据此判断项目业务代码或本套装存在缺陷。

- 按实际安装情况检查 `AGENTS.md`、项目 README、`.codex/hooks.json`、`.codex/config.toml`、项目级 skills/agents 和旧 workflow。只停用或调整与目标工作方式冲突的部分，保留业务规范、验证要求、无关 hook 和其他配置。
- 保留历史任务、日志和项目规范。停用旧流程不等于删除整个 `.trellis/`，也不应自动改写旧任务的状态或批准记录。
- 修改前保存原配置，便于回退；迁移后开启新会话核对实际生效的入口。Ponytail 的原生 hook 审阅与配置检查仍按上面的安装说明完成。

迁移前可按需运行[工作流冲突只读检查](skills/requirement-flow/references/workflow-conflicts.md)，列出候选冲突及需要人工核对的入口。不自动迁移，也不增加日常开发的必经步骤。

```bash
python3 ~/.agents/skills/requirement-flow/scripts/workflow_conflicts.py --project .
```

## 开任务与盘点产品

`$requirement-task 根据这份本地文档新开一张任务卡`，或“继续上次核对门店撤回的任务”。材料可以来自对话、文档或云效。AI 返回任务的全景图入口和结构化记录。

`$requirement-flow 扫描这个模块的现有功能`，或“这份需求刚变了，哪些功能和未完成的任务受影响？”项目模型把任务引用固定到执行时采用的需求和功能版本。最新要求、源码行为、各环境实测可分别查询。项目级模型与离线图页位于 `.requirements/panorama/`。[使用与命令](skills/requirement-flow/references/project.md)

## 已有保障与历史卡

按业务目标和原始工作项找到同一个需求。其结构化模型关联功能、决定、实现、具体验证及下一步。给人看的全景图由它生成，可以从功能钻取实际结果与限制。原始规范、原型、代码、截图和回执继续在项目现有位置维护。历史卡可继续打开，形成新归属时保留指向原件的链接。

需要持久全景图时，按[创建、更新与接手](skills/requirement-flow/references/work.md)使用 `panorama.py`。工具根据预期修订更新一对文件，并提供从模型校验图页的入口。单次局部修改可以直接交付。项目级知识导览沿用[业务说明](skills/requirement-flow/references/business.md)，普通变更记录只承担它本来的用途。

## 阅读需求全景图和项目资料

```bash
python3 ~/.agents/skills/requirement-flow/scripts/reader.py --project /path/to/project --port 8765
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

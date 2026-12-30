# Moluoxixi AIRules

简体中文 | [English](README-en.md)

AIRules 为 Codex 和 Claude Code 分发项目级开发环境与工作流。

## 项目安装

AIRules 把公共工具与技能放在 **Common**。五个工作流分别声明兼容的 Common 版本，安装任意一个都会补齐公共环境。默认在当前目录安装 Codex，`--host claude` 选 Claude Code，`--host all` 同时安装两端。用 `--project <目录>` 指定已有项目。升级沿用已装宿主，追加宿主会让两端使用同一版本。

### 从 CLI 安装

```bash
airules install lite-workflow
airules install matt --host all
airules list
airules verify
airules update matt
airules common update
airules uninstall matt
```

只需要开发环境时执行 `airules common install development`。这会单独登记所选宿主，卸载最后一个工作流时仍保留该环境。`airules common uninstall` 取消单独保留，仍有工作流引用的宿主继续可用。

升级公共层时，先使用带有目标 Common 清单的 AIRules 安装器，再运行 `airules common update`。安装器会检查所有已装工作流的版本要求。只更新工作流时，`airules update <套装名>` 会复用项目已有的兼容 Common。

### 记忆与工具

Common 默认携带 Hindsight 配套资料。**只有显式传入 `--memory hindsight` 才向用户白名单登记工作区及其子目录。** 例如 `airules install matt --memory hindsight`。已有项目使用 `airules common update --memory hindsight`。官方插件可能回填 Git 历史、调研代码并写回对话，请先确认授权范围和服务地址。

每个宿主只需按[安装与多实例说明](capabilities/hindsight/README.md)运行一次 `npx @vectorize-io/hindsight-coding-agents install codex` 或 `install claude-code`。普通更新会清理旧版受管 HTTP MCP 和自建记忆技能。后续安装沿用选择。用 `--memory basic-memory` 选用个人模式。切换或最后一次卸载只撤销本项目未改动的受管映射，保留已有库与笔记。

| 公共能力 | 接入和就绪条件 |
| --- | --- |
| Hindsight 或 Basic Memory | [Hindsight](capabilities/hindsight/README.md) 在用户级注册 Hooks、stdio MCP 和伴随技能，默认连接 `http://localhost:8888`。个人模式按需用 uv 和 Python 3.12 在本地登记 [Markdown 记忆库](capabilities/basic-memory/skills/basic-memory/SKILL.md) |
| CodeGraph | MCP 分析调用关系。在项目根目录执行 `codegraph init` 后校验索引 |
| Context Mode | MCP 处理大段输出，提供上下文压缩与检索 |
| Context7 | MCP 查询库、框架和 API 文档，按服务要求提供凭据 |
| ast-grep | 使用本机 CLI 或运行 `npx -y --package @ast-grep/cli@0.51.4 ast-grep --help` |
| Ego Browser | [浏览器验收](capabilities/ego-browser/skills/ego-browser/SKILL.md)统一使用 Ego Browser。安装只检查命令和技能，实际测试时再启动浏览器 |

安装器优先复用版本符合要求的命令，缺少命令时记录固定版本的调用方式或安装指引。`airules list` 查看版本、来源、宿主和去重数。`airules verify` 重查文件、配置及外部依赖。标记 `!` 的服务或工具尚未就绪。文件校验通过后，仍需按宿主提示信任项目、授权 MCP 及确认外部凭据。

[Common 清单](common/manifest.yaml) 将技能分成四组。

| 组 | 技能 |
| --- | --- |
| 基础 | `create-skill`、`spec-organization` |
| 开发 | `grilling`、`teach`、`to-questionnaire`、`wait-what`、`writing-for-agents`、`frontend-design` |
| 测试 | `ego-browser` |
| 记忆 | 默认 `hindsight-deployment`、`hindsight-docs`，个人模式仅 `basic-memory` |

默认 Common 有 11 个技能，装 Matt 后共 29 个，单装 LW 共 45 个。Matt 的 18 个工程技能和 LW 的 34 个专属技能共享 `tdd`、`codebase-design`，两套共存时有 **61 个不同技能**。统计不含手动命令、可选扩展和初始化生成的入口。

### 离线安装

使用完整的独立分发包时，项目只需 Node.js。分发包带有固定版本的两种记忆服务接入资产，项目仅安装所选模式。请从可信来源取得完整目录，文件摘要用于检测损坏。在项目根目录运行以下命令。

```bash
mkdir -p .agents
cp -R /path/to/dist/lite-workflow .agents/
node .agents/lite-workflow/install.mjs --host all
node .agents/lite-workflow/install.mjs verify
```

保留分发目录即可离线维护。入口根据自身位置定位项目。更新前先把旧包移到项目外备份，复制完整新包后执行 `node .agents/lite-workflow/install.mjs update`。子命令 `common update` 单独更新随包公共层，也可传入 `--memory`。`uninstall` 默认卸载本工作流已安装的全部宿主，可加 `--host codex` 或 `--host claude` 选择单端。安装随包资产无需 npm、Git 或网络。首次启动工具、初始化工作流可能需要额外依赖。

### 归属、冲突与迁移

`.airules/config.yaml` 保留项目配置。公共清单和本地记忆选择在 `.airules/common/manifest.json`，工作流清单在 `.airules/bundles/<role>/manifest.json`。共享工程技能保存在 `.airules/shared/skills/`。安装器通过 `.airules/<role>.json` 校验文件和 MCP 配置摘要。个人安装记录留在本地，提交前检查宿主配置中的绝对路径和记忆选项。

旧的 `airules install general` 兼容公共环境入口。`development` 已并入 Common。原 `memory-superpowers` 可通过 `airules install superpowers` 升级，已有本地记忆沿用原绑定。升级前先备份项目，保留旧分发包。安装器先核对旧清单和受管文件，再移交共享资产。遇到手工修改、未知归属或同名冲突会保留现场并报告路径。安装失败时回滚本次变更。个人技能、工作流数据和自行安装的工具不随套装卸载。

| 资产 | Codex | Claude Code |
| --- | --- | --- |
| 技能 | `.agents/skills/` | `.claude/skills/` |
| 手动命令 | `.agents/skills/<name>/` | `.claude/commands/` |
| 角色 | `.codex/agents/*.toml` | `.claude/agents/*.md` |
| MCP | `.codex/config.toml` | `.mcp.json` |
| 项目规则 | `AGENTS.md` | `CLAUDE.md` |
| 工作流钩子 | `.codex/hooks.json` | `.claude/settings.json` |

规则和钩子由套装的项目初始化步骤按需生成。Trellis 和 Moluoxixi 的原生初始化器会生成通用 `AGENTS.md`。只选 Claude Code 时，AIRules 把规则扩展写入 `CLAUDE.md`，不会创建 `.codex/`。

## `lite-workflow`

用 `$requirement-flow` 请 Codex 生成只读业务地图。点开功能查产品原文、实现和各端验证结果。用 `$requirement-task` 找回任务采用的版本和下一步。需要讨论、设计或实现时，调用 [`$lite-workflow`](bundles/lite-workflow/skills/lite-workflow/SKILL.md)。项目负责人按需协调九个专业岗位。新需求只复述一次，等你确认业务结果、关键反例、归属和执行范围。正式开发默认由负责人实现、自测，另请测试工程师独立实测。外部产品稿、自己补写的产品和需求变更要独立审核。简单单端任务可直接用你确认的正反例。仅经需求独审和实际差异双重核实的只读查询可免首次代码前审。复杂状态另做用例设计和审例。独验先盲探，再按清单实测剩余风险。交付前复核已登记的实现、调用方与实测原件。只要方案时可交付正反例、实施范围、只读依赖和回退方式。后续由独立审核员复核授权与规则差异。交付后停止。可指定额外人审，旧任务沿用原决定。

[查看 LW 协作架构图](bundles/lite-workflow/README.md#协作架构)，了解九个岗位如何交接，以及方案评审和开工授权分别发生在哪一步。

### 安装

LW 0.32.0 为试用版。

```bash
mkdir -p .agents
cp -R /path/to/dist/lite-workflow .agents/
node .agents/lite-workflow/install.mjs
node .agents/lite-workflow/install.mjs verify
```

LW 默认提供 34 个工作流技能，加上 Common 共 45 个技能、9 个 Agent 和 2 个手动命令。加 `--extensions` 可选装 `code-review` 和 `test-design`。已装 Matt 时请使用默认 LW，两套的 `code-review` 内容不同。用 [compose-agents](capabilities/agent-orchestration/skills/compose-agents/SKILL.md) 给当前项目扩展专业技能。同一份 `SKILL.md` 的 YAML 头决定哪些岗位在什么场景使用，正文保存方法。安装后可[在项目内离线更新](bundles/lite-workflow/authoring/README.md#给已安装的项目扩展能力)。Claude Code 提供项目技能、角色、手动命令与只读核对。正式接入、人工审批和独立审核凭据仍须由 Codex 桌面会话核实。

### 功能

地图展示项目、需求、功能、实现和任务五个视角。点进一条需求，可以分开看状态机、前后端逻辑闭环和各端的实测记录。两项审核中有一项未通过，就暂停相关开发。

LW 随包提供四份官方 Ponytail 技能文本。Codex 研发任务优先复用核验通过的已有插件，未安装插件时按需读取包内文本。尊重关闭选择，不代装或升级插件。前端、后端和界面检查按需调用。只有明确接入时才核对工作根和项目配置。用 `lw-experience` 显式提炼选定任务的经验。

### 用法

在项目目录中对 Codex 说“用 $requirement-flow 只读查看我选的资料，告诉我目前卡在哪，点开能看到依据”。想继续上次的任务，可以说“用 $requirement-task 查上次采用的版本，告诉我还差哪一步”。

[首次使用](bundles/lite-workflow/README.md) · [验证范围](bundles/lite-workflow/VERIFICATION.md) · [本地进度](bundles/lite-workflow/NEXT.md)

## `moluoxixi`

适合希望获得完整 AI 开发流程，同时需要 Moluoxixi 原生 CLI、项目知识库、多领域 skills 和可控多 agent 调度的用户。套装自带共享开发能力和自己的项目工作流。

### 安装

```bash
mkdir -p .agents
cp -R /path/to/dist/moluoxixi .agents/
node .agents/moluoxixi/install.mjs
node .agents/moluoxixi/install.mjs verify
```

安装器在项目的 `.airules/moluoxixi.packages/` 保留一份套装自带的运行源码。首次使用 `init-project` 时，需要 Node.js、npm 和网络连接。初始化器把 CLI 构建到 `.airules/moluoxixi/runtime/`。

### 功能

#### 安装后的资产

| 层级 | 资产 | 作用 |
| --- | --- | --- |
| 项目套装资产 | Moluoxixi core、`moluoxixi`/`ml` CLI、`init-project` | 提供原生项目初始化、更新、任务、memory、workflow 和 channel 命令 |
| 公共 capability | 直接选择共享工具能力 | 组合通用 skills、效率 skills、前端 skills 和 MCP servers |
| 原生项目资产 | `.moluoxixi/workflow.md`、`tasks/`、`spec/`、`scripts/`、`agents/`、宿主配置 | 保存工作流状态、任务工件、项目规范和 agent 定义 |
| AIRules 项目扩展 | `.moluoxixi/knowledge/`、知识 runtime、宿主 knowledge hook、`moluoxixi-knowledge` | 检测 source 变化，维护可追踪的项目知识库 |

两个宿主共用项目中的工作流和知识资料，技能、指令文件与钩子按所选宿主分别生成。

#### Skills

项目工作流入口会按宿主能力生成为 slash command 或可发现 skill；下表使用统一的逻辑名称。

| 来源 | Skill | 做什么 |
| --- | --- | --- |
| 套装入口 | `init-project` | 使用项目内的 Moluoxixi CLI 初始化当前项目，再安装知识库、宿主 hooks 和中文任务约定 |
| 项目工作流 | `moluoxixi-start` | 读取开发者、Git、当前任务和项目规范，判断新需求应直接修改还是进入任务流程 |
| 项目工作流 | `moluoxixi-brainstorm` | 在实现前澄清需求、取舍和 MVP，形成 PRD、设计与实施计划 |
| 项目工作流 | `moluoxixi-before-dev` | 开发前读取当前任务工件和相关 `.moluoxixi/spec/` 规范 |
| 项目工作流 | `moluoxixi-continue` | 根据任务 phase index 恢复未完成工作，定位下一步 |
| 项目工作流 | `moluoxixi-check` | 检查 spec 一致性、lint、类型、测试、跨层数据流和改动范围 |
| 项目工作流 | `moluoxixi-break-loop` | 在修复反复出现的 bug 后分析根因，并形成防复发机制 |
| 项目工作流 | `moluoxixi-update-spec` | 把调试、实现和讨论中确认的可执行契约写入项目 spec |
| 项目工作流 | `moluoxixi-finish-work` | 核对质量门禁、提醒提交、归档任务并记录开发日志 |
| 项目工作流 | `moluoxixi-channel` | 通过 `moluoxixi channel` 启动、观察和协调实时多 agent worker |
| 项目工作流 | `moluoxixi-session-insight` | 通过 `moluoxixi mem` 检索过去会话中的决定和解决方案 |
| 项目工作流 | `moluoxixi-spec-bootstrap` | 从真实代码建立或刷新项目专属 coding specs |
| 项目工作流 | `moluoxixi-meta` | 理解和定制 `.moluoxixi/`、宿主 hooks、agents、skills 与 workflow 模板 |
| 知识扩展 | `moluoxixi-knowledge` | 把 `knowledge/sources/` 整理为 library 页面，更新 `index.md` 和 `relations.json`，通过一致性门禁后确认批次 |

通过 [Common](common/manifest.yaml) 复用项目选定的记忆服务和 Ego Browser 测试能力。

#### Agents、hooks 与调度

| Agent | 职责 | 写入边界 |
| --- | --- | --- |
| `moluoxixi-research` | 跨文件研究代码、规范和方案，为计划提供证据 | 只写当前任务的 `research/`，其余只读 |
| `moluoxixi-implement` | 按 PRD/design/implement 实现并运行 lint、typecheck、tests | 修改实现，不提交，不递归派发 agent |
| `moluoxixi-check` | 独立审查 diff、spec、测试和范围；可修复机械问题 | 修改检查范围内文件，不提交，不递归派发 agent |

主会话拥有唯一派发权。自动调度时，研究型问题可先派 `research`，进入执行阶段后按 `implement -> check -> update-spec -> commit -> finish-work` 收敛；`dispatch_mode: inline` 时，主会话直接执行 `before-dev -> edit -> check`。`moluoxixi channel spawn --agent <name>` 会加载 `.moluoxixi/agents/` 中的定义，supervisor 通过事件日志连接 worker 与主会话。

hooks 不替代 skills：

```text
UserPrompt/SessionStart
  -> workflow-state hook 读取活动任务和 workflow.md
  -> knowledge-hook.py 调用 common/knowledge.py 读取 index + status
  -> 将当前 phase、任务、受影响知识资产注入主会话
  -> 主会话按需调用 workflow/knowledge skill

SubagentStart
  -> subagent-context hook 识别 research/implement/check
  -> 注入任务 JSONL、PRD、design、implement 和相关 spec
```

知识 Hook 只做确定性扫描和上下文注入，不会启动另一个 AI，也不会直接改 library。`moluoxixi-knowledge` 负责语义整理；`relations.json` 是机器关系的唯一事实源，记录每个 canonical asset 依赖的一个或多个 sources，运行时据此构建 source-to-assets 反向索引。

### 用法

首次在项目中启用完整工作流和知识库时，在目标 AI 宿主中发送：

```text
请使用 init-project 初始化当前项目的 Moluoxixi 工作流，目标宿主为 Codex。
```

之后的典型路径是：

```text
描述需求
  -> start 判断任务类型
  -> brainstorm 形成 PRD/design/implement
  -> task start
  -> research（需要时）
  -> implement
  -> check
  -> update-spec
  -> 用户确认提交
  -> finish-work
```

资料放入 `.moluoxixi/knowledge/sources/` 后，每轮 Hook 会检查变化。存在待整理 source 时，AI 先运行 `moluoxixi-knowledge`，更新 library、索引和关系账本，再继续主任务。

`init-project` 只在首次接入、增加/重新配置宿主或补装扩展时使用。只使用共享 skills 或 CLI 时可以不运行；直接执行 `moluoxixi init` 只安装原生项目资产，不包含 AIRules 知识扩展。

套装源码位于 [`bundles/moluoxixi`](bundles/moluoxixi)。

## `matt`

适合需要 Matt Pocock 工程方法和效率 skills，并希望复用通用审问和记忆能力的用户。

### 安装

```bash
mkdir -p .agents
cp -R /path/to/dist/matt .agents/
node .agents/matt/install.mjs
node .agents/matt/install.mjs verify
```

### 功能

#### 安装后的资产

`matt` 提供下列 18 个固定版本的工程技能，自动复用 Common 的开发、测试和记忆能力。

#### Skills

| Capability | Skill | 做什么 |
| --- | --- | --- |
| `engineering` | `ask-matt` | 根据当前问题选择适合的 Matt skill 或工作流；这是显式调用的路由器 |
| `engineering` | `code-review` | 从指定基线对改动做 standards 与 spec 双轴审查 |
| `engineering` | `codebase-design` | 用深模块原则改进模块边界、接口和可测试性 |
| `engineering` | `diagnosing-bugs` | 系统诊断疑难 bug、性能问题或回归 |
| `engineering` | `domain-modeling` | 建立或修订领域模型、`CONTEXT.md` 和 ADR |
| `engineering` | `grill-with-docs` | 通过访谈打磨设计，并同步产出 ADR 与词汇文档 |
| `engineering` | `implement` | 按已有 spec 或 tickets 实施工作 |
| `engineering` | `improve-codebase-architecture` | 扫描架构深化机会，生成报告并推进取舍 |
| `engineering` | `prototype` | 用一次性原型回答设计、状态模型或 UI 问题 |
| `engineering` | `research` | 依据一手来源研究，并将结果写入仓库 Markdown |
| `engineering` | `resolving-merge-conflicts` | 处理进行中的 merge/rebase 冲突并运行检查 |
| `engineering` | `setup-matt-pocock-skills` | 首次配置 issue tracker、triage labels 和领域文档布局 |
| `engineering` | `tdd` | 以 red-green-refactor 方式进行测试驱动开发 |
| `engineering` | `to-spec` | 把当前对话整理为 spec，并发布到 issue tracker |
| `engineering` | `to-tickets` | 把计划或 spec 拆成有依赖关系的 tracer-bullet tickets |
| `engineering` | `triage` | 核验并分类 issue/外部 PR，生成 agent-ready brief |
| `engineering` | `wayfinder` | 把超出单次会话的大型工作规划成决策与 ticket 地图 |
| `engineering` | `wizard` | 生成交互式 bash wizard，引导人工完成凭据、控制台或迁移步骤 |

#### 调度方式

`matt` 没有项目级 agent scheduler。AI 宿主根据每个 `SKILL.md` 的 description 发现可用 skill；带有手动调用约束的 skills 不会被保证自动触发。选择不明确时显式要求使用 `ask-matt`，比假设 AIRules 会自动编排更准确。

### 用法

无需运行 `init-project`，直接描述工程目标或显式点名 skill。例如：

```text
请使用 ask-matt 判断这个需求应该走哪条工程工作流。
请使用 diagnosing-bugs 分析这个性能回归的根因。
请把当前方案 to-spec，再用 to-tickets 拆成可并行任务。
请使用 tdd 实现这个行为，最后运行 code-review。
```

一条典型链路是 `setup-matt-pocock-skills -> to-spec -> to-tickets -> implement -> code-review`；单点问题则直接使用对应 skill。任务状态由当前宿主、仓库文档或 issue tracker 管理，已确认的可复用结论可通过项目选定的记忆服务保存。

套装源码位于 [`bundles/matt`](bundles/matt)。

## `trellis`

适合希望使用原生 [Trellis](https://github.com/mindfold-ai/Trellis) 的任务与规范驱动工作流，同时获得 AIRules 共享 skills、MCP、知识库和多 agent 调度的用户。套装自带共享开发能力和自己的项目工作流。

### 安装

```bash
mkdir -p .agents
cp -R /path/to/dist/trellis .agents/
node .agents/trellis/install.mjs
node .agents/trellis/install.mjs verify
```

首次运行 `init-project` 需要 npm 和网络。初始化器在项目的 `.airules/trellis/runtime/` 准备 Trellis CLI，然后写入原生工作流和扩展。

### 本地任务看板

完成项目级 `init-project` 后，从项目根目录运行：

```bash
node .trellis/scripts/airules-dashboard.mjs
```

可加 `--no-open` 只启动服务，或用 `--port 3780` 指定起始端口。入口按需用 npm 获取固定版本 `@terranc/trellis-dashboard@0.1.5`，跳过依赖安装脚本。它是社区看板，只监听本机回环地址，浏览现有任务、PRD、规范和工作日志；不替代 Trellis CLI 或改变套装的任务编排。需要 Node.js 18+、npm 和 Python 3。按 Ctrl+C 停止，不建议转发端口。

已经初始化的项目无需为了看板重跑 `trellis init`。同步新版套装后，可从项目根目录直接运行该套装 `init-project/assets/project-extension/runtime/airules-dashboard.mjs` 的实际路径，或在下次正常执行项目级初始化/配置时取得项目内入口。

### 功能

#### 安装后的资产

| 层级 | 资产 | 作用 |
| --- | --- | --- |
| 项目套装资产 | Trellis CLI、`init-project` | 提供原生 `init/update/upgrade/uninstall/mem/workflow/platforms/channel` 命令 |
| 公共 capability | 直接选择共享工具能力 | 与其它开发套装相同的基础 skills 和 MCP servers |
| 原生项目资产 | `.trellis/workflow.md`、`tasks/`、`spec/`、`scripts/`、`agents/`、宿主配置 | 保存 Plan/Execute/Finish 状态、任务工件、规范和 agent 定义 |
| AIRules 项目扩展 | `.trellis/knowledge/`、知识 runtime、宿主 hook、`trellis-knowledge` | 自动发现 source 变化并维护双向可追踪知识关系 |

#### Skills

原生 Trellis 会按宿主能力把工作流入口投影为 command 或 skill；下表使用统一的 skill 名称说明其职责。

| 来源 | Skill | 做什么 |
| --- | --- | --- |
| 套装入口 | `init-project` | 运行原生 `trellis init`，再补装知识库、README 用法和简体中文任务约定 |
| 项目工作流 | `trellis-start` | 建立开发 session，读取身份、Git、任务和规范并选择工作路径 |
| 项目工作流 | `trellis-brainstorm` | 澄清新功能或复杂需求，创建 PRD、设计和实施计划 |
| 项目工作流 | `trellis-before-dev` | 在写代码前注入适用的项目 coding guidelines |
| 项目工作流 | `trellis-continue` | 读取 phase index 并恢复当前任务 |
| 项目工作流 | `trellis-check` | 执行 spec、lint、类型、测试、复用与跨层一致性检查 |
| 项目工作流 | `trellis-break-loop` | 对重复 bug 做根因分类并建立防复发机制 |
| 项目工作流 | `trellis-update-spec` | 把已经确认的契约和编码约定固化到 `.trellis/spec/` |
| 项目工作流 | `trellis-finish-work` | 核对质量门禁、归档任务并写开发日志 |
| 项目工作流 | `trellis-channel` | 通过 Trellis channel runtime 管理实时多 agent 协作 |
| 项目工作流 | `trellis-session-insight` | 使用 `trellis mem` 检索历史会话中的决定和解决方案 |
| 项目工作流 | `trellis-spec-bootstrap` | 从真实代码建立或刷新项目规范 |
| 项目工作流 | `trellis-meta` | 理解和定制 `.trellis/`、平台 hooks、agents、skills 与 workflow |
| 知识扩展 | `trellis-knowledge` | 整理 `.trellis/knowledge/sources/`，更新 library/index/relations 并确认稳定批次 |

通过 [Common](common/manifest.yaml) 复用项目选定的记忆服务和 Ego Browser 测试能力。

#### Agents、hooks 与调度

| Agent | 职责 | 调度时机 |
| --- | --- | --- |
| `trellis-research` | 研究代码、spec 和技术方案，只向任务 `research/` 写证据 | Plan 阶段或执行前需要外部研究时 |
| `trellis-implement` | 按任务工件实现并运行基本检查 | Execute 阶段 |
| `trellis-check` | 独立检查实现，可修机械问题并重新验证 | implement 之后、提交之前 |

主会话默认按 `trellis-implement -> trellis-check` 派发，research 按需插入。子代理提示首行携带 `Active task`，hook 再按 `JSONL -> prd.md -> design.md -> implement.md -> spec` 注入上下文；implement/check 不能互相或递归派发。`dispatch_mode: inline` 时由主会话直接执行 `trellis-before-dev -> edit -> trellis-check`。

Plan 阶段创建并确认 PRD，复杂任务补齐 design/implement 后 `task.py start`；Execute 阶段实施与检查；Finish 阶段运行 break-loop（需要时）、update-spec、用户确认提交和 finish-work。channel runtime 还可以显式加载 `.trellis/agents/implement.md` 或 `check.md` 作为长驻 worker。

知识调用链与 Moluoxixi 相同，只是根目录和 skill 名不同：宿主事件调用 `knowledge-hook.py`，公共 scanner 计算 source diff、受影响 assets 和关系错误，Hook 注入 `<trellis-knowledge>`；`trellis-knowledge` 再负责实际整理和 acknowledge。

### 用法

首次在项目中启用完整工作流和知识库时发送：

```text
请使用 init-project 初始化当前项目的 Trellis 工作流，开发者名称为 wl，目标宿主为 Codex。
```

日常通过工作流入口推进：

```text
请使用 Trellis 开始处理这个需求：<描述需求>
请使用 Trellis 继续当前任务。
请使用 Trellis 检查当前改动。
请使用 Trellis 完成本次工作。
```

整体链路是“规划（Plan）→ 执行（Execute）→ 完成（Finish）”。资料放在 `.trellis/knowledge/sources/`；Hook 检测到变化后会先路由到 `trellis-knowledge`，修复 library 与关系账本后再进入主任务。

`init-project` 只在首次接入、增加宿主或重新配置时使用。如果只使用该套装的共享 skills/MCP，可以不运行它。

套装源码位于 [`bundles/trellis`](bundles/trellis)。

## `superpowers`

### 安装

```bash
mkdir -p .agents
cp -R /path/to/dist/superpowers .agents/
node .agents/superpowers/install.mjs
node .agents/superpowers/install.mjs verify
```

单独初始化需要 uv、Git、Python 3.12 和网络。详见[使用说明](bundles/superpowers/README.md)。

### 功能

提供官方 Superpowers 工作流的初始化入口和按需运行的 BMAD 研发需求评审。通过 Common 使用项目选定的记忆服务。个人模式也可单独搭配其他工作流。

### 用法

安装后用 `superpowers` 初始化当前项目。需求评审可独立使用 `review-requirements`。配置、团队索引与验证范围见[使用说明](bundles/superpowers/README.md)和[验证记录](bundles/superpowers/VERIFICATION.md)。

## 公共分发机制

共享技能、命令和 MCP 清单位于 [capabilities](capabilities/README.md)。每个套装在 `bundles/<role>/role.yaml` 中选择公共能力并声明自己的入口。五个内置套装都不需要读取其他套装的清单。

请从干净的源码副本构建。打包时按名称排除 `.env`、`.env.*`、`.npmrc`、`*.local`、`.sync` 和常见缓存，保留 `.env.example`、`.env.sample` 和 `.env.template`。打包器不扫描文件内容，分发前请检查模板和其他保留文件。

维护者在已安装仓库依赖的源码目录打包。请用新的输出目录，省略套装名即构建全部五套。构建时联网获取固定提交，也可通过 `--mirrors <目录>` 从 `<目录>/<供应商 ID>` 的 Git 镜像读取。默认产物 `artifacts/dist/` 与 npm CLI 使用的 `dist/` 分开。

```bash
pnpm pack:project lite-workflow
pnpm pack:project --out-dir /path/to/dist
```

每个分发目录都含 `install.mjs` 和兼容名称 `airules-install.mjs`。两个入口逐字节相同，使用包内运行库和固定输入。源码目录没有收齐外部能力，请复制打包后的整个目录。安装和升级共用项目锁，每个套装在 `.airules/<role>.json` 单独记录分发摘要和受管资产。换包后先运行安装命令，再校验。

同一项目可以安装多个套装。内容相同的共享资产在最后一个使用者卸载后才移除。同路径内容不一致时保留现场，例如 Trellis 与 Moluoxixi 的 `init-project`，请为不同初始化流程选择不同项目。已启用知识扩展时，先按所装 `init-project` 的说明卸载扩展，再卸载套装。

### 远程 CLI

以下命令全局安装 CLI。工作流写入指定项目，Hindsight 宿主插件与白名单由当前用户管理。可用 `npx --package moluoxixi-ai-rules airules` 按需运行 CLI。远程安装根据工作流清单获取匹配的资产，首次使用需要 Git 和网络。更新公共层前会检查所有已装工作流声明的兼容范围。

```bash
npm install --global moluoxixi-ai-rules
airules install matt --project . --host codex
airules verify matt --project . --host codex
airules uninstall matt --project . --host codex
```

[宿主适配](hosts/README.md)负责投影。安装器按清单校验并执行[必需脚本](capabilities/agent-orchestration/README.md)，初始化时才按需写入项目规则和钩子。

### Commands

同一条手动命令会在 Claude Code 生成 `.claude/commands/<name>.md`，在 Codex 生成禁止自动调用的 `.agents/skills/<name>/SKILL.md`。命令资源随项目安装，卸载会校验已登记的内容。

## 开发

```bash
npm install
npm test
npm run typecheck
npm run lint:check
```

## 许可证

MIT

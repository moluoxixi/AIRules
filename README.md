# Moluoxixi AIRules

简体中文 | [English](README-en.md)

AIRules 为 AI 宿主分发带版本的能力套装。一个 bundle 按需组合共享 skills、commands、MCP servers、套装 CLI、项目工作流、agents、hooks 和运行时资产。

## 项目安装

七个套装都能独立构建、安装、更新和卸载，支持 **Codex** 和 **Claude Code**。使用独立分发包时，项目只需 Node.js。请从可信发布方取得完整目录。每个分发包的 `README.md` 都包含安装、升级和卸载命令。文件摘要能发现损坏，不能证明发布者身份。以首次安装 LW 为例，在已有项目的根目录运行以下命令。

```bash
mkdir -p .agents
cp -R /path/to/dist/lite-workflow .agents/
node .agents/lite-workflow/install.mjs
```

入口根据文件的真实位置定位项目。首次默认只安装 Codex 并校验。只装 Claude Code 时加 `--host claude`，两端都装用 `--host all`。再次运行会更新本套装已安装的宿主，原先只装 Claude 的项目仍只更新 Claude。追加宿主时两端共用同一版本。

- 校验用 `node .agents/lite-workflow/install.mjs verify`，卸载时将 `verify` 换成 `uninstall`。默认处理本套装已装的全部宿主，指定 `--host codex` 或 `--host claude` 可选择单端。
- 保留分发目录即可离线维护。升级前把旧目录移到项目外备份，再复制完整新目录，避免递归覆盖残留旧文件。升级失败或无法安全判断旧资产归属时，把旧目录放回原位核验或卸载。卸载完毕可手动移走分发目录。
- 安装无需全局 AIRules、npm、Git 或网络，不改项目依赖、用户设置或 PATH。MCP 服务需另行准备。工作流初始化和 Python 工具各有独立的运行条件。

| 资产 | Codex | Claude Code |
| --- | --- | --- |
| 技能 | `.agents/skills/` | `.claude/skills/` |
| 手动命令 | `.agents/skills/<name>/` | `.claude/commands/` |
| 角色 | `.codex/agents/*.toml` | `.claude/agents/*.md` |
| MCP | `.codex/config.toml` | `.mcp.json` |
| 项目规则 | `AGENTS.md` | `CLAUDE.md` |
| 工作流钩子 | `.codex/hooks.json` | `.claude/settings.json` |

规则和钩子由套装的项目初始化步骤按需生成。Trellis 和 Moluoxixi 的原生初始化器会生成通用 `AGENTS.md`。只选 Claude Code 时，AIRules 把规则扩展写入 `CLAUDE.md`，不会创建 `.codex/`。

按照宿主提示信任项目并启用 MCP。项目配置只登记连接方式。外部服务、运行依赖与数据目录各有自己的生命周期。配置可能包含本机绝对路径，提交项目文件前先检查。

`.airules/<role>.json` 记录受管文件和配置摘要。重复安装用于更新，已有同名冲突或本地改动会中止操作。卸载保留共用资产、个人配置和独立初始化生成的任务、知识、工作流与运行缓存。

## `lite-workflow`

用 `$requirement-flow` 请 Codex 生成只读业务地图。点开功能查产品原文、实现和各端验证结果。用 `$requirement-task` 找回任务采用的版本和下一步。需要讨论、设计或实现时，调用 [`$lite-workflow`](bundles/lite-workflow/skills/lite-workflow/SKILL.md)。项目负责人按需协调九个专业岗位。你决定需求归属、验收用例、开发方案与开工范围、归档对象。技术方案可独立评审、选定和归档，以后再开发。

[查看 LW 协作架构图](bundles/lite-workflow/README.md#协作架构)，了解九个岗位如何交接，以及方案评审和开工授权分别发生在哪一步。

### 安装

LW 0.25.0 为试用版。

```bash
mkdir -p .agents
cp -R /path/to/dist/lite-workflow .agents/
node .agents/lite-workflow/install.mjs
node .agents/lite-workflow/install.mjs verify
```

LW 默认提供 37 个技能、9 个 Agent 和 2 个手动命令。加 `--extensions` 可选装 `code-review` 和 `test-design`。已装 Matt 时请使用默认 LW，两套的 `code-review` 内容不同。用 [compose-agents](capabilities/agent-orchestration/skills/compose-agents/SKILL.md) 给当前项目扩展专业技能。同一份 `SKILL.md` 的 YAML 头决定哪些岗位在什么场景使用，正文保存方法。安装后可[在项目内离线更新](bundles/lite-workflow/authoring/README.md#给已安装的项目扩展能力)。Claude Code 提供项目技能、角色、手动命令与只读核对。正式接入、人工审批和独立审核凭据仍须由 Codex 桌面会话核实。

### 功能

地图展示项目、需求、功能、实现和任务五个视角。点进一条需求，可以分开看状态机、前后端逻辑闭环和各端的实测记录。两项审核中有一项未通过，就暂停相关开发。

LW 随包提供四份官方 Ponytail 技能文本。Codex 研发任务优先复用核验通过的已有插件，未安装插件时按需读取包内文本。尊重关闭选择，不代装或升级插件。前端、后端和界面检查按需调用。只有明确接入时才核对工作根和项目配置。用 `lw-experience` 显式提炼选定任务的经验。

### 用法

在项目目录中对 Codex 说“用 $requirement-flow 只读查看我选的资料，告诉我目前卡在哪，点开能看到依据”。想继续上次的任务，可以说“用 $requirement-task 查上次采用的版本，告诉我还差哪一步”。

[首次使用](bundles/lite-workflow/README.md) · [验证范围](bundles/lite-workflow/VERIFICATION.md) · [本地进度](bundles/lite-workflow/NEXT.md)

## `general`

适合需要跨会话记忆、编写技能和整理文档的用户。其他套装可以直接选用同一组公共能力，无须先装 general。

### 安装

```bash
mkdir -p .agents
cp -R /path/to/dist/general .agents/
node .agents/general/airules-install.mjs
node .agents/general/airules-install.mjs verify
```

### 功能

`general` 选择 `common`，提供四项 skills 和 Hindsight 记忆 MCP：

| Skill | 做什么 |
| --- | --- |
| `hindsight-memory` | 按项目回忆和保存已确认的信息，连接记忆可视化 |
| `hindsight-docs` | 查询 Hindsight API、部署和高级配置文档 |
| `create-skill` | 创建或修订可复用的 agent skill |
| `spec-organization` | 整理文档目录、索引和链接 |

Hindsight MCP 默认连接 `http://localhost:8888/mcp/`。官方控制台默认位于 `http://localhost:9999`，可查看记忆事实、来源文档和实体关系图。已有 API 可单独启动控制台；首次部署可使用随 skill 分发的 Docker Compose，模型配置和数据分别保存在用户配置目录与持久化卷中。步骤见 [记忆可视化](capabilities/common/skills/hindsight-memory/references/visualization.md)。

`development`、`moluoxixi`、`trellis` 和 `matt` 都在本套装清单中选择 `common`。每套都能独立构建和安装，直接复用[同一份公共能力](capabilities/README.md#套装组合)。

### 用法

直接在宿主中描述目标或点名 skill：

```text
请整理这个项目的文档目录、索引和链接。
请记住我们已确认的结论、理由和下一步验证条件。
回忆这个项目之前的决定，并核对是否仍适用。
打开当前项目的记忆可视化，查看事实和实体关系图。
```

不同套装使用同一 Hindsight 服务和项目 bank，复用已确认的记忆。使用记忆前按上述部署说明启动服务并验证读写。

## `development`

`development` 提供 `common`、`coding`、`productivity` 和 `frontend`。`matt`、`moluoxixi`、`trellis` 各自声明这四组能力。`matt` 另选 `engineering`，Moluoxixi 和 Trellis 使用各自的工程工作流。

### 安装

```bash
mkdir -p .agents
cp -R /path/to/dist/development .agents/
node .agents/development/airules-install.mjs
node .agents/development/airules-install.mjs verify
```

### 功能

```text
general       → common
development   → common + coding + productivity + frontend
matt          → common + coding + productivity + frontend + engineering
moluoxixi     → common + coding + productivity + frontend
trellis       → common + coding + productivity + frontend
```

这个套装无需项目初始化。具体能力与复用方式见 [Development](bundles/development/README.md)。

### 用法

```text
请使用 grilling 审问这个开发计划，明确取舍和验证条件。
请使用 frontend-design 设计这个界面，并用 Playwright 检查效果。
```

新增套装时，在 `role.yaml` 中使用 `schema_version: 2` 和 `extends_roles: []`。用 `provides.capabilities` 明确列出所需能力。构建时只需保留选中套装、本仓库公共工具及相应的公共能力目录。

## `moluoxixi`

适合希望获得完整 AI 开发流程，同时需要 Moluoxixi 原生 CLI、项目知识库、多领域 skills 和可控多 agent 调度的用户。套装自带共享开发能力和自己的项目工作流。

### 安装

```bash
mkdir -p .agents
cp -R /path/to/dist/moluoxixi .agents/
node .agents/moluoxixi/airules-install.mjs
node .agents/moluoxixi/airules-install.mjs verify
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
| `common` | `create-skill` | 创建或修订可复用的 agent skill |
| `common` | `spec-organization` | 重组 spec 目录、命名、索引和链接 |
| `common` | `hindsight-memory` | 通过 MCP 按项目保存和检索跨会话记忆 |
| `common` | `hindsight-docs` | 查询 Hindsight API、部署和高级配置文档 |
| `frontend` | `frontend-design` | 为新 UI 或现有界面重塑提供有明确审美方向的设计指导 |
| `productivity` | `grill-me` | 启动严格访谈，把模糊想法推进到可执行方案 |
| `productivity` | `grilling` | 压力测试计划、决策或设计中的薄弱假设 |
| `productivity` | `handoff` | 把当前对话压缩为下一位 agent 可接手的交接文档 |
| `productivity` | `teach` | 在当前仓库中进行可跨会话记录状态的教学 |
| `productivity` | `to-questionnaire` | 把 agent 无法独立回答的决策转成给知情人的问卷 |
| `productivity` | `wait-what` | 用更直接的技术英语重新解释未被理解的内容 |
| `productivity` | `writing-for-agents` | 编写供 agent 消费的 skills、`AGENTS.md` 和 `CLAUDE.md` |

共享工具由 [Development](bundles/development/README.md) 集中维护，工程实施和审查由下述 Moluoxixi 工作流负责。

`common` capability 配置 Hindsight HTTP 记忆 MCP，默认连接 `http://localhost:8888/mcp/`；服务启动和模型配置见 [Common](capabilities/common/README.md)。`coding` capability 安装 CodeGraph、Context7、Sequential Thinking MCP，用于代码关系探索、库文档查询和结构化推理；`frontend` capability 安装 Playwright MCP，用于浏览器检查与自动化。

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
node .agents/matt/airules-install.mjs
node .agents/matt/airules-install.mjs verify
```

### 功能

#### 安装后的资产

`matt` 直接选择四组共享开发能力和 `engineering`，使用 Matt skills 组织工程工作，无需项目初始化。共享 skills 以及 Hindsight、CodeGraph、Context7、Sequential Thinking 和 Playwright MCP 随套装安装。工程和效率 skills 固定上游版本；Hindsight 项目 bank 与其它套装共用，控制台部署见 [记忆可视化](capabilities/common/skills/hindsight-memory/references/visualization.md)。

#### Skills

| Capability | Skill | 做什么 |
| --- | --- | --- |
| `common` | `create-skill` | 创建或修订可复用的 agent skill |
| `common` | `spec-organization` | 整理文档目录、索引和链接 |
| `common` | `hindsight-memory` | 保存和检索项目记忆，连接官方可视化控制台 |
| `common` | `hindsight-docs` | 查询 Hindsight API 和部署文档 |
| `frontend` | `frontend-design` | 为新 UI 和界面改造提供视觉设计指导 |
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
| `productivity` | `grill-me` | 启动严格访谈，把模糊计划推进到可执行状态 |
| `productivity` | `grilling` | 压力测试计划、决策或设计 |
| `productivity` | `handoff` | 生成下一位 agent 可直接接手的交接文档 |
| `productivity` | `teach` | 在仓库中进行可记录进度的跨会话教学 |
| `productivity` | `to-questionnaire` | 把未决问题转成面向知情人的问卷 |
| `productivity` | `wait-what` | 重新解释没有被理解的信息 |
| `productivity` | `writing-for-agents` | 编写 agent 消费的文档和 skills |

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

一条典型链路是 `setup-matt-pocock-skills -> to-spec -> to-tickets -> implement -> code-review`；单点问题则直接使用对应 skill。任务状态由当前宿主、仓库文档或 issue tracker 管理，已确认的可复用结论可通过 `hindsight-memory` 保存。

套装源码位于 [`bundles/matt`](bundles/matt)。

## `trellis`

适合希望使用原生 [Trellis](https://github.com/mindfold-ai/Trellis) 的任务与规范驱动工作流，同时获得 AIRules 共享 skills、MCP、知识库和多 agent 调度的用户。套装自带共享开发能力和自己的项目工作流。

### 安装

```bash
mkdir -p .agents
cp -R /path/to/dist/trellis .agents/
node .agents/trellis/airules-install.mjs
node .agents/trellis/airules-install.mjs verify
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
| `common` | `create-skill` | 创建或修订可复用的 agent skill |
| `common` | `spec-organization` | 重组项目 specification 文档及索引 |
| `common` | `hindsight-memory` | 通过 MCP 按项目保存和检索跨会话记忆 |
| `common` | `hindsight-docs` | 查询 Hindsight API、部署和高级配置文档 |
| `frontend` | `frontend-design` | 指导有明确视觉方向的前端设计与重塑 |
| `productivity` | `grill-me` | 启动严格需求访谈 |
| `productivity` | `grilling` | 压力测试计划、决策或设计 |
| `productivity` | `handoff` | 生成跨 agent 交接文档 |
| `productivity` | `teach` | 进行可记录进度的跨会话教学 |
| `productivity` | `to-questionnaire` | 把未决问题转成问卷 |
| `productivity` | `wait-what` | 重新解释未被理解的内容 |
| `productivity` | `writing-for-agents` | 编写 agent 文档与 skills |

共享工具由 [Development](bundles/development/README.md) 集中维护，工程实施和审查由下述 Trellis 工作流负责。

Trellis 同样配置 Hindsight、CodeGraph、Context7、Sequential Thinking 和 Playwright MCP；套装自有 MCP 清单为空，实际 MCP 来自 `common`、`coding` 与 `frontend` capabilities。Hindsight 服务的运行要求见 [Common](capabilities/common/README.md)。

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

## `memory-superpowers`

### 安装

```bash
mkdir -p .agents
cp -R /path/to/dist/memory-superpowers .agents/
node .agents/memory-superpowers/airules-install.mjs
node .agents/memory-superpowers/airules-install.mjs verify
```

单独初始化需要 uv、Git、Python 3.12 和网络。详见[使用说明](bundles/memory-superpowers/README.md)。

### 功能

提供项目独立的本地 Basic Memory、官方 Superpowers 技能，以及按需安装的 BMAD 研发需求评审入口。不继承 general/development 的工具，也不安装额外插件或 hooks。

### 用法

安装套装后，对每个目标项目执行 `memory-superpowers` 初始化；需求评审可独立使用 `review-requirements`。配置、团队索引和验证范围见[使用说明](bundles/memory-superpowers/README.md)与[验证记录](bundles/memory-superpowers/VERIFICATION.md)。宿主文件投影和 MCP 协议测试不等于真实聊天验收。

## 公共分发机制

共享技能、命令和 MCP 清单位于 [capabilities](capabilities/README.md)。每个套装在 `bundles/<role>/role.yaml` 中选择公共能力并声明自己的入口。七个内置套装都不需要读取其他套装的清单。

请从干净的源码副本构建。打包时按名称排除 `.env`、`.env.*`、`.npmrc`、`*.local`、`.sync` 和常见缓存，保留 `.env.example`、`.env.sample` 和 `.env.template`。打包器不扫描文件内容，分发前请检查模板和其他保留文件。

维护者在已安装仓库依赖的源码目录打包。请用新的输出目录，省略套装名即构建全部七套。构建时联网获取固定提交，也可通过 `--mirrors <目录>` 从 `<目录>/<供应商 ID>` 的 Git 镜像读取。默认产物 `artifacts/dist/` 与 npm CLI 使用的 `dist/` 分开。

```bash
pnpm pack:project lite-workflow
pnpm pack:project --out-dir /path/to/dist
```

每个分发目录都含 `install.mjs` 和兼容名称 `airules-install.mjs`。两个入口逐字节相同，使用包内运行库和固定输入。源码目录没有收齐外部能力，请复制打包后的整个目录。安装和升级共用项目锁，每个套装在 `.airules/<role>.json` 单独记录分发摘要和受管资产。换包后先运行安装命令，再校验。

同一项目可以安装多个套装。内容相同的共享资产在最后一个使用者卸载后才移除。同路径内容不一致时保留现场，例如 Trellis 与 Moluoxixi 的 `init-project`，请为不同初始化流程选择不同项目。已启用知识扩展时，先按所装 `init-project` 的说明卸载扩展，再卸载套装。

### 兼容原有远程 CLI

使用原有远程渠道时，选用与远程套装配套、支持 `--project` 和必需脚本的安装器。CLI 安装默认选择两端，建议明确指定宿主。LW 0.25.0 还需要支持 `read_only_agents` 的安装器。旧 CLI 无法识别时，可使用本版的独立分发包。

```bash
npm install --global moluoxixi-ai-rules
airules install development --project . --host codex
airules verify development --project . --host codex
airules uninstall development --project . --host codex
```

[平台配置](hosts/README.md)限定可用的宿主。适配层把同一份技能、手动命令、角色和 MCP 定义生成到各自的项目目录。工作流套装在用户发起初始化时才写项目规则和钩子。单纯安装 LW 不会改写规则或项目配置。

套装可以在 `installation.project.required_scripts` 声明[安装必需脚本](capabilities/agent-orchestration/README.md)。安装器验证脚本摘要，按顺序执行，失败时保留原安装。指定 `retain: true` 的脚本随项目交付。未声明的套装沿用原流程。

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

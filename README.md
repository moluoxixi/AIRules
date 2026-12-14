# Moluoxixi AIRules

简体中文 | [English](README-en.md)

AIRules 为 AI 宿主分发带版本的能力套装。一个 bundle 按需组合共享 skills、commands、MCP servers、套装 CLI、项目工作流、agents、hooks 和运行时资产。

源码目录由 `roles/` 更名为 `bundles/`：这里的一项是一套可安装的能力套装，内部 Agent 再按职责分工。为兼容现有清单和工具，`role.yaml`、`role_id`、`extends_roles`、`role-assets` 及 CLI 参数继续使用原名称；用户级套装的缓存仍位于 `~/.moluoxixi/roles/<name>`。

已有安装请先运行 `npm install --global moluoxixi-ai-rules@latest` 更新安装器，再按下文对应套装的当前名称执行安装或同步命令。新版优先读取 `bundles/`，同时兼容固定旧版本中的 `roles/`；旧安装器无法识别新的源码布局。

按套装选择安装范围。

- `airules install <role> --project <dir>` 将项目级套装安装在指定的已有项目内。LW 0.19.0 候选版必须指定项目目录。

- `airules install <role>` 安装用户级资产：拉取固定版本的 vendor、组合 capabilities、把 skills 投影到 `~/.agents/skills`、按宿主分发 commands、合并宿主 MCP 配置，并安装套装声明的 CLI package。
- `init-project` 安装项目级资产：调用套装原生 CLI，在当前仓库生成 `.moluoxixi/` 或 `.trellis/`，再补装 AIRules 的知识库和中文兼容扩展。

AIRules 安装器负责用户级 package setup、资产分发和受管 skills/commands/MCP 校验，但不调度 agents。计划、执行与协作由宿主按所选能力安排，部分套装另提供项目工作流。

## `lite-workflow`

用 `$requirement-flow` 请 Codex 生成只读业务地图。点开功能查产品原文、实现和各端验证结果。用 `$requirement-task` 找回任务采用的版本和下一步。要开发时用 [`$lite-workflow`](bundles/lite-workflow/skills/lite-workflow/SKILL.md) 调度八个角色，由你决定需求归属、验收用例、开发方案与开工范围、归档对象。

### 安装

LW 0.19.0 是本地候选版。等安装器和远程套装都支持项目安装后，先确认 `airules --help` 列出 `--project`，再在目标项目根目录运行以下命令。旧版安装器可能把 LW 装到用户目录。

```bash
airules install lite-workflow --project . --host codex
airules verify lite-workflow --project . --host codex
```

项目的 `.agents/skills/` 包含 17 个技能和手动入口 `lw-experience`，`.codex/agents/` 包含 8 个角色，`.airules/lite-workflow.json` 记录安装文件。再次运行安装命令即可更新。要移除当前副本，运行 `airules uninstall lite-workflow --project .`。项目资料和用户配置都会保留。

### 功能

地图展示项目、需求、功能、实现和任务五个视角。点进一条需求，可以分开看状态机、前后端逻辑闭环和各端的实测记录。两项审核中有一项未通过，就暂停相关开发。

研发时可按需读取已安装且核验通过的官方 Ponytail，保留用户的禁用选择。LW 不安装或升级插件。前端、后端和界面检查按需调用。只有明确接入时才核对工作根和项目配置。用 `lw-experience` 显式提炼选定任务的经验。

### 用法

在项目目录中对 Codex 说“用 $requirement-flow 只读查看我选的资料，告诉我目前卡在哪，点开能看到依据”。想继续上次的任务，可以说“用 $requirement-task 查上次采用的版本，告诉我还差哪一步”。

[首次使用](bundles/lite-workflow/README.md) · [验证范围](bundles/lite-workflow/VERIFICATION.md) · [本地进度](bundles/lite-workflow/NEXT.md)

## `general`

适合需要跨会话记忆、skill 编写和文档整理的用户，也是开发套装共享的基础套装。

### 安装

```bash
npm install --global moluoxixi-ai-rules
airules install general --host all
airules verify general --host all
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

开发模板 `development` 通过 `extends_roles: [general]` 继承这些通用能力；`moluoxixi`、`trellis` 和 `matt` 再统一继承 `development`。安装开发套装时会一并安装。声明与规则见 [General](bundles/general/README.md) 和 [套装继承](capabilities/README.md#套装继承)。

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

开发通用模板，在 `general` 的记忆和文档能力之上集中提供 `coding`、`productivity` 和 `frontend`。`matt`、`moluoxixi`、`trellis` 都使用 `extends_roles: [development]`，获得相同的基础 skills 和 MCP。`engineering` 由 `matt` 单独选择；Moluoxixi 和 Trellis 使用各自的工程工作流。

### 安装

```bash
npm install --global moluoxixi-ai-rules
airules install development --host all
airules verify development --host all
```

### 功能

```text
general
└── development
    ├── matt
    ├── moluoxixi
    └── trellis
```

模板可独立安装，无需项目初始化。具体套装保留自身的 CLI、工作流和初始化入口；新增共享开发能力只需更新模板。完整能力与继承规则见 [Development](bundles/development/README.md)。

### 用法

```text
请使用 grilling 审问这个开发计划，明确取舍和验证条件。
请使用 frontend-design 设计这个界面，并用 Playwright 检查效果。
```

新增开发套装时，在其 `role.yaml` 中使用 `schema_version: 2`，声明 `extends_roles: [development]` 和 `provides.capabilities: []`；附加共享能力可在自身声明中追加。v2 支持多个父套装，重复祖先和能力自动去重，配置冲突时直接报错。

## `moluoxixi`

适合希望获得完整 AI 开发流程，同时需要 Moluoxixi 原生 CLI、项目知识库、多领域 skills 和可控多 agent 调度的用户。继承 `development` 的全部共享开发能力，再提供自己的项目工作流。

### 安装

```bash
npm install --global moluoxixi-ai-rules
airules install moluoxixi --host all
airules verify moluoxixi --host all
```

`airules install moluoxixi` 会自动安装 Moluoxixi core 和全局 CLI，可用两个命令名：

```bash
moluoxixi --version
ml --version
```

只有在不安装完整套装、或需要单独修复 CLI 时，才需要直接安装套装包：

```bash
npm install --global @moluoxixi/airules-moluoxixi-cli
```

### 功能

#### 安装后的资产

| 层级 | 资产 | 作用 |
| --- | --- | --- |
| 用户级套装资产 | Moluoxixi core、`moluoxixi`/`ml` CLI、`init-project` | 提供原生项目初始化、更新、任务、memory、workflow 和 channel 命令 |
| 公共 capability | 从 `development` 继承共享工具能力 | 组合通用 skills、效率 skills、前端 skills 和 MCP servers |
| 原生项目资产 | `.moluoxixi/workflow.md`、`tasks/`、`spec/`、`scripts/`、`agents/`、宿主配置 | 保存工作流状态、任务工件、项目规范和 agent 定义 |
| AIRules 项目扩展 | `.moluoxixi/knowledge/`、知识 runtime、宿主 knowledge hook、`moluoxixi-knowledge` | 检测 source 变化，维护可追踪的项目知识库 |

共享 skills 以 `~/.agents/skills` 为 canonical 目录。能够直接发现该目录的宿主不会再复制一份；需要私有 skill 目录的宿主由 AIRules 建立受管投影。

#### Skills

项目工作流入口会按宿主能力生成为 slash command 或可发现 skill；下表使用统一的逻辑名称。

| 来源 | Skill | 做什么 |
| --- | --- | --- |
| 套装入口 | `init-project` | 调用已安装的 Moluoxixi CLI 初始化当前项目，再安装知识库、宿主 hooks 和中文任务约定 |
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
npm install --global moluoxixi-ai-rules
airules install matt --host all
airules verify matt --host all
```

### 功能

#### 安装后的资产

`matt` 继承 `development` 的基础开发能力，再单独选择 `engineering`，使用 Matt skills 组织工程工作，无需项目初始化。共享 skills 以及 Hindsight、CodeGraph、Context7、Sequential Thinking 和 Playwright MCP 随套装安装。工程和效率 skills 固定上游版本；Hindsight 项目 bank 与其它套装共用，控制台部署见 [记忆可视化](capabilities/common/skills/hindsight-memory/references/visualization.md)。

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

适合希望使用原生 [Trellis](https://github.com/mindfold-ai/Trellis) 的任务与规范驱动工作流，同时获得 AIRules 共享 skills、MCP、知识库和多 agent 调度的用户。继承 `development` 的全部共享开发能力，再提供自己的项目工作流。

### 安装

```bash
npm install --global moluoxixi-ai-rules
airules install trellis --host all
airules verify trellis --host all
trellis --version
```

`airules install trellis` 会安装 Trellis CLI 和用户级能力，但不会自动修改任何项目；项目级工作流由下一步的 `init-project` 创建。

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
| 用户级套装资产 | Trellis CLI、`init-project` | 提供原生 `init/update/upgrade/uninstall/mem/workflow/platforms/channel` 命令 |
| 公共 capability | 从 `development` 继承共享工具能力 | 与其它开发套装相同的基础 skills 和 MCP servers |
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

实验性套装，支持 Codex、Claude Code、Cursor。套装进入远程分发源后，使用 `airules install memory-superpowers --host codex` 安装，并通过 `airules verify memory-superpowers --host codex` 校验。需要 uv、Git 和 Python 3.12；首次初始化需要联网下载固定版本依赖。完整命令与宿主参数见[使用说明](bundles/memory-superpowers/README.md)。

### 功能

提供项目独立的本地 Basic Memory、官方 Superpowers 技能，以及按需安装的 BMAD 研发需求评审入口。不继承 general/development 的工具，也不安装额外插件或 hooks。

### 用法

安装套装后，对每个目标项目执行 `memory-superpowers` 初始化；需求评审可独立使用 `review-requirements`。配置、团队索引和验证范围见[使用说明](bundles/memory-superpowers/README.md)与[验证记录](bundles/memory-superpowers/VERIFICATION.md)。宿主文件投影和 MCP 协议测试不等于真实聊天验收。

## 公共分发机制

共享 skills、commands、MCP 清单和供应商声明按能力集中在 `capabilities/<能力>/`，例如 `capabilities/common/skills/`。每个能力目录是纯数据目录，包含 `capability.yaml`、所需资产和文档；套装在 v2 `role.yaml` 的 `provides.capabilities` 中选择 capability，把自身安装设置放在 `installation`。运行时加载器位于 `scripts/lib/capabilities.ts`，负责按声明顺序组合 vendor，合并兼容投影、去重完全相同的 projection，并拒绝来源或目标冲突。目录结构与完整映射见 [capabilities/README.md](capabilities/README.md)。

v2 套装通过 `extends_roles` 组合多个父模板的共享能力，再加入自身能力。遍历遵循父套装声明顺序，重复祖先和 capability 只处理一次；同名 skill 或 MCP 只有来源和有效配置一致时才去重，冲突、缺失父套装与循环继承会报错。继承只读取 `provides.capabilities`，私有资产、role vendor、宿主和 CLI packages 使用所选套装的 `installation`。校验通过后才执行 setup 和提交受管资产；外部 setup 的环境变化以及不同名称 skill 的语义重复仍需人工判断。v1 与旧模块继续兼容单继承。规则见 [套装继承](capabilities/README.md#套装继承)。

宿主目录、别名、skills 投影开关、commands 投影方式和 MCP 格式统一声明在 [hosts/hosts.yaml](hosts/hosts.yaml)。`scripts/lib/hosts.ts` 负责加载、校验和路径解析，声明类型放在 `scripts/lib/types/`。新增宿主只需更新 YAML；字段与维护说明见 [hosts/README.md](hosts/README.md)。

分发链路为：

```mermaid
flowchart TD
  A["用户运行 airules install"] --> B["组合套装与 capabilities"]
  B --> C["拉取固定版本的 vendor"]
  C --> D["暂存、校验与 setup"]
  D --> S["普通 skills"]
  D --> Q["vendor/commands"]
  D --> M["MCP 清单"]
  S --> G["共享 ~/.agents/skills"]
  G --> H["宿主 skill 投影"]
  Q --> N{"已确认支持原生命令？"}
  N -->|是| NC["宿主 commands"]
  N -->|否| FS["宿主私有 Skill"]
  M --> MC["合并宿主 MCP 配置"]
  H --> V["校验受管资产"]
  NC --> V
  FS --> V
  MC --> V
```

当前安装套装的受管 shared layer 会替换上一套装 不再需要的受管链接，因此多个套装共用同一个用户级环境。用户已有的同名 MCP 配置优先保留。`airules verify` 检查受管 skills、commands、宿主 links 和 MCP server 名称，不检查项目初始化器生成的 agents/hooks；后者应通过套装工作流自身的检查完成。

### Commands

套装的 command 源默认放在 `bundles/<role>/commands/`；v2 `role.yaml` 可通过 `installation.assets.commands` 改为套装内的其他相对路径。支持单文件和带资源的目录两种形式，名称来自文件名或目录名：

```text
bundles/example/commands/review.md
bundles/example/commands/release/COMMAND.md
bundles/example/commands/release/references/checklist.md
```

名称总长度为 1–64 个字符，只使用小写字母、数字和单个分隔短横线，不能以短横线开头或结尾；frontmatter 中的 `name` 如有填写，必须与路径名称一致。不同子目录中的同名命令会报冲突；命令包中的 `SKILL.md` 保留给生成的回退入口，不可作为源文件。

共享 capability 可在 `capability.yaml` 中声明以下投影，`source_dir` 相对该 capability 目录：

```yaml
role_projections:
  - kind: commands
    source_dir: commands
```

安装器将源文件独立暂存到 `vendor/commands`。Claude、Cursor、OpenCode、Qoder 和 TRAE CN 输出原生 command；Codex 输出到 `~/.codex/skills/<name>/`，其余宿主回退到各自的私有 skills 目录。command 及其回退 Skill 均不进入共享 `~/.agents/skills`。完整路径见[宿主映射](hosts/README.md#commands-投影)。

源文件可写 YAML frontmatter；`description` 缺失或仅含空白时自动补默认说明，已有非空说明保留。回退 Skill 的 `SKILL.md` 使用路径名称，并设置 `disable-model-invocation: true`、`user-invocable: true`；`agents/openai.yaml` 另设 `policy.allow_implicit_invocation: false`。后者是 Codex 的策略字段，不能保证其他宿主识别。Claude 原生命令也设置 `disable-model-invocation: true`。尚未确认手动调用限制的宿主会收到警告；生成这些字段不等于宿主已强制禁止隐式调用。普通 skills 保持原来的调用策略。

带资源的命令在正文中用 `{{COMMAND_DIR}}` 引用自己的文件，例如 `{{COMMAND_DIR}}/references/checklist.md`。安装时，原生命令替换为 `<宿主目录>/.airules-command-assets/<name>`，回退 Skill 替换为自身目录。`$ARGUMENTS` 原样保留，是否展开取决于宿主；回退 Skill 不保证自动替换参数。

同步只更新或清理 AIRules 自己生成且未被修改的 command 文件；同名非受管文件或用户修改过的文件会保留并报错。`verify` 验证生成文件和资源，不执行命令，也不代表已在宿主聊天中完成调用验收。

## 开发

```bash
npm install
npm test
npm run typecheck
npm run lint:check
```

## 许可证

MIT

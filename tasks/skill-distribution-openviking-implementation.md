# AIRules 技能分发与 OpenViking 接入实施提示词

状态：待实施。2026-12-09 经用户确认，**不整体替换 AIRules**；分别验证 Vercel Skills 分发复用与 OpenViking 可选知识/上下文后端。本文档提交不代表实现或验收通过。实施交付后交给 [独立审核](skill-distribution-openviking-review.md)。

## 一、目标和边界

AIRules 是面向个人用户的本地 AI 能力套装分发工具，不是多租户 Agent 平台。优先复用成熟实现，减少真实维护成本，保持现有能力和用户使用方式；不能为了接入工具而增加一套重复的安装、权限、编排、知识系统。

- AIRules 保留 Bundles / Capabilities 声明、继承与组合、版本约束、统一安装/更新/校验/卸载入口，以及必要的宿主适配、MCP/CLI setup 和冲突保护。
- Agents、Commands、Hooks 保持各宿主原生机制，不改为通过 OpenViking 执行，不覆盖用户配置。
- 默认保持现有行为；Vercel Skills 与 OpenViking 必须分别验收、可独立采用或拒绝。只有真实等价、复杂度下降且安全回退成立才替换相应内部模块；不能为了完成任务而强行切换。
- OpenViking 是可选知识、检索及上下文后端，不是 Skill/MCP 执行器或包管理器。涉及本地脚本、CLI、宿主语义、实时工作区的技能保留本地完整目录及原生发现机制；远程检索只能辅助。
- Hindsight 暂保留，不默认双写或迁移用户记忆。Lite Workflow 的需求、任务、项目模型、原始证据、状态、阅读器及 Ponytail 原生集成保持权威和本地可用；不得把业务状态替换成生成的摘要。
- 不修改远端、真实用户级配置或上传私人项目资料；所有实施和验证使用隔离工作树、临时 HOME/USERPROFILE、npm prefix、Git 配置、项目、服务数据目录及合成测试资料。需要外部模型/embedding 时单独明确范围、凭据和数据外发授权。默认不启动会自动捕获真实会话的插件。

### 已确认的目标架构（2026-12-10）

![AIRules 目标架构](skill-distribution-openviking-architecture.svg)

[查看独立 SVG](skill-distribution-openviking-architecture.svg)。本图为用户确认的目标架构与验证边界，不是已实现状态；图中套装、宿主是当前示意，实际范围以动态声明和真实支持矩阵为准。保持五层职责，不把示意图误解为必须新增五层代码或通用适配框架。

| 层级 | 职责与边界 |
| --- | --- |
| 用户入口层 | AIRules CLI 统一选择套装、安装/升级、校验与卸载，不要求用户另学一套管理流程。 |
| 能力声明层 | Bundles 组合 Capabilities；保持现有声明、继承与来源机制，不硬编码套装与能力。 |
| 核心管理层 | AIRules 掌控能力解析、版本约束、安装投影与 setup、安全校验及回退。 |
| 组件适配层 | Vercel Skills 是分发候选，现有安装器为默认实现和回退保障；MCP/CLI、Agents、Commands、Hooks 保持必要的原生资产适配；OpenViking 按需接入知识、技能辅助检索及上下文，Hindsight 暂保留。 |
| 本地宿主层 | Codex、Claude Code、OpenCode 等按各自支持范围原生发现和执行能力；本地项目、工作流、需求、任务、证据及用户数据保持本地可用。 |

设计原则（实施和审核的共同约束）：

- **可插拔**：仅当 Vercel Skills 等价性、维护收益与回退实测均成立，才建议替换相应分发实现；验证失败继续使用现有实现。不要求为了可插拔新建万能适配层。
- **可选接入**：不安装或不启动 OpenViking，也能完整使用 AIRules 的既有能力；A/B 两项独立决策，按需启用，不能让知识服务成为普通安装或本地技能执行的必要依赖。
- **不重复建设**：复用成熟组件及官方公开接口，不自建知识库、向量检索、Agent 执行引擎或重复的安装/权限系统。
- **本地优先**：本地执行型 Skills、项目文件及业务数据保持完整；尊重宿主原生发现、工具执行和授权边界。
- **单一事实来源**：既有版本声明、技能源资产、项目业务状态及原始证据各自保持权威；检索副本可重建且可追溯，不自动双写记忆，不允许知识索引覆盖源数据。

图中实线为保留机制，紫色虚线为候选复用组件，灰色虚线为按需模块；知识/记忆连线表示可选的运行时访问关系，而非安装或执行依赖。任何超出已确认架构的实质变更、默认启用、记忆迁移或发布，均需单独说明并取得授权。

## 二、固定真实基线并盘点全部资产

先读 AGENTS.md、README.md、[能力声明](../capabilities/README.md)、hosts/README.md、安装/验证源码及测试，记录执行时 origin/main 完整 SHA、时间、环境和依赖版本。初始研究基线为 [214e30c](https://github.com/moluoxixi/AIRules/commit/214e30ccab7d6fc67a4a7fb717fcf254d009b12d)，OpenViking 初始参考 [a5ccb22](https://github.com/volcengine/OpenViking/tree/a5ccb222cdc2920901909f2f9a81138a2139654e) 的 [官方迁移说明](https://github.com/volcengine/OpenViking/blob/a5ccb222cdc2920901909f2f9a81138a2139654e/examples/skills/openviking-skills/SKILL.md) 与 [解析器](https://github.com/volcengine/OpenViking/blob/a5ccb222cdc2920901909f2f9a81138a2139654e/openviking/core/skill_loader.py)。复核最新官方源码并固定实际测试 commit；[Vercel Skills](https://github.com/vercel-labs/skills) 同样固定实际版本，不能把 README 功能列表当成兼容证据。

初次报告只覆盖了五个共享能力链套装，遗漏独立的 lite-workflow；本轮必须补齐，不把前次原型测试当作完整验收。以执行时 bundles/*/role.yaml、capabilities/*/capability.yaml、hosts 声明和真实 vendor 投影为准动态发现，不硬编码数量，不以 README 表格替代清点。

| 初始已确认套装 | 必查事项 |
| --- | --- |
| general | common、Hindsight MCP、共享自有和上游 skills |
| development | 继承 general，coding/productivity/frontend 与 MCP setup、固定上游版本 |
| trellis | 原生 CLI 与 init-project 包装器、知识扩展、项目 hooks |
| moluoxixi | 原生 CLI/core、init-project、项目工作流与外部基线维护边界 |
| matt | development 与 engineering，完整上游 namespace |
| lite-workflow | 独立 Codex 套装；requirement-flow/requirement-task、required_skill_files、Python 脚本、阅读器、Ponytail、原生交付证据与既有项目数据 |

逐套装、逐支持宿主列出实际解析出的 Skills（含全部辅助文件、frontmatter、路径、来源、commit、内容指纹）、MCP、setup、CLI packages、agents、commands、hooks、项目资产及所需本地/远程依赖。明确哪些为纯内容、哪些依赖本地执行/宿主特性、哪些不确定。复用现有加载器，不另写一个与生产行为不同的解析器充当验收基准。继承只继承共享能力；私有资产不得串入子套装，冲突不能用隐式覆盖消除。对同名 init-project 做实际切换/冲突测试。

## 三、工作项 A：Vercel Skills 复用（独立交付）

先实测其公开 CLI/API、锁文件与恢复行为，判断能否替代 AIRules 的技能获取/分发内部实现。优先使用稳定公开入口，不依赖私有内部函数；若需要 fork、大量二次封装或无法保证一致性，则保留现有实现，说明为何不划算。

- 固定版本必须真正对应现有 vendor revision 和投影路径；验证 namespace/显式选择、第一方与第三方、完整辅助文件及 host 发现路径，不允许静默升级到 latest。
- 保留现有声明、缓存、CLI 用法和用户资产边界；安装、重复安装、更新、校验、卸载、冲突、setup 或写入失败、回退、离线条件及旧安装升级均要比较真实行为。受管文件与用户修改文件必须可区分，不能破坏原生 MCP/CLI/Agents/Commands/Hooks。
- 使用相同基线和隔离 fixture 比较现有安装器与候选：输出文件和哈希、路径、配置差异、锁定 revision、setup 次数、耗时、依赖与维护代码变化。先基线后候选，避免两者互相污染；不执行未经审查的外部 setup。
- 若通过，交付最小可用适配补丁和回退方法，先可选启用；若不通过，提交可复现的差异与保留理由，不删现有代码。不能凭安装一个单独 skill 就宣称全部套装通过。

## 四、工作项 B：OpenViking 可选后端（独立交付）

只接入确有价值的知识检索与上下文接续；对可迁移的非执行型 Skill 评估辅助检索，并明确本地权威副本与来源指纹。优先使用官方公开 API/CLI/插件能力，不自造向量库、权限服务或并行记忆框架。

- 用官方解析器、真实服务和隔离实例测试导入、搜索、读取、更新、删除、重启持久化、同名冲突、旧辅助文件残留、版本与回退；检查 frontmatter 未知字段（含真实 frontend-design 的 license 字段）、allowed-tools、引用、脚本及 assets 语义，不静默丢弃或变更源文件。字段保真是功能检查，不另开许可证审计。
- 使用合成项目 A/B 和不同套装测试命名空间、来源与访问隔离；确认不同套装同名内容不会互相覆盖，索引不包含密钥、真实会话或未经授权文件；检索出来的内容不构成执行授权。
- 以实际支持的宿主验证：发现/读取知识、原生技能调用及工具执行、重新启动会话后的上下文接续、服务不可用时本地照常工作。OpenViking 存储 skill 不等于注册宿主可调用 Skill 或 MCP；记录自动发现与语义检索的真实差异。
- Hindsight 对比使用相同合成事实与查询，覆盖 retain/recall/reflect、项目 bank 隔离、更新纠错、可视化、持久化、部署与维护成本；不默认宣称 OpenViking 等价替代。只有能力和数据迁移/导出/回退证据充分才提出独立替换建议，未经授权不迁移真实记忆。
- Lite Workflow：验证现有脚本、阅读器与 required_skill_files 完整、证据定位、任务接续/失败恢复、历史项目继续读取；本地权威数据不由知识库覆盖；不实施或夹带现有 LW 后续专项。

两项可以分别通过、失败或待验证。若候选均不能降低复杂度或保障原功能，维持 AIRules 当前实现并给出证据；可对照 Ruler、chezmoi 等成熟方案，但不把调研扩成无边界重构。

## 五、验收、交付与授权

复用仓库已有测试：npm run build、npm run typecheck、npm run lint:check、npm test、npm run verify:packed-airules，以及联网条件下 npm run verify:remote-role-install。具体命令、前置条件以执行时 package.json 和 CI 为准。优先运行受影响专项及真实安装 e2e，再执行完整回归。按支持宿主与 Linux/macOS/Windows、仓库 Node 最低版本及现有 CI 矩阵列实测结果；未执行项写明缺口，不用模拟或某一平台结果代替。公共测试放 scripts/lib/__test__/，套装专属测试放对应 bundles/<role>/__test__/。

输出两份相互独立的结果（A/B）：固定源码与依赖版本、逐项资产/套装/宿主矩阵、代码补丁与复现脚本（有条件实测）、原始退出码/日志/断言、失败案例、回退命令、维护成本对比和明确采用/拒绝/待验证建议。区分源码确认、模拟、真实组件测试、真实服务与宿主测试；不得虚报验收。更新必要 README/验证记录，不把未实现功能写成可用。实现任务与独立审核均默认不提交远端；由用户决定实际切换、发布及合并。当前仅授权任务文档入 main，不等于授权未来业务代码入 main。

完成后交给 [独立审核提示词](skill-distribution-openviking-review.md) 的新上下文会话。审核有失败时在授权内修复并以新固定候选重新验收。最终用人话说明哪些能复用、哪些不能、能减少什么维护工作、还缺什么证据。

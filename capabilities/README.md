# 公共能力目录

`capabilities/<id>/capability.yaml` 定义单项能力的来源、固定版本和接入方式。[Common 清单](../common/manifest.yaml) 选择公共组合。Bundle 在 `installation.project.common` 声明兼容范围，在 `provides.capabilities` 只选择工作流需要的额外资产。

## Common

| 清单 | 组成 |
| --- | --- |
| [tools.yaml](../common/tools.yaml) | [CodeGraph](codegraph/capability.yaml)、[Context Mode](context-mode/capability.yaml)、[Context7](context7/capability.yaml)、[ast-grep](ast-grep/capability.yaml)、[Ego Browser](ego-browser/capability.yaml) |
| [memory.yaml](../common/memory.yaml) | 默认 [Hindsight](hindsight/README.md)，个人模式 [Basic Memory](basic-memory/skills/basic-memory/SKILL.md)。每个项目只选择一个 |
| [skills.yaml](../common/skills.yaml) | [通用技能](common/README.md) 和 [Ego Browser 测试指引](ego-browser/skills/ego-browser/SKILL.md) |
| [development.yaml](../common/development.yaml) | [productivity](productivity/capability.yaml) 五个效率技能和 [frontend-design](frontend/capability.yaml) |

安装器复用符合最低版本的工具，缺失时记录固定的按需启动方式或安装来源。命令检测、项目文件校验与宿主授权分别报告。宿主不会因为安装技能而自动启动浏览器。显式 `--memory hindsight` 在用户级白名单登记当前项目。宿主全局安装与部署步骤见 [Hindsight](hindsight/README.md)。Basic Memory 仍在项目内首次使用时登记。

### 套装组合

| 工作流 | 额外能力 |
| --- | --- |
| `matt` | [engineering](engineering/capability.yaml) 明确列出 18 个工程技能 |
| `lite-workflow` | `engineering/tdd`、`engineering/codebase-design`、[task-framing](task-framing/capability.yaml)、[workflow-tools](workflow-tools/capability.yaml)、[agent-orchestration](agent-orchestration/README.md) |
| `moluoxixi` | 自有 CLI、初始化、任务和知识工作流 |
| `trellis` | 自有初始化、任务看板和知识工作流 |
| `superpowers` | 自有 Superpowers 初始化和 BMAD 需求评审 |

一个工作流只依赖 Common、直接选择的能力及自身目录。移走其他套装后仍应能独立打包。按需复用工程技能的写法如下。

```yaml
extends_roles: []
provides:
  capabilities: [engineering/tdd, engineering/codebase-design]
installation:
  project:
    common: ^1.0.0
    agents: []
    commands: []
```

`selectable_skills` 允许从固定清单单独选择能力。上游仓库按声明的提交和路径取文件。同名共享技能只有在来源、版本、文件内容一致时才能复用。首方技能使用 `role_projections` 从 AIRules 源码投影。工作流使用 `role-assets` 取自身源码，`distribution.required_skill_files` 列出每个工作流技能必须具备的文件。

### 版本与交付

- 修改 [Common](../common/) 或其中的工具和技能时更新公共版本。兼容范围支持精确版本、`^` 和 `~`。更新前检查项目内所有引用。只修改工作流时更新其 `role_version`。
- 在线与离线均使用同一套选择、冲突检查和受管文件校验。独立包携带两种记忆组合所需的去重输入。远程安装只获取本次需要的组合。
- 修改公共清单时同步检查能力文件、投影、安装器、离线包完整性和文档。公共测试在 `scripts/lib/__test__/`，套装测试在各自 `__test__/`。真实镜像验证方法见[项目安装](../README.md#项目安装)。
- 项目安装不得执行面向用户全局环境的 setup。专属配置、初始化入口、代理与命令归对应 Bundle。内置套装的 `extends_roles` 保持为空。

`installation.project.read_only_agents` 可以列出只负责审核的岗位，名称必须唯一并出现在 `agents` 中。Claude Code 生成的这些岗位只使用 `Read`、`Glob` 和 `Grep`。Codex 保留角色 TOML，由父会话控制沙箱及审批。混合承担设计或测试执行的岗位，按本次任务单独隔离审核会话。

## 套装继承

以下兼容规则供使用旧清单或自定义模板的项目查阅。内置套装的 `extends_roles` 均为空。要维持独立构建，请直接选能力。

`schema_version: 2` 支持在 `extends_roles` 中声明多个父套装。套装可以作为纯能力模板，也可以独立安装。继承只读取 `provides.capabilities`；`installation` 中的设置始终属于当前选择的套装：

| 字段 | 用途 | 是否继承 |
|---|---|---|
| `provides.capabilities` | 引用共享 skills、MCP 与供应商 setup | 是 |
| `installation.role_vendor` | 当前套装的远程资产与专属 setup | 否 |
| `installation.assets` | 当前套装的私有资产路径 | 否 |
| `installation.hosts` | 宿主支持范围 | 否 |
| `installation.project` | 仅安装到指定项目的技能、手动命令及角色 | 否 |
| `installation.packages` | 套装 CLI 与 npm 安装声明 | 否 |
| `installation.distribution`、`installation.entrypoints` | 分发约定与初始化入口 | 否 |

```yaml
schema_version: 2
role_id: example
extends_roles: [template-a, template-b]
provides:
  capabilities: []
installation:
  hosts: all
  role_vendor:
    name: example-role
    source: https://github.com/moluoxixi/AIRules.git
    projections:
      - kind: role-assets
        source_dir: bundles/example
```

安装器按父套装声明顺序进行深度优先遍历。按上例的显式引用，顺序是 `template-a → template-b → example`，同一祖先与能力只处理一次。父套装顺序不会产生隐式覆盖。

纯模板只需声明 `schema_version`、`role_id`、`extends_roles` 和 `provides.capabilities`。安装共享能力的具体套装必须提供自己的 `installation.role_vendor`，使第一方能力从该套装的 AIRules 远程 checkout 投影到 vendor；父模板的私有 skills、MCP、hooks、agents 和 packages 不会随继承安装。

重复与冲突按以下规则处理：

- 同一供应商必须使用相同仓库、revision 和有效 setup；兼容的投影可以合并。
- 同名 skill 只有供应商、来源、revision、源码路径、输出目标和有效 setup 全部相同时才去重。namespace 与显式 skill 选择的重叠也会校验；不同来源的同名 skill 直接报错。
- 同名 MCP 只有完整连接配置和有效 setup 相同时才去重。JSON 对象字段顺序不影响比较，`args`、`env`、URL、headers 或 setup 的差异都会报错。
- 相同 setup 命令组只执行一次；组内命令顺序与有意重复的命令保留。
- 缺失父套装、循环继承、重复填写父套装、单份声明中的重复 capability，以及供应商或文件目标的大小写冲突都会报错。冲突信息包含套装继承路径与能力来源。

安装器在执行 setup 前校验来源、内容和受管目标目录，再提交暂存结果。校验或 setup 失败时保留上一版受管资产；提交失败时尝试恢复旧内容，恢复失败会保留备份并报告错误。不同名称的 skills 仍可能在语义上重复，安装器无法判断这类冲突；外部 setup 命令造成的环境变化也不能自动回滚。

`schema_version: 1`、未声明版本的旧 YAML 和旧 `extendsRoles` 模块继续兼容单继承。迁移到 v2 时，将顶层 `capabilities` 移入 `provides`，将安装字段移入 `installation`。`grilling` skill 仍归属 `productivity`，没有独立的 grilling 分类。

## 旧模板的 MCP 清单

```json
{
  "mcps": {
    "example": {
      "mcp": { "command": "example-mcp", "args": ["--stdio"] },
      "setup": [],
      "description": "服务器用途"
    }
  }
}
```

`mcp` 保存宿主连接配置：stdio 使用 `command` 和 `args`，HTTP 使用 `type: "http"`、`url` 及可选 `headers`。`setup` 保存结构化前置命令，支持 `command`、`args`、`skipIfCommandAvailable` 和 `windowsCommandShim`；`description` 用于说明。空 `setup` 表示 AIRules 不执行安装命令，运行环境仍需满足服务器要求。

安装器从远程清单提取 `mcp` 配置，生成 `vendor/mcps/<分类>/mcp.json`，再与套装和用户的宿主配置合并。共享 skills 递归发现后按 skill 名称投影到 `vendor/skills/<skill>/`，不把 `common` 作为宿主中的 skill 名称前缀。

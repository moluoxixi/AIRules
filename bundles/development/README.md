# Development

`development` 是开发通用模板，继承 [`general`](../general/README.md) 的记忆、skill 编写和文档整理能力，再提供效率 skills、代码工具和前端能力。

```text
general
└── development
    ├── matt
    ├── moluoxixi
    └── trellis
```

## 共享能力

| Capability | 提供的能力 |
|---|---|
| `common`，继承自 `general` | `create-skill`、`spec-organization`、`hindsight-memory`、`hindsight-docs`，以及 Hindsight 记忆 MCP 和可视化部署资产 |
| `coding` | CodeGraph、Context7、Sequential Thinking MCP |
| `productivity` | Matt Pocock 的效率 skills：`grilling`、`grill-me`、`handoff`、`teach`、`to-questionnaire`、`wait-what`、`writing-for-agents` 等 |
| `frontend` | Anthropic `frontend-design` skill 和 Playwright MCP |

共享能力只在 [`role.yaml`](role.yaml) 中选择；供应商、固定 commit 和远程投影统一维护在 [`capabilities/`](../../capabilities/README.md)。新增共享开发能力时更新本模板，所有子套装会随之获得。

三个子套装获得相同的基础 skills 和 MCP。`matt` 单独选择 `engineering`，提供 `ask-matt`、`tdd`、`code-review`、`diagnosing-bugs`、`to-spec`、`to-tickets` 等 Matt 工程工作流；`moluoxixi` 提供自身 CLI、项目工作流、hooks、agents 与知识库初始化；`trellis` 提供原生 Trellis CLI 与项目工作流初始化。工程工作流由各套装选择，基础模板集中维护共享工具。套装专属资产由子套装的 `installation.role_vendor` 全量远程同步，CLI 和 packages 由子套装自己声明。

## 继承模板

新增开发套装只需声明父模板和自身专属配置：

```yaml
# bundles/<role>/role.yaml 的声明部分
schema_version: 2
role_id: example
extends_roles: [development]
provides:
  capabilities: []
```

如需附加共享能力，在自身 `provides.capabilities` 中追加。v2 支持多层与多父套装继承，例如 `extends_roles: [development, general]`；`general` 已经是 `development` 的祖先，仍只处理一次。重复能力和完全相同的 skill、MCP 声明自动去重，配置不一致时直接报错。父模板的私有资产、`role_vendor`、CLI、packages 和 hosts 不会随继承安装；这些设置放在子套装自己的 `installation` 中。完整规则与风险边界见 [套装继承](../../capabilities/README.md#套装继承)。

## 独立使用

在已有项目根目录用 Node.js 安装可信独立包。首次默认只装 Codex，选 Claude Code 加 `--host claude`，两端都装加 `--host all`。更新及卸载见[项目安装](../../README.md#项目安装)。

```bash
mkdir -p .agents
cp -R /path/to/dist/development .agents/
node .agents/development/airules-install.mjs
node .agents/development/airules-install.mjs verify
```

安装只合并 MCP 连接配置，所需工具和服务另行准备。`development` 没有专属项目 CLI，也无需 `init-project`。需要项目工作流时安装相应子套装。

Hindsight MCP 默认连接 `http://localhost:8888/mcp/`，记忆控制台默认位于 `http://localhost:9999`。实际使用记忆前按[记忆可视化部署说明](../../capabilities/common/skills/hindsight-memory/references/visualization.md)启动服务并配置模型。

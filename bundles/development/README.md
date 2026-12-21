# Development

`development` 直接选择记忆、文档整理、效率、代码和前端能力。打包时只需这个套装与仓库的公共工具和能力目录，项目内安装只用完整分发包和 Node.js。

## 共享能力

| Capability | 提供的能力 |
|---|---|
| `common` | `create-skill`、`spec-organization`、`hindsight-memory`、`hindsight-docs`，以及 Hindsight 记忆 MCP 和可视化部署资产 |
| `coding` | CodeGraph、Context7、Sequential Thinking MCP |
| `productivity` | Matt Pocock 的效率 skills：`grilling`、`grill-me`、`handoff`、`teach`、`to-questionnaire`、`wait-what`、`writing-for-agents` 等 |
| `frontend` | Anthropic `frontend-design` skill 和 Playwright MCP |

在 [role.yaml](role.yaml) 中选择所需的公共能力。供应商、固定提交和投影路径由 [capabilities](../../capabilities/README.md) 统一维护。`matt`、`moluoxixi` 和 `trellis` 各有独立的清单，调整本套装的选择不会改变它们。修改某个能力的实现后，复测所有引用它的套装。

## 独立使用

在已有项目根目录用 Node.js 安装可信独立包。首次默认只装 Codex，选 Claude Code 加 `--host claude`，两端都装加 `--host all`。更新及卸载见[项目安装](../../README.md#项目安装)。

```bash
mkdir -p .agents
cp -R /path/to/dist/development .agents/
node .agents/development/airules-install.mjs
node .agents/development/airules-install.mjs verify
```

安装只合并 MCP 连接配置，所需工具和服务另行准备。`development` 没有专属项目 CLI，也无需 `init-project`。需要项目工作流时安装相应套装。

Hindsight MCP 默认连接 `http://localhost:8888/mcp/`，记忆控制台默认位于 `http://localhost:9999`。实际使用记忆前按[记忆可视化部署说明](../../capabilities/common/skills/hindsight-memory/references/visualization.md)启动服务并配置模型。

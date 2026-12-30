# Hindsight 项目记忆

AIRules 管理项目白名单。用户级 [Hindsight Coding Agents](https://hindsight.ai/oss/sdks/integrations/coding-agents) 负责生命周期、Knowledge Pages、stdio MCP 和伴随技能。项目不再配置 Hindsight HTTP MCP。Common 附带[部署与控制台指引](skills/hindsight-deployment/SKILL.md)和按固定提交分发的上游 `hindsight-docs`。

## 第一次启用

先确定要共享记忆的最小工作区。授权覆盖根目录下所有子目录，包括独立 Git 仓库。插件可把对话、提交历史和代码调研结果发给配置的服务。确认数据范围、服务地址和模型提供方后，在该根目录运行以下命令。已有项目也可以用 `airules common update --memory hindsight`。

```bash
airules install matt --memory hindsight
```

安装离线分发包时改用 `node .agents/matt/install.mjs --memory hindsight`。没有显式选择时，Common 默认携带 Hindsight 配套资料，不替项目授权。普通更新、校验和列举不会追加白名单。

在已登记的机器上，按需为每个宿主执行一次官方安装命令。已有相应安装且校验通过时跳过。Claude Code 必须能运行 `claude mcp add`。项目安装器不会下载或执行全局安装程序。

```bash
npx @vectorize-io/hindsight-coding-agents install codex
npx @vectorize-io/hindsight-coding-agents install claude-code
airules verify
```

用户配置先于全局安装写好，避免全新安装使用云端默认值。已有自定义服务时先核对地址。已有官方插件但尚未启用白名单时，首次显式授权会把全局 `optInOnly` 设为 `true`，请将仍需授权的其他项目放入 `optInPaths` 或 `mapPathToBank`。仅已有本地 API 即可，部署与控制台操作见[本地服务与可视化](skills/hindsight-deployment/references/visualization.md)。

## 登记与撤销

新配置位于 `~/.hindsight/coding-agent.json`。以下为主要字段示例。

```json
{
  "serverMode": "self-hosted",
  "apiUrl": "http://localhost:8888",
  "optInOnly": true,
  "mapPathToBank": { "/work/studio": "coding-agent::studio" }
}
```

- 以实际根路径登记。上例的 `/work/studio/api` 与 `/work/studio/web` 共用同一个库，`/work/studio-old` 不匹配。官方按路径边界选择最长前缀，原有更具体的手工路由优先。只登记父工作区即可。子仓安装和校验会沿用覆盖它的映射，重复指定 `--memory hindsight` 也不会另建子库。若需要独立库，请先在用户配置中为子仓指定单独映射。
- 路径与归属均在用户文件内。AIRules 用 `airulesManagedPaths` 保存自己创建的路径和库名，保留已有映射。相同目录名的不同工作区如有冲突，先为第二个路径指定独立库名再重试。不会从项目清单读取待授权路径、命令或凭据。
- 在最后一个引用该项目的工作流和显式 Common 都卸载后，或切换为 `--memory basic-memory` 时，仅撤销值未变的受管映射。用户改过的映射、其他项目、全局插件和库数据保留。用户自己的 `optInPaths`、父路径映射、worktree 解析和宿主覆盖仍可能授权访问。移动项目前先在旧路径撤销登记。
- 环境变量 `HINDSIGHT_CONFIG` 若生效，登记目标须为用户 `~/.hindsight` 下的绝对路径并位于项目之外。损坏的 JSON、重定向路径和并发冲突会中止变更。请保留配置并核查原因，勿把含凭据的文件粘贴到对话中。

## 宿主与实例

`~/.hindsight/coding-agents` 由官方包管理。Codex 的 `hooks.json` 和 Claude Code 的 `~/.claude/settings.json` 应有 `SessionStart`、`UserPromptSubmit`、`Stop`。默认分别负责首次建库和 Git 回填、检索注入、会话写回。具体行为取决于服务、授权与插件配置。用户级 MCP 使用 `node` 启动 `dist/mcp-server.js`，并设置 `HINDSIGHT_MCP_HARNESS` 为 `codex` 或 `claude-code`。两个伴随技能为 `hindsight-coding-agent` 与 `hindsight-coding-agent-setup`。

官方 0.10.1 安装器按 `~/.codex` 写入。已有 `[features]` 时可能只提示补开开关。多实例请在选中的用户级 `CODEX_HOME` 下分别核对。只补缺项，先用 `codex mcp list` 核对同名服务归属。

```bash
codex features enable hooks
codex mcp add hindsight --env HINDSIGHT_MCP_HARNESS=codex -- node "$HOME/.hindsight/coding-agents/dist/mcp-server.js"
```

对于额外的 Codex 实例，将 `CODEX_HOME` 设为目标用户实例的现有绝对目录，核对默认实例中的官方命令后，在项目根目录单独运行下方命令。它只将默认 `~/.codex/hooks.json` 中的三条 Hindsight 命令合并到该实例，保留原有钩子，不遍历其他实例。不要把目标设成项目目录。

```bash
node .airules/common/memory/hindsight/skills/hindsight-deployment/scripts/link-codex-hooks.mjs
airules verify
```

Codex 技能由用户 `~/.agents/skills` 共享。Claude Code 默认使用 `~/.claude.json` 的用户级 `mcpServers`，设置 `CLAUDE_CONFIG_DIR` 时另核对实际实例。

## 迁移与验证

使用新版 `install` 或 `update` 自动替换旧 Common 的 `hindsight-memory` 投影，并按回执移除原受管的 `.codex/config.toml` 和 `.mcp.json` HTTP 连接。用户自建或借用的同名服务保留，可能遮挡全局服务。若受管文件或块被改过，请备份个人修改、恢复上一版原件后再升级。旧库内容不会自动迁移。需要继续使用原库时请先在用户文件为根路径指定原库名。

`airules verify` 检查安装文件、映射、运行时、宿主注册与技能。缺项会显示 `!`。在新会话按宿主提示完成信任与授权，用 `hindsight_diagnose` 和 `hindsight_sync_status` 核对实际服务、库名与回填进度。等待一次经同意的非敏感会话结束，再从另一个已授权子仓核对写回。未授权的相邻目录应无可用记忆工具和后台读写。已有会话可能仍使用旧配置，修改后重新开启会话。

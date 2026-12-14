# 项目平台适配

[hosts.yaml](hosts.yaml) 注册 `codex` 和 `claude`，后者接受 `claude-code` 别名。`all` 只展开为这两端。[project.json](project.json) 是安装器与项目初始化器共用的路径表，随初始化技能分发。

| 内容 | Codex | Claude Code |
| --- | --- | --- |
| 技能 | `.agents/skills` | `.claude/skills` |
| 命令 | 禁止隐式调用的技能 | `.claude/commands/*.md` |
| 角色定义 | `.codex/agents/*.toml` | `.claude/agents/*.md` |
| MCP | `.codex/config.toml` 的 `mcp_servers` | `.mcp.json` 的 `mcpServers` |
| 规则 | `AGENTS.md` | `CLAUDE.md` |
| 钩子 | `.codex/hooks.json` | `.claude/settings.json` |

- [平台适配](../scripts/lib/project-hosts.ts) 从同一批技能、命令和角色定义生成原生文件。手动技能在两端都保留显式触发限制。
- [MCP 转换](../scripts/lib/project-mcp.ts) 读取公共目录与套装声明。相同配置可共享。安装器只移除自己创建且已不再被引用的条目，保留用户其他设置。
- [项目安装](../scripts/lib/project-install.ts) 管理文件摘要、并发锁、更新回滚、离线校验和卸载。旧清单用户路径字段保留给兼容读取，当前七个套装只走项目入口。
- Moluoxixi 和 Trellis 的项目初始化器在明确初始化时将套装规则与钩子写入所选平台。Memory Superpowers 的项目初始化器单独配置 Basic Memory。LW 的正式审批校验依赖 Codex 桌面会话。

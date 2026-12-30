---
name: hindsight-deployment
description: Set up a local Hindsight API and Control Plane, inspect the AIRules workspace allowlist, or verify the official Coding Agents integration for Codex or Claude Code. Use only for deployment, migration, and diagnostics.
---

# Hindsight 部署与核对

日常记忆交给官方 `hindsight-coding-agent`，安装和故障处理可用 `hindsight-coding-agent-setup`。不要在项目中再注册同名 MCP，也不要用 Git remote 或绝对路径推测旧库。

1. 核对用户授权和实际根目录。项目授权覆盖所有子仓，可能将对话、提交历史和代码调研结果交给服务。只有用户明确选择该项目后，才运行 `airules common update --memory hindsight` 或离线包的 `common update --memory hindsight`。
2. 用户文件 `~/.hindsight/coding-agent.json` 中核对 `optInOnly: true`、`mapPathToBank` 与服务地址。新登记默认连接 `http://localhost:8888`。不输出凭据，不在项目保存用户配置。
3. 缺少插件时按需全局执行一次 `npx @vectorize-io/hindsight-coding-agents install codex` 或 `install claude-code`。核对三类 Hooks、用户级 stdio MCP 和伴随技能。自定义 Codex 实例要检查实际 `CODEX_HOME` 的 `hooks.json` 与 `config.toml`，确认 `[features]` 的 `hooks = true`。已有默认用户安装后，可对指定的额外用户实例用 `codex features enable hooks`、`codex mcp add hindsight --env HINDSIGHT_MCP_HARNESS=codex -- node "$HOME/.hindsight/coding-agents/dist/mcp-server.js"` 补缺项，同名配置先核对归属。将 `CODEX_HOME` 设为目标用户实例的绝对路径，单独运行本技能的 `node scripts/link-codex-hooks.mjs` 合并三类官方命令，不要指向项目。
4. 在已授权的新会话使用 `hindsight_diagnose`、`hindsight_sync_status` 确认目标库。核验页面可用 `hindsight_search_pages`、`hindsight_read_page`，需要综合历史时用 `hindsight_reflect`。不要为检查连通性上传工作区文件或向未授权项目写入。
5. 启动 API、接入已有服务或查看记忆时读取[本地服务与可视化](references/visualization.md)。默认控制台为 `http://localhost:9999`。区分宿主配置、API 可达与实际记忆写回，报告尚未验证的部分。

# 宿主声明

`hosts.yaml` 是公共安装器的宿主配置来源，与角色的 `role.yaml`、能力的 `capability.yaml` 一样采用 YAML。这里维护配置数据；`scripts/lib/hosts.ts` 负责加载、校验、别名查找和路径解析，类型位于 `scripts/lib/types/hosts.ts`。

声明随 npm 包分发。源码运行和打包后的 CLI 都从自身所在的包定位声明，不依赖用户的当前工作目录。字段使用 `snake_case`，加载器转换为运行时使用的 `camelCase`。

## 添加宿主

在 `hosts.yaml` 的 `hosts` 数组中追加条目；数组顺序也是帮助输出和 `--host all` 的处理顺序。角色的 `hosts: all` 自动包含新增宿主，显式列出的角色需自行加入新 ID。

```yaml
- id: example
  aliases: [example desktop]
  home_rel_path: .example
  project_skills: false
  mcp:
    rel_dir: .
    file_name: mcp.json
    servers_key: mcpServers
    format: json
    server_defaults:
      type: stdio
```

`id` 使用小写字母、数字和连字符；别名仅供 CLI 输入，角色声明必须使用 ID。所有 ID 和别名必须唯一，`all` 为保留名称。

## 字段

顶层必须包含 `schema_version: 1`、`global_agent_skills` 和非空的 `hosts`。`global_agent_skills` 声明所有角色共享的 skills 目录，当前为 `~/.agents/skills`。

| 宿主字段 | 含义 |
| --- | --- |
| `id` | 宿主 ID，必填 |
| `aliases` | 可选的 CLI 别名列表 |
| `home_rel_path` | 相对用户 home 的宿主目录，必填 |
| `skills_dir_name` | 私有 skills 目录名，默认 `skills` |
| `excluded_skills` | 最终宿主投影时排除的 skill 名称列表 |
| `project_skills` | 是否创建普通 skills 的私有投影，默认 `true`；`false` 表示普通 skills 复用 canonical 目录，不影响 command 回退 Skill |
| `commands` | 可选的 command 投影配置；省略时回退到宿主私有 skills 目录，并标记调用限制未确认 |
| `mcp` | 可选的 MCP 投影配置 |

## Commands 投影

command 源与普通 skills 分开暂存。源目录与资源写法见 [README](../README.md#commands)；此处只声明宿主输出方式。`commands` 包含三个必填字段：

| Commands 字段 | 含义 |
| --- | --- |
| `format` | `markdown` 输出 `<name>.md`；`skill` 输出 `<name>/SKILL.md` 和附带资源 |
| `rel_dir` | 输出目录，相对 `home_rel_path` |
| `invocation_policy` | `native` 使用原生命令；`frontmatter` 使用已确认的手动调用 frontmatter；`codex` 使用 Codex policy；`unverified` 表示宿主是否执行这些限制尚未确认 |

例如 Claude 的声明：

```yaml
commands:
  format: markdown
  rel_dir: commands
  invocation_policy: frontmatter
```

未声明 `commands` 时，默认按 `format: skill`、`rel_dir: skills_dir_name`、`invocation_policy: unverified` 处理；`skills_dir_name` 本身默认是 `skills`。不向 canonical `~/.agents/skills` 写入 command 回退产物。

当前用户级映射如下，所有 `~` 都指安装目标的用户目录：

| 宿主 | command 输出位置 | 调用限制依据 |
| --- | --- | --- |
| `claude` | `~/.claude/commands/<name>.md` | frontmatter `disable-model-invocation: true` |
| `cursor` | `~/.cursor/commands/<name>.md` | 原生命令；读取运行 Cursor 的本机用户目录 |
| `opencode` | `~/.config/opencode/commands/<name>.md` | 原生命令 |
| `qoder` | `~/.qoder/commands/<name>.md` | 原生命令 |
| `trae-cn` | `~/.trae-cn/commands/<name>.md` | 原生命令 |
| `codex` | `~/.codex/skills/<name>/SKILL.md` | `agents/openai.yaml` 中的 `policy.allow_implicit_invocation: false` |
| `hermes` | `~/AppData/Local/hermes/skills/<name>/SKILL.md` | 未确认，安装时警告 |
| `qoderwork` | `~/.qoderwork/skills/<name>/SKILL.md` | 未确认，安装时警告 |
| `trae` | `~/.trae/skills/<name>/SKILL.md` | 未确认，安装时警告 |
| `trae-solo` | `~/.trae-solo/skills/<name>/SKILL.md` | 未确认，安装时警告 |
| `trae-solo-cn` | `~/.trae-solo-cn/skills/<name>/SKILL.md` | 未确认，安装时警告 |

所有生成的入口在缺少 `description` 时补默认说明。回退 Skill 设置路径派生的 `name`、`disable-model-invocation: true`、`user-invocable: true`，并写入 `agents/openai.yaml` 的 Codex policy。后者不是通用 Skill 字段；`unverified` 只能说明文件已生成，不能承诺宿主识别该目录或强制只允许显式调用。普通 skills 不追加这些限制。

原生命令包的资源放在 `<宿主目录>/.airules-command-assets/<name>`，避免参考 Markdown 被识别成额外命令。正文的 `{{COMMAND_DIR}}` 替换为该资源目录；回退 Skill 则替换为自身目录。`$ARGUMENTS` 不做转换，不能保证回退 Skill 会自动展开参数。同步和校验按受管文件记录工作，用户已有文件及修改过的产物发生冲突时保留并报错。

已核实的依据（2026-12-08，文档或源码核查，尚未进行宿主聊天调用验收）：

- [Claude 官方文档](https://code.claude.com/docs/en/skills)：旧 commands 目录继续支持，但默认也可能被模型调用，需要 frontmatter 限制。
- [Cursor 官方公告](https://cursor.com/changelog/customize)及[官方支持答复](https://forum.cursor.com/t/remote-ssh-user-level-rules-not-read-from-wsl-home-cursor/159359/5)：支持用户级 commands，目录为本机 `~/.cursor/commands`。
- 原生命令目录：[OpenCode](https://opencode.ai/docs/commands/)、[Qoder](https://docs.qoder.com/cli/commands)、[TRAE CN](https://docs.trae.cn/ide_slash-commands)。TRAE CN 的路径没有外推到其他 TRAE 变体。
- [Codex 官方源码](https://github.com/openai/codex/blob/main/codex-rs/ext/skills/src/host_roots.rs)仍加载 `$CODEX_HOME/skills` 兼容目录，默认对应 `~/.codex/skills`；[官方 Skills 文档](https://learn.chatgpt.com/docs/build-skills)定义 `agents/openai.yaml` 中的调用策略。自定义 `CODEX_HOME` 时需核对实际宿主目录。

## MCP 投影

| MCP 字段 | 含义 |
| --- | --- |
| `home_rel_path` | MCP 配置的根目录，相对用户 home；默认使用宿主目录 |
| `rel_dir` | 配置文件相对 MCP 根目录的位置，必填；`.` 表示根目录 |
| `file_name` | 配置文件名，必填 |
| `servers_key` | 宿主使用的 MCP servers 字段名，必填 |
| `format` | `json` 或 `toml`，必填 |
| `require_host_home` | 为 `true` 时，只有宿主目录存在才写入 MCP |
| `default_top_level` | 新配置的顶层默认字段，不覆盖已有用户字段 |
| `server_defaults` | 每个 server 的默认字段，不覆盖源配置 |
| `server_overrides` | 按 server 名称指定宿主适配字段 |
| `server_command_format` | `command-and-args`（默认）或 `command-array` |

路径统一使用 `/`，运行时按系统转换。目录路径必须相对且不含 `..`；文件名、skills 目录名和排除的 skill 名称必须为单个路径段。加载器拒绝未知字段、错误类型、重复 YAML key、YAML alias 和冲突的 ID/别名。

这里负责用户级 skills、commands 和 MCP 的公共投影。项目初始化器仍负责各角色的项目级 agents、commands、hooks 和 settings。

修改后运行 `pnpm run lint:check`、`pnpm run typecheck`、`pnpm test` 和 `pnpm run verify:packed-airules`，验证声明、安装行为及 npm 包中的加载路径。

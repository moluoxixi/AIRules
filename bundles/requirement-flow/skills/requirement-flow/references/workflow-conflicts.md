# 旧工作流冲突只读检查

从 Trellis、Moluoxixi 等旧项目工作流切换到 Requirement Flow + Ponytail full 时，安装新技能不会自动停用项目原有的指令、Hook、Skill、Agent 或 workflow 文件。需要先盘点这些入口，再由项目维护者判断是否调整。

## 运行

需要 Python 3.9+，只使用标准库。安装或升级 Requirement Flow 后，在需要迁移的项目中按需执行（这不是日常开发的必经步骤）：

```bash
python3 <技能目录>/scripts/workflow_conflicts.py --project /path/to/project
```

输出 JSON，便于后续汇总或留档：

```bash
python3 <技能目录>/scripts/workflow_conflicts.py \
  --project /path/to/project --format json
```

退出码：

- `0`：未发现明确的潜在冲突。
- `1`：发现需要复核的旧编排或强制流程。
- `2`：扫描不完整、项目路径无效或无法安全检查候选文件。

## 检查范围

- 根目录 README，以及项目内的 `AGENTS.md`、`CLAUDE.md`、`GEMINI.md`、`copilot-instructions.md` 等指令文件。
- Codex 项目配置：`.codex/hooks.json` 和 `.codex/config.toml`。
- 项目级 Skills：`.agents/skills/`、`.codex/skills/`、`.claude/skills/`、`.github/skills/`，以及旧角色目录中的 skills。
- 项目级 Agents：`.agents/agents/`、`.codex/agents/`、`.claude/agents/`、`.trellis/agents/`、`.moluoxixi/agents/`。
- 旧工作流定义：`.trellis/workflow.*`、`.moluoxixi/workflow.*` 和根目录 `workflow.md`。

扫描会跳过 Git 元数据、依赖、构建产物和缓存；旧 `.trellis/`、`.moluoxixi/` 中的 `tasks/`、`logs/`、`knowledge/`、`memory/`、`archive/` 历史数据不会被当作旧编排入口扫描。符号链接不会被跟随，单文件超过 1 MiB 会跳过并报告警告。

## 如何看结果

| 标记 | 含义 |
| --- | --- |
| `high / configured` | Hook 配置引用旧工作流命令，可能随相应事件自动执行；不代表已经在当前会话触发 |
| `high / declared` | 项目指令明确要求旧工作流或旧编排阶段 |
| `medium / present_unconfirmed` | 旧 workflow 定义文件仍存在，但没有证据证明它仍被调用 |
| `medium / available_unconfirmed` | 旧 Skill/Agent 定义仍处于项目级发现目录，是否会被调用尚未确认 |
| `medium / declared` | 发现固定阶段、任务卡或审批/派发要求；可能是旧编排，也可能是项目自己的有效治理要求 |

每条发现都包含文件路径、行号（适用时）、匹配证据、判断原因和人工复核建议。JSON Hook 另提供 `json_pointer`（从配置根节点开始的 JSON Pointer）；同一行、同一事件、甚至命令完全相同的不同条目均单独报告。无法唯一定位命令文本时行号为空，以 JSON Pointer 定位。输出只遮盖部分常见凭据格式，不保证完全脱敏；对外分享前请人工检查。`runtime_activation_verified` 始终为 `false`：静态读取配置无法证明宿主当前会话已经加载或触发该入口。

## 只读边界

工具只读取候选文本文件并向标准输出打印结果。它不会：

- 执行项目命令、Hook、Skill、Agent 或脚本；
- 修改、删除、重命名或禁用任何配置；
- 改写历史任务、日志、审批记录或项目规范；
- 自动创建报告文件或安装依赖。

扫描结果是人工迁移清单，不是自动迁移方案。发现 `.trellis/` 或 `.moluoxixi/` 不意味着应删除整个目录。先确认旧入口是否实际生效，再只调整冲突部分；业务规则、权限边界、验证要求、无关 Hook 和历史记录应继续保留。

## 已知限制

这是保守的静态检查器，不执行宿主，不读取用户级全局配置，也不证明 Hook 的实际运行状态。动态生成的命令、外部脚本中的间接调用、被环境变量覆盖的配置、非标准目录中的自定义入口可能无法发现。指令中的否定按常见中英文分句边界处理，不保证理解所有自然语言表达。TOML 检查只识别 hook section 中普通单/双引号字符串或字符串数组形式的 `command` 字段（数组可以跨行）；引号外注释不参与命令判断，引号内 `#` 保留。复杂的 TOML 语法及动态配置仍需人工检查。扫描警告或不完整结果不能当作“没有冲突”。

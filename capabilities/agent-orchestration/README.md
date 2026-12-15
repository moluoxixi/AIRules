# 项目技能编排

用户从 [compose-agents](skills/compose-agents/SKILL.md) 进入。它说明在哪写 Skill、怎样写条件、如何核对变更。两端共享项目目录里的脚本。维护说明不会注入项目根规则和岗位提示词。

## 套装怎样声明安装必需脚本

AIRules 的项目安装器支持版本 2 套装。普通脚本只需要 `installation.project.required_scripts`，可独立于技能编排使用。下方是结构示例。发布时用脚本文件实际字节的 SHA-256 替换占位符。LW 的[清单生成器](../../bundles/lite-workflow/scripts/compile.mjs)会从源文件计算摘要。

```yaml
installation:
  project:
    agents: [writer]
    commands: []
    required_scripts:
      - path: scripts/check.py
        sha256: "<脚本的 64 位小写十六进制摘要>"
      - path: scripts/compose.mjs
        sha256: "<脚本的 64 位小写十六进制摘要>"
        retain: true
```

- 安装和更新时，安装器先比对本机引导清单和远程项目声明，再检查全部脚本的路径、文件类型及摘要。只接受套装 `scripts/` 目录直属的 `.mjs`、`.py` 普通文件。文件名以小写英文字母开头，可接小写字母、数字、短横线或下划线。`airules.mjs` 留给运行库。没有声明时不会执行脚本。
- 在选定宿主的技能和命令暂存后，按声明顺序每次安装各执行一次。启动参数是 `--airules-install`。Node 使用当前解释器，Python 使用隔离模式并禁写字节码。工作目录是本次暂存根目录。只应生成或更新本套装的受管输出。不要写源目录、真实项目或用户目录。输出不要包含机器私有路径。
- 脚本读标准输入的 UTF-8 JSON。`format` 为 `1`，`role`、`hosts` 为套装与本次所有宿主。`project` 是标准化项目声明，`roleSource` 是当前远程套装目录。`skills` 各项包含 `name`、`source` 和 `owned`。套装声明了技能清单时还提供 `requiredSkillFiles`。源码路径仅本次安装有效。
- 脚本失败时用非零状态退出，把可操作的原因写入标准错误。单个脚本限时 120 秒，输出上限 1 MiB。缺文件、摘要不符、超时和执行失败都会阻止替换项目资产。脚本以安装用户的权限运行，暂存目录不提供操作系统隔离。只声明已审阅的代码，避免在脚本中执行项目提供的内容或写外部系统。项目文件回滚不能撤销外部副作用。
- `retain` 默认关闭。启用后，脚本在 `.airules/<套装>.runtime/<文件名>` 保留一份，纳入安装清单。离线验证和卸载不运行必需脚本。移除最后一个宿主时清理运行目录，自定义源文件留在 `.airules/<套装>/`。

## 接入岗位编排

参考 LW 的[声明源](../../bundles/lite-workflow/authoring/distribution.yaml)、[发布清单](../../bundles/lite-workflow/role.yaml)和[脚本](../../bundles/lite-workflow/scripts/compose.mjs)。

1. 在 `provides.capabilities` 加入 `agent-orchestration`，让 AI 能发现维护入口。在 `installation.project` 声明需保留的 `scripts/compose.mjs` 和 `orchestration`。`field` 指定 YAML 字段，例如 `x-lw`。`skills` 和 `external` 只列已分发的方法，前者从自有技能头部取条件，后者从套装维护的绑定文件取条件。LW 会自动生成自有清单。
2. 运行库和宿主布局由安装器放在保留脚本旁。脚本在安装阶段从 `./airules.mjs` 引入解析与校验函数，读取岗位原件和所选技能，生成同目录的 `base.json`。它包含 `format`、`role`、`project`、`requiredSkillFiles`、`templates` 和 `rules`。`templates` 按岗位名保存 TOML 原文。`rules` 按技能名保存 `version` 和 `triggers`。不要复制技能正文到岗位。
3. 安装器合并这份基线与项目自定义，校验岗位名、条件、重名、文件和引用，按已安装宿主生成文件。项目脚本的日常入口调用 `composeProject`，支持 `--preview`、`--write`、`--check`。预览和核对只读，应用沿用安装锁、文件校验与失败恢复。已被手改的受管文件会阻止覆盖。
4. 对新套装先核对标准 TOML 格式，`developer_instructions` 用三双引号多行字符串并放在末尾。测试空项目、已有自定义、双端、追加或移除单端、脚本失败、冲突、升级和卸载。通用脚本测试见[安装器测试](../../scripts/lib/__test__/project-install.test.ts)，LW 端到端验收见[套装测试](../../bundles/lite-workflow/__test__/role.test.ts)。

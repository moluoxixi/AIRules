# Lite Workflow（轻量工作流）

让人理解业务，让下一位能继续，让交付结论有依据。官方 Ponytail 默认 full 提供最小完整实现的工程取向，宿主负责计划、执行与协作，requirement-flow 技能补充业务规则、上下文接续和证据意义。

下一阶段的入口 Skill、独立 Agent 分工、任务归档与经验命令见[下一阶段计划](NEXT.md)。这是待实现方案，当前已提供的能力如下。

## 安装与使用

首次安装或从原 `requirement-flow` 套装升级，先更新安装器，再使用新的套装 ID：

```bash
npm install --global moluoxixi-ai-rules@latest
airules install lite-workflow --host codex
python3 ~/.agents/skills/requirement-flow/scripts/ponytail.py setup --default full
airules verify lite-workflow --host codex
```

原套装 ID `requirement-flow` 已更名为 `lite-workflow`，后续安装、更新和校验都使用新名称。`requirement-flow`、`requirement-task` 两个技能的名称与调用方式保持不变；已有项目中的 `.requirements` 数据也无需搬移或改写。

`airules verify` 核对本套装的技能分发。`setup` 通过 Codex 原生插件机制安装或复用官方 Ponytail，并设置用户级默认档位。这个设置也影响使用同一份 Ponytail 配置的其他项目和宿主。单次会话的切档或关闭沿用 Ponytail 自身能力。

首次安装后，若 `setup` 报告 `review_required`，在目标项目重新启动 Codex，在启动提示中选择 **Review hooks**，核对 Ponytail 的三项命令并信任、启用认可的 hook。已有会话的 `/hooks` 与 `doctor` 不一致时，以启动复审核对当前插件内容。运行 `python3 ~/.agents/skills/requirement-flow/scripts/ponytail.py doctor` 复查，然后开启新会话。日常直接开发；更新后若宿主提示 hook 已改变，再次审阅即可。`doctor` 只读核对配置，`configuration_ready` 表示当前项目的默认档位和 hook 设置已就绪。实际激活可在新会话的首轮 hook 事件中核对。

若报告 `disabled`，表示 hook 已获信任但被禁用；按诊断列出的事件在原生 `/hooks` 控件中启用。未信任与禁用并存时，分别按启动审阅和启用提示处理。

`--codex-home` 选择 Codex 的插件与配置目录。Ponytail 的共享配置文件位于 `$XDG_CONFIG_HOME/ponytail/config.json`，未设置时使用 `~/.config/ponytail/config.json`（Windows 使用 APPDATA）。需要隔离默认档位时，同时指定独立的 `XDG_CONFIG_HOME`。有效的 `PONYTAIL_DEFAULT_MODE` 优先于文件设置；若 `doctor` 报告它覆盖了目标档位，在启动 Codex 的环境中修改或取消该变量，再按 `next_step` 复查。无效环境值会被上游忽略；`source` 指出实际使用 `environment`、`config_file` 或 `builtin_default`。

`ponytail-review`、`ponytail-audit`、`ponytail-debt` 等专项能力按实际需要使用，不是本套装的必经阶段。Codex 中可用 `$ponytail:ponytail-review` 检查当前改动；完整调用方式见[官方命令说明](https://github.com/DietrichGebert/ponytail#commands)。`ultra` 是可选档位，默认仍为 full。日常从需求继续自主执行；本套装的技能可自动发现，也可显式调用 `$requirement-flow`：

```text
让第一次接手的人看懂当前库存业务及这次改动的影响。
继续这个分支，核对已有结论仍适用，补足剩余工作。
检查保存后的回读证据能否证明需求已经满足。
```

轻量工作流不要求项目初始化。已有且有依据的状态、权限、接口契约和例外属于完整范围；出现新的业务约束或证据缺口时，随之调整调查与验法。缺失的业务决定或授权只阻塞依赖部分。

轻量工作流不增加固定阶段、任务卡门禁或审查循环。官方 full 自带的范围检查、复用取向和非平凡改动的测试要求由 Ponytail 原样提供；业务说明、交接和证据工具按需要使用。

## 迁移注意事项

从 Trellis 等已有工作流切换到轻量工作流与 Ponytail 时，安装新工具不会自动停用项目中原有的流程配置。旧入口仍可能要求建任务、计划审批或固定阶段执行。这属于工作流切换时的配置迁移，不能仅据此判断项目业务代码或本套装存在缺陷。

- 按实际安装情况检查 `AGENTS.md`、项目 README、`.codex/hooks.json`、`.codex/config.toml`、项目级 skills/agents 和旧 workflow。只停用或调整与目标工作方式冲突的部分，保留业务规范、验证要求、无关 hook 和其他配置。
- 保留历史任务、日志和项目规范。停用旧流程不等于删除整个 `.trellis/`，也不应自动改写旧任务的状态或批准记录。
- 修改前保存原配置，便于回退；迁移后开启新会话核对实际生效的入口。Ponytail 的原生 hook 审阅与配置检查仍按上面的安装说明完成。

迁移前可按需运行[工作流冲突只读检查](skills/requirement-flow/references/workflow-conflicts.md)，列出候选冲突及需要人工核对的入口。不自动迁移，也不增加日常开发的必经步骤。

```bash
python3 ~/.agents/skills/requirement-flow/scripts/workflow_conflicts.py --project .
```

## 开任务与盘点产品

`$requirement-task 根据这份本地文档新开一张任务卡`，或“继续上次核对门店撤回的任务”。材料可以来自对话、文档或云效。AI 返回任务的全景图入口和结构化记录。

`$requirement-flow 扫描这个模块的现有功能`，或“这份需求刚变了，哪些功能和未完成的任务受影响？”项目模型把任务引用固定到执行时采用的需求和功能版本。最新要求、源码行为、各环境实测可分别查询。项目级模型与离线图页位于 `.requirements/panorama/`。[使用与命令](skills/requirement-flow/references/project.md)

## 已有保障与历史卡

按业务目标和原始工作项找到同一个需求。其结构化模型关联功能、决定、实现、具体验证及下一步。给人看的全景图由它生成，可以从功能钻取实际结果与限制。原始规范、原型、代码、截图和回执继续在项目现有位置维护。历史卡可继续打开，形成新归属时保留指向原件的链接。

需要持久全景图时，按[创建、更新与接手](skills/requirement-flow/references/work.md)使用 `panorama.py`。工具根据预期修订更新一对文件，并提供从模型校验图页的入口。单次局部修改可以直接交付。项目级知识导览沿用[业务说明](skills/requirement-flow/references/business.md)，普通变更记录只承担它本来的用途。

## 阅读需求全景图和项目资料

```bash
python3 ~/.agents/skills/requirement-flow/scripts/reader.py --project /path/to/project --port 8765
```

从项目入口查找需求和功能，打开图页或同版 AI 记录，沿来源核对原件。已有业务 Markdown 可通过 `--entry` 指定，`--tasks` 可指定其他位置。阅读器可显示项目内引用的 PNG/JPEG 截图，逐行查看文本和 `.patch`、`.diff` 补丁，并下载同版 PDF。阅读器仅监听本机，随包提供离线资产，使用 Python 3.9+ 与 Node.js 20.19+。单独读模型、发布新全景图和命令采证只需要 Python。详见[阅读器说明](skills/requirement-flow/references/reader.md)。

在本仓库用保留的合成样例查阅：选择尚不存在的输出目录，准备后启动服务。

```bash
python3 bundles/lite-workflow/__test__/prepare_reader_example.py --output /tmp/requirement-flow-reader-example
python3 bundles/lite-workflow/skills/requirement-flow/scripts/reader.py \
  --project /tmp/requirement-flow-reader-example --entry docs/business/index.md \
  --tasks inventory/docs/copy-decision.md --tasks library/docs/changes --port 8765
```

使用完关闭服务并清理自己创建的样例目录。解析器和浏览器资产的准备配置位于 `reader-build/`，仅维护这些资产时需要安装其中的 npm 构建依赖。

## 可复核的证据

需要保存命令输出或复核输入是否变化时，使用可选的 `scripts/evidence.py`。它只报告执行与显式输入状态，不能代替实际断言或业务验收；原始输出与输入范围、人工环境记录和复验规则见[验证与证据](skills/requirement-flow/references/verification.md)。

当前职责及历史取舍见[设计记录](DESIGN.md)。实际检查、演练和未验证范围见[验证记录](VERIFICATION.md)；文档与组件组合本身不证明跨模型效果。

# LW 研发中的官方 Ponytail

在主会话或全新的开发、代码检查、修复会话中，先判断当前是否为 LW 研发。只读接手、查阅、普通问题及退出 LW 后均跳过。按这一次的职责取用，结束后停止沿用。用户已关闭时不取用。派发时只传本任务明确选择的档位，不传父会话历史、规则正文或已加载结论。

## 在当前工作根取用

已在本会话观察到相同规则的原生注入或读过同一项时，直接使用，避免重复加载。每个独立会话分别判断。缺少事件或需专项检查时按需运行一条，读回 `skill.text` 并实际应用。

```sh
PONY="$HOME/.agents/skills/requirement-flow/scripts/ponytail.py"
python3 -B "$PONY" use --skill ponytail
python3 -B "$PONY" use --skill ponytail-review
python3 -B "$PONY" use --skill ponytail-audit
python3 -B "$PONY" use --skill ponytail-debt
```

- 一般开发先查调用方、已有实现和必要回归。专项分别检查本次改动、指定范围、具体技术债。记录取用项、摘要、实际发现和验证结果。官方检查与 LW 的独立审核分开计。
- 对话中明确切过档，追加 `--session-mode lite`、`full`、`ultra`、`off` 或 `review`。停止指令按 `off` 处理。只把本次会话明确选择交给脚本。原生共享标记可能来自其他会话，不能据此推断。未指定时依次用有效的 `PONYTAIL_DEFAULT_MODE`、共享配置中的 `defaultMode` 和 Full。只有会话能选 `review`。
- 原生插件或相关事件禁用、用户关闭时，返回 `enhancement=disabled`，无技能正文。待审时仅可用已核验的官方文本，说明钩子仍待本人审阅。不要替用户授权、改信任或运行缓存脚本。

## 安装、核对和恢复

```sh
airules install lite-workflow --host codex
python3 -B "$HOME/.agents/skills/requirement-flow/scripts/ponytail.py" doctor --lw
```

常规安装在 Codex 投影成功后调用 `auto`。仅验证或使用 `--skip-vendors` 时不执行。无原生插件时将四份官方技能文本存入 `$CODEX_HOME/lite-workflow/ponytail.json`，缺省根为 `~/.codex`。没有自动发现入口或新增钩子。重装复用已核验的当前版本。私有更新先核验再原子替换。已装的官方插件由 Codex 管理，旧版通过 `codex plugin marketplace upgrade ponytail --json` 升级，随后回读版本和钩子。

`plugin` 是原生安装状态，`resource` 是 LW 实际使用的来源和版本。诊断就绪只表示可用。仅 `use` 回传技能正文和原文 SHA-256。实际应用靠任务结果核查。钩子是否注入需另查新会话的 SessionStart、UserPromptSubmit、SubagentStart 事件及上下文。待审、启用、已加载三者不能混用。

仅增强失败时，安装仍成功并警告，`doctor --lw` 返回非零。说明缺少哪些增强，继续基础开发和查阅。离线时恢复网络后重装。

升级原生插件前，LW 将核验过的旧版技能文本原子保存到 `$CODEX_HOME/lite-workflow/ponytail-previous.json`，不复制或运行旧版钩子。若保存失败，停止升级。若升级中断或新版校验失败，`doctor --lw` 持续报告待升级。此时 `use` 仍会检查来源和关闭设置，重新核验旧文本后以 `resource.kind=native_backup` 返回。此回退只供 LW 读取，原生插件仍由 Codex 管理。原生缓存损坏时先在 Codex 恢复官方插件，再重装 LW。重装确认当前版本可用后清除旧文本副本。

来源冲突时停止附加增强。缓存不符或尚未核验的版本一律不读取其技能正文。由用户检查市场、缓存和来源，保留原文件，更新到支持该版本的 LW 再重试。私有缓存或旧文本副本损坏时，可由本人先移走该文件备查再重装。

## 可选的原生手动入口

仅在用户明确要跨项目安装插件或改共享档位时才运行 `python3 -B "$PONY" setup --default full`。它使用原生安装和经核验的官方配置模块，会影响使用同一配置的其他项目。原生诊断用 `python3 -B "$PONY" doctor --default full`，待审或档位不符返回非零。由本人在 Codex 启动时审阅认可的命令。`--codex-home` 不会切换共享配置目录。后者优先使用 `$XDG_CONFIG_HOME/ponytail/config.json`，缺省为 `~/.config/ponytail/config.json`，Windows 使用 APPDATA。

## 来源与维护

2026-12-12 核对了[官方市场清单](https://github.com/DietrichGebert/ponytail/blob/4b36f09c2754e7663f93afe1ee8b79b684e59356/.agents/plugins/marketplace.json)、[三类事件](https://github.com/DietrichGebert/ponytail/blob/4b36f09c2754e7663f93afe1ee8b79b684e59356/hooks/claude-codex-hooks.json)和[配置顺序](https://github.com/DietrichGebert/ponytail/blob/4b36f09c2754e7663f93afe1ee8b79b684e59356/hooks/ponytail-config.js)。市场跟随 main。[5.3.3 标签](https://github.com/DietrichGebert/ponytail/tree/7801d061243d7b753bad0e0b3c057cd250b11755)和[同版的后续提交](https://github.com/DietrichGebert/ponytail/tree/ebd1742556064e4e87d94a8060ab19626d48bef8)的审核文本与脚本有差异。私有版固定到[5.4.0](https://github.com/DietrichGebert/ponytail/tree/4b36f09c2754e7663f93afe1ee8b79b684e59356)。

更新时从官方提交分别读出 `ponytail_source.py` 所列 `NATIVE_FILES` 和 `skills/<名称>/SKILL.md` 的 UTF-8 原文。以相对文件名、技能名分别为键，使用 `digest` 核对两组内容。核查清单、入口、引用模块、档位和任务边界后才更新固定值。保留兼容的旧版摘要以便识别和恢复。

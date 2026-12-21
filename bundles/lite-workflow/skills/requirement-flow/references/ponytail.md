# LW 研发中的官方 Ponytail

在主会话或全新的开发、代码检查、修复会话中，先判断当前是否为 LW 研发。只读接手、查阅、普通问题及退出 LW 后均跳过。按这一次的职责取用，结束后停止沿用。用户已关闭时不取用。派发时只传本任务明确选择的档位，不传父会话历史、规则正文或已加载结论。

## 在当前工作根取用

已在本会话观察到相同规则的原生注入或读过同一项时，直接使用，避免重复加载。每个独立会话分别判断。缺少事件或需专项检查时按需运行一条，读回 `skill.text` 并实际应用。

```sh
PONY=".agents/skills/requirement-flow/scripts/ponytail.py"
python3 -B "$PONY" use --skill ponytail
python3 -B "$PONY" use --skill ponytail-review
python3 -B "$PONY" use --skill ponytail-audit
python3 -B "$PONY" use --skill ponytail-debt
```

- 一般开发先查调用方、已有实现和必要回归。专项分别检查本次改动、指定范围、具体技术债。记录取用项、摘要、实际发现和验证结果。官方检查与 LW 的独立审核分开计。
- 对话中明确切过档，追加 `--session-mode lite`、`full`、`ultra`、`off` 或 `review`。停止指令按 `off` 处理。只把本次会话明确选择交给脚本。原生共享标记可能来自其他会话，不能据此推断。未指定时依次用有效的 `PONYTAIL_DEFAULT_MODE`、共享配置中的 `defaultMode` 和 Full。只有会话能选 `review`。
- 原生插件或相关事件禁用、用户关闭时，返回 `enhancement=disabled`，无技能正文。待审时仅可用已核验的官方文本，说明钩子仍待本人审阅。不要替用户授权、改信任或运行缓存脚本。

## 在项目根目录检查可选增强

```sh
python3 -B .agents/skills/requirement-flow/scripts/ponytail.py doctor --lw
```

LW 的项目安装同时分发 `assets/ponytail.json`，其中只有版本标识和四份官方文本。安装阶段不启动 Codex。项目副本中的 `auto` 和 `doctor` 只诊断可用性，`use` 仅返回按需核验的技能文本。`setup` 不可用。工具不会自动安装或升级插件、下载私有文本、写入共享配置、信任钩子或启用已关闭的事件。其他套装的用户级 LW 缓存不参与判定。

`plugin` 表示原生安装状态，`resource` 表示 LW 实际读取的来源和版本。已有插件优先。没有插件且设置无冲突时，`resource.kind=bundled` 表示读取了项目私有文本，`hooks.status=not_registered` 表示未注册原生钩子。若插件来源、配置或文本校验失败，报告原因，按 `next_step` 处理，继续基础开发或查阅。检查通过只说明资源可用。实际应用靠任务结果核查，钩子注入需另查相应会话的 SessionStart、UserPromptSubmit、SubagentStart 事件和上下文。由本人决定是否审阅或信任钩子。

## 来源与维护

2026-12-12 核对了[官方市场清单](https://github.com/DietrichGebert/ponytail/blob/4b36f09c2754e7663f93afe1ee8b79b684e59356/.agents/plugins/marketplace.json)、[三类事件](https://github.com/DietrichGebert/ponytail/blob/4b36f09c2754e7663f93afe1ee8b79b684e59356/hooks/claude-codex-hooks.json)和[配置顺序](https://github.com/DietrichGebert/ponytail/blob/4b36f09c2754e7663f93afe1ee8b79b684e59356/hooks/ponytail-config.js)。市场跟随 main。[5.3.3 标签](https://github.com/DietrichGebert/ponytail/tree/7801d061243d7b753bad0e0b3c057cd250b11755)和[同版的后续提交](https://github.com/DietrichGebert/ponytail/tree/ebd1742556064e4e87d94a8060ab19626d48bef8)的审核文本与脚本有差异。项目私有文本固定到[5.4.0](https://github.com/DietrichGebert/ponytail/tree/4b36f09c2754e7663f93afe1ee8b79b684e59356)。

更新时从官方提交分别读出 `ponytail_source.py` 所列 `NATIVE_FILES` 和 `skills/<名称>/SKILL.md` 的 UTF-8 原文。以相对文件名、技能名分别为键，使用 `digest` 核对两组内容。核查清单、入口、引用模块、档位和任务边界后才更新固定值。用 `ponytail_source.py` 的 `store_bundle` 保存核验过的四份原文至 `assets/ponytail.json`，随 LW 升级和卸载。保留兼容的旧版摘要以便识别和恢复。
2026-12-14 又核对了[同为 5.4.0 的原生更新](https://github.com/DietrichGebert/ponytail/commit/5cc61361772831d090f2f4c37129580d3be692ff)。四份技能文本一致，原生脚本有变。LW 分别核对两个已知版本的文件摘要，保留已安装的匹配版本。文件核验通过后若钩子仍为 `review_required`，只有本人能在 Codex 审核，群内普通答复不依赖钩子。

---
name: requirement-task
description: 从对话、文档或工作项查找并接续任务，主会话核实本人选择后登记任务归属，返回项目全景图和原始记录。
---

# 新开与接续任务

先定位用户选定的业务项目根目录。项目可以包含多个仓库。询问、讨论、影响分析和接手只读。只有准备登记且归属未定时，才让产品经理查需求背景、相似条款、同名任务和分歧，列出来源、推荐和理由。新需求交主会话按同级 `lw-rephrase` 将建议归属、关键反例、范围和停止点合成一题，等待本人答复。接续已确认的任务不重复询问。只读查询和已明确的局部文字修正无需额外建卡。规则、权限、写入、范围或验收会变化时，暂停相关修改，回到同级 `lite-workflow` 主入口。

以下命令从本技能目录执行，`$project` 是选定工作根。两个技能共用同一个项目模型。`$intent` 采用[需求与授权示例](../requirement-flow/references/project.md#确认需求与授权)格式。

```bash
python3 -B ../requirement-flow/scripts/project.py --project "$project" resume
python3 -B ../requirement-flow/scripts/project.py --project "$project" resume "核对门店撤回"
python3 -B ../requirement-flow/scripts/project.py --project "$project" open --title "核对门店撤回" --source "docs/spec.md" --requirement R17@1 --data "$intent" --preview
```

- **接手**。先用标识或标题查找。重名时对照来源和范围。核对 `pinned` 与 `current`、每轮方案、证据、差异、缺口、修复批次和下一步。`status` 汇总历史记录，`gate` 表示当前重查结果。正式开发须核实 `gate.deliveryVerified=true`。执行前由主会话再次核对当期条件，遇到暂停时先解决列出的问题。旧卡仍从 `.requirements/active/` 或 `.requirements/archive/` 查阅。
- **接续方案**。只查原选项、理由、适用基线与重评条件，用同级 `requirement-flow/scripts/project.py --project "$project" solutions R17`。已有任务可在 resume 的 `solutions` 查同一份历史。开发前按[方案接续](../requirement-flow/references/solutions.md)核对资料并核验本轮授权和工程审核。
- **登记**。`open --data` 预览返回建议归属、单题 `selected.question` 及执行选项 `decisions[0]`。主会话原样提问并等待。只确认理解不写卡，核验授权后去掉 `--preview`，按原参数写入。只建需求卡用 `register`。
- **继续**。新版任务的 `intent` 指向本人授权原件。业务变化用 `link --data` 只确认差异，`result` 记录说明与缺口。仅将方案延伸到开发时核对返回的 `continuedRound`，采用用例本身不能开工。技术变更按[项目全景图](../requirement-flow/references/project.md)重做相应独立审核。旧任务按原归属、用例与开工决定执行，不能转用新版授权。
- **暂停与恢复**。规则冲突影响同一目标的所有任务。先补正目标、重新独立审核，沿前置任务逐层核实当前交付。`planning` 含 `cases` 时，由实际设计师请全新测试工程师复审新用例稿，方案交稿先后不改变要求。在途修复先查原单，换轮时保留未决缺陷和相应复验。若同端有多个任务，核对草案 `acceptanceTasks` 和功能变更的 `task`。带缺陷延期保留 `checkpoint`，按原批次恢复、复验。

交付命令返回的 `handbook`、`model` 和下一项待办。确认来源不可核实时保留未登记状态或已有草案，不能从文件、聊天转述、页面勾选或命令参数推定授权。

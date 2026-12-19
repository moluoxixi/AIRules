---
name: requirement-task
description: 从对话、文档或工作项查找并接续任务，主会话核实本人选择后登记任务归属，返回项目全景图和原始记录。
---

# 新开与接续任务

先定位用户选定的业务项目根目录。项目可以包含多个仓库。询问、讨论、影响分析和接手只读。只有准备登记且归属未定时，才让产品经理查需求背景、相似条款、同名任务和分歧，列出来源、推荐和理由。此时只问归属三选一，业务规则待本人确认归属后再讨论。接续已确认的任务不重复询问。只读查询和已明确的局部文字修正无需额外建卡。规则、权限、写入、范围或验收会变化时，暂停相关修改，回到同级 `lite-workflow` 主入口。

以下命令从本技能目录执行，`$project` 是选定工作根。两个技能共用同一个项目模型。

```bash
python3 -B ../requirement-flow/scripts/project.py --project "$project" resume
python3 -B ../requirement-flow/scripts/project.py --project "$project" resume "核对门店撤回"
python3 -B ../requirement-flow/scripts/project.py --project "$project" open --title "核对门店撤回" --source "docs/spec.md" --requirement R17@1 --preview
```

- **接手**。先用标识或标题查找。重名时对照来源和范围。核对 `pinned` 与 `current`、每轮方案、证据、差异、缺口、已用修复轮次和下一步。`status` 汇总历史记录，`gate` 表示当前重查结果。执行前由主会话再次核对当期条件，遇到暂停时先解决列出的问题。旧卡仍从 `.requirements/active/` 或 `.requirements/archive/` 查阅。
- **接续方案**。只查原选项、理由、适用基线与重评条件，用同级 `requirement-flow/scripts/project.py --project "$project" solutions R17`。已有任务可在 resume 的 `solutions` 查同一份历史。开发前按[方案接续](../requirement-flow/references/solutions.md)核对资料并另核开工决定。
- **登记**。向本人说明新开需求、补充现有需求或独立任务的差别。预览返回的 `candidates` 用于消歧，`decisions` 给出确认句。新建需求连同首项任务使用 `--new-requirement "名称"`，只建需求卡用 `register`。已有需求用 `--requirement 标识@正式修订`，尚无正式版用 `@0`。省略两者代表独立任务，仍须本人明确选择。只有主会话收到本人完整确认句并核实后，才可按原参数移除 `--preview` 写入。
- **继续**。登记只保存归属。用 `link` 记录采用版和各仓基线，用 `result` 留下工作说明与缺口。独立任务扩围须先查归属，确认后用原任务 `link`，需求侧保留旧成果和归档引用。已恢复或换基线后，重送旧决定只查原回执。确有新的本人决定才再变更。按[项目全景图](../requirement-flow/references/project.md)办理草案、独立审核、用例及方案确认、分层归档。
- **暂停与恢复**。规则冲突影响同一目标的所有任务。先补正目标、重新独立审核，沿前置任务逐层核实当前交付。新用例稿由实际设计师请全新测试工程师复审，方案交稿先后不改变要求。在途修复先查原单，换轮时保留未决缺陷和相应复验。若同端有多个任务，草案中的功能变更写明所属 `task`，延期部分继续跟踪。

交付命令返回的 `handbook`、`model` 和下一项待办。确认来源不可核实时保留未登记状态或已有草案，不能从文件、聊天转述、页面勾选或命令参数推定授权。

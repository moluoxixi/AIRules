---
name: requirement-task
description: 根据对话、文档或工作项新开任务卡，定位并接续已有任务卡，返回同源全景图中的任务入口。
---

# 新开与接续任务卡

“开一张任务卡”使用 `open`；“接着做上次的任务”使用 `resume`。从用户选定的项目或 worktree 操作。若目录包含多个子仓，沿用已有的项目全景图根目录。业务咨询和简单修改可以直接处理。

与本技能同级安装的 `requirement-flow/scripts/project.py` 是两个技能共用的发布入口。下面的路径相对于本 SKILL 所在目录，`--project` 取项目根的绝对路径。

```bash
python3 -B ../requirement-flow/scripts/project.py --project "$project" open --title "核对门店撤回" --source "本次对话" --detail "核对撤回后的状态回读"
python3 -B ../requirement-flow/scripts/project.py --project "$project" resume "核对门店撤回"
```

新开时保留原话或材料中的目标，用项目内路径、云效链接或对话描述标明来源。材料可来自多个地方，外部编号可选。成功后交付命令返回的任务图页及 AI 记录；已有证据再关联产品需求版本和系统状态。开卡本身只产生任务。

接续时可用任务标题或图页里的内部标识，重名时用来源与范围辨认。读取当时需求、功能、基线、结果和缺口，再核对当前检出。早于项目全景图的卡，仍从 `.requirements/active/` 或 `.requirements/archive/` 打开原有 `model.json` 和 `handbook.html`，保留其身份与附件。涉及产品规则变更或功能盘点时按 [项目全景图](../requirement-flow/references/project.md)维护。

# 并行开发与集成

## 选择分工

先用 `split-tasks` 拆出可独立演示的业务结果、真实依赖和共同写入点。单人能完成的工作交给负责人实施、自测，再交独立测试工程师验收。分工前用 `files` 标明可写范围，未改调用方、契约和验证依据单列在 `inputs`，逐项核对最终候选。不同正式任务沿用 `prepare.dependencies`，必须等前置交付通过。一次交付内需要多人写入时才用以下分工。先约定接口、唯一写入人、集成负责人和共同验法。

- 同一项目内各端文件、职责能完全分开，可沿用[分端开发](../../requirement-flow/references/project.md#分端开发)。多份分工都要覆盖授权清单。无法隔离、共享生成文件没有唯一写入人或环境不足时，先收窄分工或串行。
- 独立仓库各在本仓授权、登记、审核。按共同发布组合列出各仓候选、接口和真实联调证据。一个仓库的回执不能授权另一个仓库。
- 同仓并行优先独立 worktree。只在获准的本地工作范围操作。核对原分支、工作区和已有改动。从干净基线建立本轮专用集成分支，每份分工用独立分支和项目外独立 worktree。用 `git worktree add -b` 创建空闲路径，记录真实绝对路径。不得强制切换、重置、覆盖已有分支或自动推送。

## 在原项目派单

主会话、角色核验、派单与证据登记始终在集成项目根运行。首次 `develop --action open` 在[分端参数](../../requirement-flow/references/project.md#分端开发)基础上指定 `git`，各项给出 `branch`、`worktree`，必要时给 `after` 前置分工。下例的基线须替换为完整提交号。只在获准文件清单完整时使用。

```json
{
  "git": { "branch": "lw/orders", "base": "<git rev-parse HEAD>" },
  "lead": "orders",
  "part": "orders",
  "parts": [
    { "id": "orders", "scope": ["管理端", "服务端"], "files": ["api/orders.py", "ui/orders.ts"], "branch": "lw/create", "worktree": "/work/create" },
    { "id": "lists", "scope": ["管理端"], "files": ["ui/list.ts"], "branch": "lw/list", "worktree": "/work/list" },
    { "id": "notice", "scope": ["服务端"], "files": ["api/notice.py"], "branch": "lw/notice", "worktree": "/work/notice", "after": ["orders"] }
  ]
}
```

1. 同轮后续开单只传 `{"part":"lists"}` 等标识。无前置且无写冲突的任务并行。新分支开工前须快进到当前集成提交。先在主目录执行派单的 `launch.argv`，再把写入和自检限定到 `launch.worktree`。只提交本项文件，交稿的 `candidate` 写当前完整提交号，`files` 列相对路径与实际摘要。工作区须干净，先核收再合并。
2. 每收到一次有效 `collected`，指定开发者核对 `merge` 的目标分支与提交，确认当前分支和干净状态后在集成目录按提交号逐个本地合入。核对实际差异并跑相关检查。冲突、越界或失败时保留原单、工作区和现场，不解锁后续。需要改变分工时按原流程结清在途单再开新轮。
3. 前置已经核收、合入且检查通过，才将尚未开工的依赖分支快进至集成分支并派单。中断后用 `resume` 查本轮 `gate.merge` 或对已核收单用 `inspect` 查下一份 `merge`。以原件和当前 Git 祖先关系为准，已经合入的不重复合并。进展原件保存在主项目，文件证据从本单 worktree 核对。
4. 全部合入后原单 `inspect` 取得含集成提交的 `summary`。指定人按[汇总协议](../../requirement-flow/references/project.md#分端开发)验证并签回，审核、联调和独立实测使用该集成版本。汇总不能代替审核。独审发现缺陷后，修复工程师按 `integrationBranch` 在集成分支续修，交回修复后的完整提交号和全部文件摘要。独立复审和复测只认新候选。最终确认各分支已合入、没有待处理内容或复验后，只清理本次创建且归属明确的临时 worktree，保留集成结果。

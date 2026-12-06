# 任务、产品需求与产品功能

项目的持久入口为 `.requirements/panorama/model.json` 与同目录 `handbook.html`。网页通过锚点定位任务、需求版本和功能观察。同一模型提供当前口径与每次任务的历史引用。旧卡继续按原路径读取。以下命令在本技能目录内运行，`$project` 为业务项目的根路径。

## 从系统盘点功能

```bash
python3 -B scripts/feature_scan.py --project "$project" --scope busyming-merchandising-h5/src --match 撤回
```

有明确功能时，先在有索引的子仓向 `codegraph_explore` 提一个具体问题。传实际子仓的 `projectPath`，用入口符号、组件或文件名作 `query`，例如 `MdReviewActionBar MdReviewSessionView mdReviewBackendPort`，先限制 `maxFiles: 2`。只有图谱没有回答的权限、写入或回读继续追查。MCP 不可用时可运行 `codegraph explore --path "$repo" --max-files 2 "入口符号 调用方"`。找不到索引直接按下面的源码线索继续。跨仓 HTTP 边界分别以请求端点、服务映射核对。

首次全模块盘点可先运行上面的扫描，加 `--summary` 查看分仓入口样例、范围与截断，再选择需要追踪的调用图；选择实际模块、入口和相关仓，可多次传 `--scope`。结合扫描报告检查覆盖的代码版本、工作区修改、截断和遗漏。菜单与 H5 路由能提示用户入口；API、消息和定时任务也可能独立完成业务。菜单名称没有包含业务词时，可缩小目录后去掉关键词重查。

索引可能落后于工作树。有疑问时可用 `codegraph status --json "$repo"` 查索引时间，并针对受影响文件比对当前行和内容；即使工作区干净也应核对决定结论的依据。功能记录保存确认过的行为、适用条件和可重查的源码或实测材料；图谱全文无需粘入卡内。

沿入口读操作条件与调用，确认谁能操作、影响什么对象、操作后什么变化能被回读。相同业务结果沿用稳定功能，保留多端、角色、环境的差异。用具体文件、提交或实测观察作为来源。建议在本次任务的结果中留下查过的范围和缺口；未发现旧入口时复核权限、配置、改名和部署依据。Git 仓中跟踪的文件与未被忽略的本地新增分别标明；被 Git 忽略的文件不计入此次功能盘点。合并或变基过程中，把受冲突影响的入口列为待核实，解决后复扫再更新对应的产品功能。扫描候选本身不证明功能可用。源码外的动态菜单、闭源依赖和线上权限只在取得证据后计入已核实范围。

```bash
python3 -B scripts/project.py --project "$project" feature --title "门店撤回待审核提交" \
  --detail "$observed" --source "$evidence" --environment "$environment" --role "$role" --baseline "$baseline"
```

输出的 `id` 为本地引用，`revision` 是本次观察对应的版本，用来固定任务关联；后续更新时传 `--id` 和 `--revision`，其值取最近读取的 `latestRevision`。同名但确属独立的产品条目可用 `--new` 创建。代码基线填实际仓库与提交，必要时注明未提交差异；环境实测填实际环境、角色和观察到的部署标识，部署号未知时写明。最新源码观察与各环境最后核实的行为各自保留。

## 需求迭代与当时的任务

根据原始材料和业务意图归属到已有产品需求。云效等外部来源沿用目标项目的授权读取入口；陈列的项目约定见[原有卡的来源核验](work.md)。只调整措辞或补做测试，可以沿用原需求版本；受影响的业务规则经确认后，登记新口径、原话或条款及可追溯来源。拟议方案或冲突条款先记录到任务。无需云效或第三方需求编号。

```bash
python3 -B scripts/project.py --project "$project" requirement \
  --title "$title" --detail "$rule" --source "$source" --feature "$feature"
python3 -B scripts/project.py --project "$project" link "$task" \
  --requirement "$requirement@1" --feature "$feature@1" --baseline "$repo_commit"
python3 -B scripts/project.py --project "$project" requirement --id "$requirement" --revision 1 \
  --title "$title" --detail "$confirmed_change" --source "$new_source" --feature "$feature"
python3 -B scripts/project.py --project "$project" resume "$task"
```

更新需求时核对其影响的完整功能集合。复查共享状态、调用方、权限和例外，按需要调查新增关系；只在取得实现或环境证据后追加相应功能观察。任务仍沿用当时指定的版本；执行中确实改用新版本时追加一次 `link`，保留前一次上下文。跨仓基线可重复传 `--baseline`。尚无正式需求的排查也可先开卡。重要结果使用 `result TASK --detail … --source …`，任务有多个上下文时用 `--context N` 指定当时的那一版，用 `--gap` 写明尚待核实的部分。

交付时运行 `project.py --project "$project" check` 核对图页与模型；模型完好且图页需要重新生成时用 `repair --revision N`。附件、部署及业务结论再按[验证与证据](verification.md)分别核对。

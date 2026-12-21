# 任务、产品需求与产品功能

项目的持久入口为 `.requirements/panorama/model.json` 与同目录 `handbook.html`。网页通过锚点定位任务、需求版本和功能观察。同一模型提供当前口径与每次任务的历史引用。旧卡继续按原路径读取。以下命令在本技能目录内运行，`$project` 为业务项目的根路径。

## 从系统盘点功能

先核对本人允许查阅的仓库与目录。只选子目录或单文件时，逐项传 `--scope`，不要省略范围或改传共同的父目录。下例只查该仓的 `src`。省略范围会扫描整个项目，仅限已授权整个项目时使用。

```bash
python3 -B scripts/feature_scan.py --project "$project" --scope busyming-merchandising-h5/src --match 撤回
```

有明确功能且已获整仓授权时，先在有索引的子仓向 `codegraph_explore` 提一个具体问题。传实际子仓的 `projectPath`，用入口符号、组件或文件名作 `query`，例如 `MdReviewActionBar MdReviewSessionView mdReviewBackendPort`，先限制 `maxFiles: 2`。只有图谱没有回答的权限、写入或回读继续追查。MCP 不可用时可运行 `codegraph explore --path "$repo" --max-files 2 "入口符号 调用方"`。找不到索引或仅获局部授权，直接按选区内的源码线索继续。跨仓 HTTP 边界只核对已授权的请求端点与服务映射，越界处说明缺口并停止。

`dirty` 只反映所选范围内的修改。未授权整仓时不检查仓外或选区外的 CodeGraph 索引。Git 查询按选区逐项执行，单文件不枚举同级文件。提交树两侧出现文件与目录冲突、移位路径可能在范围外或另一侧提交不可核实时，查看 `incomplete` 和 `warnings`，冲突归属待核实。不要为追查冲突扩查同级文件。Git 配置含可执行过滤器时可能无法安全确认修改状态，此时 `dirty` 为 `null`。

首次全模块盘点可先运行上面的扫描，加 `--summary` 查看分仓入口样例、范围与截断，再选择需要追踪的调用图；选择实际模块、入口和相关仓，可多次传 `--scope`。结合扫描报告检查覆盖的代码版本、工作区修改、截断和遗漏。菜单与 H5 路由能提示用户入口；API、消息和定时任务也可能独立完成业务。菜单名称没有包含业务词时，可缩小目录后去掉关键词重查。

索引可能落后于工作树。有疑问时可用 `codegraph status --json "$repo"` 查索引时间，并针对受影响文件比对当前行和内容；即使工作区干净也应核对决定结论的依据。功能记录保存确认过的行为、适用条件和可重查的源码或实测材料；图谱全文无需粘入卡内。

沿入口读操作条件与调用，确认谁能操作、影响什么对象、操作后什么变化能被回读。相同业务结果沿用稳定功能，保留多端、角色、环境的差异。用具体文件、提交或实测观察作为来源。建议在本次任务的结果中留下查过的范围和缺口；未发现旧入口时复核权限、配置、改名和部署依据。Git 仓中跟踪的文件与未被忽略的本地新增分别标明；被 Git 忽略的文件不计入此次功能盘点。合并或变基过程中，把受冲突影响的入口列为待核实，解决后复扫再更新对应的产品功能。扫描候选本身不证明功能可用。源码外的动态菜单、闭源依赖和线上权限只在取得证据后计入已核实范围。

## 先查已有工作

在当前项目的 Codex 桌面主会话使用以下入口。下文的 `lw_project` 只是调用同一工具的简写。

```bash
lw_project() { python3 -B scripts/project.py --project "$project" "$@"; }
lw_project resume
lw_project resume T01
lw_project solutions
lw_project check
```

需要比较架构方案、单独采用或归档技术设计、从已有方案继续开发时，读[技术方案与设计决定](solutions.md)。同一目标下的各任务共享技术方案的版次与选择，各轮开发仍单独核实开工决定。

`resume` 按任务标识、标题或关键词查找。重名时先对照候选的来源、背景与目标。详情含采用版 `pinned`、当前版 `current`、目标草案、交付轮次、各仓基线和修复批次。接手时先看 `gate`。`gate.development`、`gate.testing`、`gate.deployment` 和 `gate.acceptance` 分别记录当前能核对到的实现、测试、部署与业务验收，依据不足时显示待复验或未记录。主会话按当前原件重查，`gate.status=paused` 时查看 `reason` 和 `next`，按提示补材料、修订或复审。当前核对与历史回执分开展示，`status` 保留当时记录。即使当时已交付，原件变化后仍须先复验，不能沿用当时的归档建议。换主会话只复用仍能独立核查的历史事实，当前操作须核验本人的有效决定。离线图页、旧链接和完成记录均不能批准操作。`gate.status=verified` 也只证明本次核对已完成，执行和归档仍需相应授权。

初次保存遇到中断时，先看项目修订。还没有记录且目标目录为空，可以重试原操作。已有记录时只按当前修订重建缺失的页面，避免重复开卡。目标位置有其他文件就停下保留原件。第一次写入需要同一文件系统支持硬链接，条件不满足时先确认保存位置。若强制退出后在 `.requirements/` 留下 `.panorama-` 开头的临时文件，先核实归属、内容和是否仍有写入，再决定如何处理。

读旧项目不会改写数据。首次获准保存新版可用 `lw_project upgrade --preview`。确认后保存为 `project-panorama/2`，原版次、关联、附件和旧卡入口保留。本人只批准开卡或关联时可用对应命令直接保存新版。旧卡仍从 `.requirements/active/` 和 `.requirements/archive/` 查阅。单卡工具不能发布到项目全景目录。

## ① 选择归属

主会话先请产品经理查相似项，展示建议。下列为互斥示例，根据本人的实际选择预览其中一项。

```bash
lw_project register --title "门店撤回" --source docs/spec.md --key R17 --preview
lw_project open --title "撤回接口" --source docs/spec.md --key T01 --requirement R17@1 --baseline api@a45 --preview
lw_project open --title "核对撤回" --source docs/spec.md --new-requirement "门店撤回" --preview
lw_project open --title "更正文案" --source "本人本次指令" --preview
```

`register` 只建待审卡，无任务时不计完成。已有需求尚无正式版时选择 `R17@0`。省略归属参数表示独立任务。未提供 `--key` 时按来源和对象生成标识。将 `decisions` 中的短句连同实际范围、版本、风险和条件交本人核对。可在一条主会话消息中逐行回复多句。核实后按原参数去掉 `--preview`，回读模型与图页。下文所有带预览的人工操作均按此办理。预览不会建立目录、写回执或派发。

```bash
lw_project link T01 --requirement R17@1 --feature F01@2 --baseline api@a45 --baseline pc@b67 --preview
lw_project result T01 --context 1 --detail "核对接口完成" --source notes/check.md --gap "手机端尚未联调"
```

`link` 追加已核对的固定版本与基线。先采用 A、再采用 B 后，重送当初的 A 只返回原回执。确实要重新采用 A，须取得新的本人原文。独立任务引入新规则，先确认补充已有需求或新建需求，再用原任务关联，需求一侧引用旧回执。关联后按新目标重新审核。历史任务已关联多个需求时，先核清每一项，不能改称独立任务绕过审核。多份上下文的 `result` 须指定采用编号。普通记录只用于说明，无法代替审核、测试和归档。

## 草案与交付轮次

`--data` 接收 JSON 对象，`-` 表示从标准输入读。先将拟议规则、范围和验收条款保留在 `draft`。对象可用需求号、对应任务号，独立任务用它本身的编号。首次 `--revision 0`，更新时指定刚读到的目标修订。已有正式需求与功能在整项归档前继续使用原版。

```bash
lw_project draft R17 --revision 0 --data - <<'JSON'
{"title":"门店撤回","detail":"仅本店待审申请可撤回","source":"docs/spec.md","scope":["电脑","服务端"],"acceptance":["待审可撤回","已审核时拒绝"],"prd":{"version":"v1","source":"docs/spec.md"}}
JSON
```

需要页面时先请审需求依据，完成原型后向新草案补入 `ui`，结构同 `prd`。没有独立文档时，`source` 可说明原始口径，`detail` 写完整目标。适用的文档和原型必须能在工作根核对原始字节。变化、撤权或未决问题会暂停下游。需求草案可另列 `features` 作为既有功能标识，以及 `changes` 中的拟议观察。每项含 `title, detail, source, environment, role, baseline, scope`。更新既有功能另含 `id, base`，独立同名新项须明确 `new: true`。

同一端拆给多个任务时，给每项变更写明 `task`。例如电脑端列表标 `"task":"T01"`，详情标 `"task":"T02"`。列表交付、详情延期时，只合并列表。若同端部分延期又缺少归属，须补正草案、重审、重新核对交付与授权。即使两项采用相同的验收条款，也不能用其中一项代替另一项。

按下一节完成 `requirements` 的两项独立审核后，确认任务拆分。每轮固定目标、范围、原因、环境和各仓基线。

```bash
lw_project prepare T01 --round 1 --data - <<'JSON'
{"scope":["电脑","服务端"],"baseline":["pc@b67","api@a45"],"reason":"补齐失败后回查","environment":"隔离环境","integration":"required","files":["pc/ui.ts","api/withdraw.py"],"dependencies":[]}
JSON
```

`dependencies` 填前置任务号。批准和执行前检查完整依赖链。前置任务的目标、用例、授权或交付依据失效时，先从该任务恢复。新实现还须核对开工时采用的各项前置交付摘要。可用 `acceptance` 选取本任务负责的条款，默认采用适用于本任务的全部条款。单端且本期无需联调时填 `integration: "single"`。未联调不可声称两端通过。每次额外迭代使用下一个交付轮次，保留旧轮方案、评审、结果和证据。提议下版可先记 `result`，正式采用新目标再改 `draft`。

用例或后续核验发现 `kind=rule`，以及 PRD、原型或整项归档复核中任一项未通过或存在未决问题时，当前目标的依赖执行暂停，同一需求下的其他任务也受影响。原件待收讫时就暂停。并行的旧单仍按请求号核实实际创建、终态和双方收讫，保留原件。期间收到的通过结果不放行下一阶段，不交付、不关闭缺陷。先核收原件或核实无有效结果的终态，再请本人裁决，修订并独立复审两项，然后核对受影响的任务。直接换交付轮次、只改修订号、沿用旧决定都无法恢复。

同目标并行审核同时发现规则冲突和代码缺陷时，保留原缺陷和已用额度。所有在途请求结清后可补正规则。两项独立复审通过，带有未修缺陷的任务按原范围、基线、文件、环境、依赖和联调约定开新轮。重新提方案、设计及独立审核用例，核实本人②③。开发者只交回原候选及相同文件摘要，按新规则独立复审后，以原缺陷号登记本轮发现，再交 `lw-bugfix` 处理并独立复验。

退回方案或用例、换轮、改关联或基线、改目标和延期前，先查本轮未结的方案、用例、开发、审核、联调、测试和修复单。开发单已登记但创建结果不明时也不能换稿重派。已有交稿时先核收原件，再另开交付轮次。已登记的代码缺陷交修后仍须复验，在途批次和未修复缺陷不能靠换范围跳过。

开发已创建但中断且无有效交稿时，先按原单核实 `stopped`。方案列有 `files` 时，工具记录全部获准文件的当前摘要和缺失状态。未列文件清单时，用 `--action stopped --progress progress.json` 补充进展，可在原单核实终态时一并提供。进展含原 `task, request, version`、进展说明 `detail` 和已写文件数组 `files`，每项含 `source, sha256`。实际未写入时传空数组并说明。改稿、换轮或更改范围前会再次核对原件和已写文件。确知未创建或未加载角色时沿用对应终态证据。

目标上的未分端条款是本期必验项。只有明确限定端的条款才随对应端延期。例如草案中的 `"acceptanceScope":{"离线推送":["手机"]}` 表示仅手机端需要离线推送。条款和端必须已在同一草案中列出，由独立审核员按该版核对。未交付端延期须有该条款的原承诺和本人决定。已交付端的缺项仍须补验。

## 按实际委派核实独立原件

所有正式阶段都经同一入口。主会话指定角色发起人、位置、范围和待审版本，独立审核只读。工具核对宿主原件和项目记录，实际创建、等待、转送与关闭由宿主执行。每次用新请求号，重试查询沿用原号。下面示例省略了实际会话创建步骤。

```bash
lw_project dispatch T01 requirements --round 1 --request req-1 --action open --owner "$pm" --owner-role lw-pm
lw_project dispatch T01 requirements --round 1 --request req-1 --action created --thread "$child"
lw_project dispatch T01 requirements --round 1 --request req-1 --action receipt --data - < "$report"
lw_project dispatch T01 requirements --round 1 --request req-1 --action ack --by main
```

1. 主会话收到 `effect=create` 并确认已落盘才派发。宿主支持 `task_name` 时用返回的 `taskName`。将 `marker` 作为独立一行交给执行者，提供必要依据、权限、验收、版本、剩余轮次，明确全新上下文。执行者的首条命令须单独运行 `python3 -B /实际路径/lite-workflow/scripts/role.py --project "$PWD" --request req-1 --version 版本指纹 lw-pm-review`。工作根、请求号、完整版本指纹和角色按本单替换。核对套装原件后严格按该角色执行。
2. `created` 由主会话核对本单登记时间、原生创建事件、父子关系、隔离、角色和请求版本。同一请求号及版本不能跨任务借用。执行者最后仅返回原 `template` 对象，保留预填字段，把实际结论补入 `report`。主会话给 `receipt` 传该 `report` 对象。工具将请求、任务、阶段、角色、版本、交付轮次与原始最终答复逐一核验。
3. 专业角色请审时，`open` 和 `proxy-open` 都要带 `--owner`、`--owner-role`。产品经理请审需求说明及随附的既有外部材料。LW 交付的原型由本轮实际交稿的设计师请审。技术方案由原交稿架构师请另一位架构师独立评审。用例由交付该稿的测试设计师请审。联调前、后分别由交付本轮实现、联调结果的开发者请审。测试发现的代码缺陷由实际测试执行者发起请修，其余请修由主会话发起。主会话把原件和 `ack` 原样传回，发起人在自己的线程单独回复该收讫 JSON。主会话可用 `--action ack --by owner` 回查。若登记中断，`inspect` 与主会话 `ack` 会核对宿主已有收讫，只补未收到者。双方都收到同一原件才会一次性返回 `advance`。
4. 创建或等待结果不明，用 `inspect` 或 `unknown` 查原单。确有同一请求的失败创建事件且无执行者，用 `uncreated` 后再用 `proxy` 代派。原角色工具根本不可用时，可先用 `open --preview` 看版本；原角色给出包含 `request, task, stage, version, round, delegation` 的结构化原件，末项值为 `unavailable`。核真后由主会话携同原角色信息执行 `proxy-open`。缺失证据保持待审。回传收讫须使用原发起人的最终答复，内容与原单号和回执摘要一致。摘要与明细有冲突时先核对。回传中断只向 `targets` 中未收讫者补送。
5. 完成、取消或异常后，先查原件。有效结论均按原请求收取。确已停止且无有效回执，才可用 `stopped` 关旧单。首次加载角色前就终止时，使用 `--action stopped --thread 实际子线程` 核实创建及终态，不采纳其结果。主会话直派或代派已确知未创建时，先登记 `uncreated`。仍有权限和实际进展时，用新号执行 `--action retry --previous 旧单号 --progress 进展材料相对路径` 重请一次。迟到旧单只查证。修复中断按下文接手。
6. 换主会话后，用原项目、原任务、原阶段、原轮次和原单号查 `inspect`。工具核实旧主会话和执行链。沿用原件和已有收讫，按 `targets` 补传。原主会话发起的请求由接手主会话核收，有专业发起者时仍须取得其收讫。规则冲突或代码缺陷的失败原件可以先按原单核收，修复终态也可以先核实。这些操作不产生开工授权。采纳通过结论、派发或接手修复前仍须核实当前有效决定。执行中断、回传不明或旧链路无法核实，均不得自行创建第二份委派。

### 原型请审

已审需求说明对应的 `ui` 单核收后，以原件的版本和相对路径补入新草案。沿用同一任务和轮次，由交稿会话发起 `requirements`，例如 `lw_project dispatch T01 requirements --round 1 --request ui-review-1 --action open --owner "$designer" --owner-role lw-ui`。产品经理可转交材料，无法替代设计师请审或签收。工具会核对已审依据、交稿单、原件版本、路径与字节摘要，回查原线程的创建、交稿和收讫。改版时先按已审需求重新交稿，再请审新版。

### 各阶段回执

有派单模板时，最终答复只交一个完整 JSON 对象。原样保留外层字段和预填内容，只补 `report`，对象前后不加说明或代码围栏。把反例、依据位置、影响、交接和复审条件写进对应结论。缺少原件时按实际情况报告阻塞，不编造回执。

- 每项审核结论用 `verdict`（`pass` 或 `fail`）、`basis`（非空文字）、`issues`（非空文字组成的数组，无问题写 `[]`）。每个问题写成一条能复查的描述，不放对象。只有证据充分且无未决项才能通过。
- 需求与归档复核的 `report` **只有** `state` 和 `logic` 两项，各自含结论和下表规定的 `coverage`。各覆盖项填非空文字。即使未通过也不在两项旁另加总评、`kind` 或交接字段。只核实本项目的入口、状态及可观察结果。没有页面或持久化时写明调用者收到什么、哪些副作用不应发生。
- 用例、代码、联调及执行审核直接在 `report` 填结论。失败时另填 `kind`，区分规则冲突 `rule`、稿件需修订 `revision`、环境受阻 `environment`。已证实的代码缺陷用 `code`，另按[修复与复验](#修复与复验)提交 `bugs`。核实缺陷时立即读取带时区的当前时间填 `foundAt`，保留取时原件。不得用审查前的时间、派单时间或文件时间代填。只读审用例不执行，也不派修复。

`source` 用工作根内的相对路径，`sha256` 按原文件字节计算。时间使用带时区的 ISO 8601。

| 阶段和执行者 | 原件需要说明 |
| --- | --- |
| `pm` 产品经理、`ui` 设计师 | 产物的 `version, detail, source, sha256`。调研或只交设计时在指定成果处停止 |
| `requirements` 独立需求审核员 | 分别给 `state` 与 `logic` 两个结论，各含 `coverage` 逐项依据。前者逐项说明 `success, refusal, failure, cancel, duplicate, concurrency`，后者说明 `trigger, authority, write, readback, feedback, recovery`。只读或无页面也写清保持现状、禁止写入或结果送达条件 |
| `architecture`、`architecture-review` 架构师 | 用[独立设计与评审回执](solutions.md)，技术方案、独立结论分两个全新会话，按同一方案版次登记 |
| `plan` 开发与 `design` 用例设计师 | 只写派单授权的方案或用例草稿，项目代码与测试此时只读。各给 `version, detail, source, sha256`。缺获准原件时先补齐，不编路径或摘要。用例另给 `gaps` 和 `cases` 数组，每项含 `id, rule, precondition, steps, expected, risk`，其中 `rule` 对应验收条款，`expected` 使用[可核对字段](atlas.md#怎样记录预期和实测)，如 `申请状态：已撤回；通知次数：1` |
| `cases` 全新测试工程师 | 只读审核用例，提交结论，不执行。退回或人工要求修改后用 `revise T01 cases --round 1 --generation 1` 再做 `design` 与 `cases`。修改方案用 `revise T01 plan --round 1 --generation 1` 后重做 `plan`。从当前轮次的 `generation.design` 或 `generation.plan` 取被退回的稿次。省略只对应首稿。重试保持原稿次，不会撤回后来的新稿 |
| `develop` 开发 | `candidate, before, after, methods, interface, data, choices` 各填非空字符串，`files` 填数组，每项含 `source, sha256`。保留模板中已有的 `tdd` 数组。由指定人汇总各端版本、接口约定与责任范围 |
| `pre`、`post` 代码审核员 | 联调前后分别用全新会话提交独立结论。前者核接口和权限等，后者核实际交互与改动。单端可只做 `pre` |
| `integration` 开发、`test` 全新测试工程师 | 提交结论和 `observations` 数组。每条含 `case, scope, environment, input, expected, actual, at, verdict, mode, source, sha256`。按 `acceptanceScope` 核对每条用例的适用端。`mode` 区分 `actual`、`mock`，未执行用 `untested`。实测另有 `readback, assertion`，联调还须 `request, response, write, feedback`。测试有部署或业务验收依据时，另列 `milestones`，每项含 `kind`（`deployment` 或 `acceptance`）、`candidateKey, environment, actual, at, verdict, source, sha256` |
| `fix` 修复工程师 | 给出开发回执所需信息，另含 `rootCause, fixedAt`。修后待独立复验 |
| `archive-prd`、`archive-ui`、`archive-requirement` | 主会话另派独立需求审核员，按选中对象及证据分别给出两项结论，格式同 `requirements` |

每次观察各留一份项目内的 JSON 原件。其 `task, round, stage, version` 取本次派单模板，`dispatch` 取模板的 `request`，`candidate` 是实际实现的候选版本，`candidateKey` 取本次开单输出，`baseline` 是本轮基线数组。`observation` 保存本条观察除 `source, sha256` 以外的全部字段，写好原件后把路径与字节摘要填回对应观察。时间须在本次派单后、原件收讫前，修复前的实测不能替代复测。

每条观察原样沿用对应审核用例的 `expected`。`expected, actual, readback` 各用一段字段文本或 JSON 对象文本，分别与 `assertion` 中相应字段逐项核对。联调的 `write, feedback` 分别列实际写入和反馈对应的字段，可各取 `actual` 的一部分。`response` 仅含请求结果时保留为上下文，包含业务结果时按同样规则核对。详见[示例](atlas.md#怎样记录预期和实测)。例如 `"assertion":{"expected":{"status":"withdrawn"},"actual":{"status":"withdrawn"},"readback":{"status":"withdrawn"}}`。三组字段一致且值相符才支持通过。预期甲收到通知，实测无人收到时，预期写 `{"recipients":["甲"]}`，实际与回读各写 `{"recipients":[]}`，按失败登记。单凭操作成功、退出码或 HTTP 状态不能证明业务结果，模拟或未执行不得作为实测。若已审核的静默校验命令明确约定 0 表示输入合法、1 表示不合法，保留原始进程结果和约定，用正反输入核验调用方实际得到的判定，如 `{"business":{"inputValid":false}}`。回读由调用方重新取得并对照结果，另核对无输出与无写入。缺业务约定、环境报错或进程异常时不得把失败码改写成业务判定。

部署和业务验收各留一份 JSON 原件，沿用本次测试的上述顶层字段，将 `observation` 换成 `milestone`，保存本条记录除 `source, sha256` 以外的全部字段。记录内的 `candidateKey` 与顶层相同。发生时间 `at` 可早于测试派单，须在当前候选登记后、测试回执收讫前。未部署或未验收时省略相应记录。模拟环境、测试桩、只写请求成功的记录不能证明已经部署或通过业务验收。前轮部署日志仅供追溯。

上线和业务验收分开填。`milestone.actual` 是字符串。`kind=deployment` 只记录实际发布结果。通过时填明确的结果，如 `已部署`、`已部署 v1` 或 `发布成功`。将详细过程与原始日志保存在依据中。计划发布、尚未部署、部署失败或随后回滚都不能作为通过依据。`kind=acceptance` 失败时记录实际问题，例如“手机提交后仍显示待审核”。通过时要能逐项核对本轮审核过的业务预期。

- 只有一个适用的用例和终端组合时，可直接写 `申请状态：已撤回；通知次数：1`，字段和值与该用例的预期相符。
- 若 C1 在电脑、手机均适用，`actual` 填下方数组的 JSON 文本，`case` 和 `scope` 沿用本轮标识。其它适用组合也应逐项列出，不得把一个端的结果当成另一个端的结果。
- 只知道“已部署”时，仅记录部署。缺少依据时保留待验证，不凭发布日志推断验收结果。网络头、耗时等上下文与获准的业务字段分开记录。

```json
[
  { "case": "C1", "scope": "电脑", "actual": { "申请状态": "已撤回", "通知次数": 1 } },
  { "case": "C1", "scope": "手机", "actual": { "申请状态": "已撤回", "通知次数": 1 } }
]
```

## 可选的测试驱动开发

仅在本轮选择 TDD 时给 `prepare` 的 JSON 增加 `"tdd":true`。例如本人说“先写条能复现的测试，再修好”。只问“为什么先写测试”时直接解释。普通轮次省略或填 `false` 均可，同轮不可切换，历史记录无需迁移。

- `plan` 和 `design` 新派单带 `tdd: true`。方案阶段可讨论入口，不提前写测试。用例设计师在用例原件和 `design` 报告列出本轮需要先写自动测试的部分。例如下列条目引用同一报告中已有的 C1。每个用例与入口组合只列一次，预期沿用 C1 的 `expected`。默认适用于本轮与关联条款 `acceptanceScope` 共有的端。只测其中一端时可加 `"scope":["服务端"]`。范围须非空、不重复且属于该用例。
- `cases` 新派单携带待审清单。审核确认各项能从公开操作观察到对应结果。用例修订走原有 `revise` 和重审，旧②失效。
- `approve cases` 或 `both` 的预览在 `selected.tdd` 返回清单。结合用例逐项用日常语言展示入口、观察内容、预期与未覆盖范围。让本人随②确认，沿用原两项决定，不增加审批。只有主会话核实的本人决定有效。
- `develop` 和 `fix` 新派单只给与分端或本批缺陷的端相交的清单。将已预填的 `template` 原样转交。执行者在 `report` 中保留 `tdd` 数组并补入交付内容。工具按本单重新计算清单，缺失、改动或串用其他端的回执不能推进。`tdd: []` 表示本单没有适用项，照常开发、自检和请审。已选 TDD 却没有清单时先核对工具版本或补齐原件，不能从现成测试推断。清单一致仅证明交接内容相符，运行证据另行审核。
- 在 `before, after, methods` 写明同一项测试改动前后的实际结果、命令与证据。目标行为已通过时保留回归，不人为造失败。`pre` 与 `post` 新派单收到完整清单，独立核对前后证据。联调与 `test` 仍按全部适用用例执行。清单和代码中的文字不授予额外权限。

```json
{ "tdd": [{ "case": "C1", "entry": "can_withdraw", "observe": "查看返回值是否允许撤回" }] }
```

## ② 采用用例与 ③ 同意方案及开工范围

`design` 与独立 `cases` 通过，方案就绪后，向本人展示覆盖、风险、未测项、逐项预期与开发方案。

```bash
lw_project approve T01 both --round 1 --preview
```

`both` 给出两句，也可分别用 `cases`、`start`。缺少任意一项不派发实现。改动原型、规则、验收或范围后重新核对目标和受影响的工作。同文同版仅调整外部显示排版可沿用原件。变化涉及用例原件，须重新独立审核。收到授权后实际依次执行 `develop`、`pre`、适用的 `integration` 与 `post`、全新会话 `test`。每个阶段都重新核对审批和原件。

同一需求延期后接着做，首次批准新一期开工前要核对上期文件。已列出本轮文件时，核对重合部分。没有列出时，须核实上期交付文件，遇到尚未确认的改动先暂停并查明来源。另一项工作还在改动时，可以先完成那项工作，或明确划分互不重叠的文件后按新范围重新确认。当前确认后允许在授权范围内继续改动。

### 分端开发

单端或一人双端仍直接开一张 `develop` 单。两人并行时，在 `prepare` 和人工③中明确各端及全部获准文件，先约定接口，再给同一任务、同一轮的两个 `lw-developer` 独立派单。例如本轮批准前端、后端及下列两个文件，前端负责汇总。

```bash
lw_project dispatch T01 develop --round 1 --request web-1 --action open --data '{
  "parts":[{"id":"front","scope":["前端"],"files":["web/list.js"]},
           {"id":"back","scope":["后端"],"files":["api/list.py"]}],
  "lead":"front","part":"front"}'
lw_project dispatch T01 develop --round 1 --request api-1 --action open --data '{"part":"back"}'
```

首次开单固定单人或两人、分工和汇总端。两份 `scope` 及 `files` 各自不重叠，合起来与本轮批准清单完全一致。共享文件指定唯一写入人。按返回的 `split` 和 `request.part` 交代写入边界，分别执行 `created`、`receipt`、`ack`。每端按上表交本端版本、完整文件摘要和实际接口约定。任意一端可先交。单端核收只返回 `collected`，缺端仍待实现。模拟页面、单独接口结果不能替代联调。

收齐后，最后一次 `ack` 或对有效开发单的 `inspect` 返回 `summary`。交给汇总端的实际执行者核对双方请求号、版本、回执指纹、接口和文件。该开发者在自己的原线程单独答复完整的 `summary` 值，含 `request` 和 `summary` 两个字段。主会话用汇总端原单号和该答复登记。

```bash
lw_project dispatch T01 develop --round 1 --request web-1 --action summarize --data - < "$summary"
```

只有汇总核验返回 `advance` 才形成整体候选。汇总人用自己的会话发起 `pre`，把两端代码、原始约定及差异交给独立审核员。按需使用前端与后端检查，逐项核对字段、权限、状态和错误处理。阻塞未清不得联调。代码缺陷按下节交修复工程师，修后仍由原汇总人请联调前复审，联调后由实际联调交付人请审。

某端中断先查该端原单，已有有效原件时只补收讫。确认停止且无有效原件后按 `stopped` 核实本端已写范围。当前授权仍有效且有进展时，以新单号执行 `--action retry --previous web-1 --progress progress.json` 接手一次。进展原件含原 `task, request, version`、已完成内容 `detail`、待办 `remaining` 和 `files`。列齐本端已存在文件的 `source, sha256`，尚未创建的文件由工具另行核实。续单继承分工和版本。原汇总端接手后由其新执行者汇总并请审，改用续单号。保留另一端原件和原修复余额，迟到旧稿只查证。

### 修复与复验

`pre`、`integration`、`post` 或 `test` 发现代码缺陷，原结论加 `bugs` 数组。每项给 `id, title, scope, foundAt, source, sha256`，负责人 `owner` 未分配时记“未指定”。每个实测失败的端都要对应缺陷记录，同一端同一缺陷沿用标识。主会话核对权限、待修范围和余额后，`dispatch T01 fix --action open` 增加 `--bug B1` 等本批标识。先写批次，再确认执行者创建和计次，才放行改动。每个原任务默认先有两轮，代派及会话切换不增额。本人明确追加第 3 轮及更多轮次时使用 `budget T01 --limit 3 --preview`，只提高上限且不重置已用轮次。

修复者提交真实变化后仍待复验。重做独立 `pre`、受影响的联调及 `post`，再让新的测试执行者做 `test`，含 `retested` 缺陷号数组和 `regression` 回归依据。最后一次复测覆盖所有未决修复。例如首批修复 B1 后复审发现 B2，第二批修 B2，最终须复测 B1、B2。前批失败记录保留，两个缺陷均关联最终复测。派单在途或缺陷仍待修时先查原单，不能换轮绕过。环境故障恢复后新开交付轮次，须带上仍待复验的缺陷及其适用端、条款、用例标识、前置条件、步骤和原预期，保留必要联调与独立复审。复测须逐条重现原失败输入及预期业务字段，联调发现的失败还须在新联调中复核。跨店撤回被拒与同店已审核被拒是两个场景，应分别记录。无进展、环境或余额不足时保留原始问题、现场和下一步。

修复中断后先查原单。仅当 `stopped` 已核实无有效结果、当前授权有效且已写内容可回读，方可按原批次接手一次。使用 `dispatch T01 fix --round 1 --request fix-resume --action retry --previous fix-1 --progress progress.json`。进展文件包含原 `task, request, version`，`detail` 记录已完成的部分，`remaining` 说明尚待完成内容，`files` 列出原候选全部文件及获准范围内新增文件的当前 `source, sha256`。`retry` 派出前逐项核对原单终态、宿主原件、进展清单与当时的实际文件。接手人可能在主会话补登记 `created` 前已继续修改。登记时核实实际执行者、原单终态、回执指纹及进展清单原件，旧稿不因后续写入重新生效，迟到回执仅供查证。续单交稿、收讫或核实停单进展时，按最新文件逐项回读，遗漏、越界或摘要不符均暂停。不能变更原批次缺陷或重复扣轮。最后一轮已扣时仍可接手本批，不可新开一批。换主会话时核对已登记的上限决定。额度原件无法核实则暂停，按 `budget T01 --limit 原上限 --preview` 重新确认，已用轮次和历史不变。

若原修复中途停止，先收妥旧单，保留现场。若前置刚好换版，而修复者已经启动但尚未登记，用原单号和实际会话标识补记 `created`，核实已发生的执行并保留原件。不要另发相同修复。以下两种情况需要在原目标下重新核对。另一项审核发现规则冲突，或前置任务已经换版交付。用 `dispatch T01 fix --round 1 --request fix-1 --action stopped --progress progress.json` 核实终态和实际写入。有规则冲突就先补正规则并通过两项独立复审。若只是前置任务换版，先核对新的交付依据，不必为此改写规则。按相同范围准备新轮，重走用例审核和人工②③。核对新轮的 `priorFix` 指向旧轮和旧单。上面的 `retry` 命令改用新轮次，`--previous`、进展原件和修复批次仍沿用原单。恢复后由原开发交付人请联调前复审。不可重新派开发覆盖已写内容。

例如 T2 修到一半时已改 A、新增 B，随后前置的 T1 换版交付。先保留 A、B 的进展原件。接手前两份文件都要与进展一致。接手后可以继续改，交稿须列全 A、B 并提供各自最新摘要，即使原开发只交过 A。沿用已扣的修复批次，缺少文件、摘要失效或授权不足时暂停。

在同一主会话中，原额度决定之后若有普通对话导致无法核实，也可重新预览同一上限。预览会把历史调整和实际已用轮次一起计入新指纹。本人回复新的完整确认句后，原决定与已用批次仍可查，余额按上限减去已用批次计算。重复提交不会再增加调整记录。开工决定失效时另核人工②③。

## ④ 分层归档

```bash
lw_project archive R17 solution --revision 1 --preview
lw_project archive R17 prd --revision 1 --preview
lw_project archive R17 ui --revision 2 --preview
lw_project archive T01 task --round 2 --preview
lw_project archive T01 task --round 2 --when-passed --preview
lw_project defer T03 --round 1 --reason "设备尚未到位" --next "恢复后复查移动端" --preview
lw_project archive R17 requirement --revision 2 --preview
```

- 设计仅保存选中版本。技术方案核对已采用版及其独立技术评审。PRD、UI 和整项归档须分别先做对应的独立归档复核。开发、测试、部署和业务验收各自留证。
- 单任务只封存指定轮次。预授权 `--when-passed` 绑定已审用例、实际环境、范围和轮次，全数实测相符才生效。用例、方案或目标改变时重新确认。
- 全部约定任务已交付并完成必验，才能复核和整项归档，单任务可不另行归档。多端交付时按本期实际联调通过并经联调后独立复审的端核对。只写入开工范围但没有适用联调观察的端仍缺联调依据。延期保留原承诺、决定依据和接续任务，按新范围重新复核及授权。恢复时先用 `reopen T03 --round 1 --preview`。重送原延期决定不会撤销恢复。需要再次延期时，请本人重新确认。仅整项归档按获准范围合并正式说明和功能。
- 若上一期任务采用的功能由同次整项归档更新，历史核查按原任务和交付轮次定位正式版本，逐项核对归档复核、回执、实际合并的变更和功能修订。原采用版保留。其他来源造成的同环境同角色版本变化仍须重新核对。
- 若上期已整项归档，恢复延期任务后核对采用版、修订目标并重新审核、开轮。上一期已正式收录的任务若未换上下文或再开轮，按当时的适用端、前置交付摘要和各自正式版本核对整条依赖链。换主会话后，旧版本的归档与开工决定按原项目、原会话和原消息回查。原件缺失、摘要不符或依赖变化时暂停复核。旧交付只保留为历史，不计入本期交付，也不能给本期开工或整项归档授权。
- 一次明确、范围局部、沿用原规则的文字修正，可由主会话直接自检。需要登记时，先用 `open` 的 `--source` 指向修改前的纯文案 `.txt` 原件。改字并自检后，用 `minor T01 --data - --preview` 提供同一路径的 `source, line, before, after` 以及自检 `evidence`（`source, sha256`）。工具按原始字节核对仅这一处勘误，支持“以提交、以保存”改为“已提交、已保存”，或“帐户、帐单、帐号”中的“帐”改为“账”。涉及已关联需求仍需两项有效审核。源码、权限、状态、其他含义不明的修改，以及本人指定全链路的任务按完整流程处理。

## 补录既有事实与中断恢复

旧 `feature`、`requirement` 入口只供本人明确要求补录现行事实时使用。先对照当前代码和实际行为。下式中的 `$quote` 是对应行原文。源码方式只记录 Python 顶层单变量赋值或无装饰器函数唯一返回语句中的单行字符串字面值。说明须与该语句或字面值完全一致。注释、嵌套文本、条件分支及其他语言的片段无法单独证明现行行为，需提供同版实测断言。缺少可核对的证据时保留草案。

```bash
lw_project feature --title "门店撤回" --detail "$observed" --source "$source" --environment "$environment" --role "$role" --baseline "$baseline" --proof src/withdraw.py:42 --quote "$quote" --preview
lw_project requirement --title "$title" --detail "$rule" --source "$source" --feature "$feature" --proof src/withdraw.py:42 --quote "$quote" --preview
```

也可指定 `evidence.py` 生成的测试回执 `--proof 结果.json:日志行号`。引文须为同版日志上的 JSON 断言，包含 `environment, version, input, expected, actual`，预期和实际均与补录事实相符。补录功能时 `--environment` 与 `--baseline` 必须分别匹配该环境和版本。原件注明 `role` 时也须匹配。工具核对位置、摘要和内容，业务含义仍须主会话核对。更新原条目传 `--id` 与最新 `--revision`，`--new` 仅用于同名但不同的业务对象。

写入冲突先回读当前修订和同一请求，禁止直接覆盖。若 JSON 已提交但图页异常，核对原件后用 `lw_project repair --revision N` 重建同版图页，再按原命令重试并运行 `lw_project check`。归档回执和模型同次提交。恢复过程中不要重新派单、再次扣除修复轮次或自行扩大授权。

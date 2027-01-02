# Lite Workflow 0.33.0 试用版验证范围

## 本版检查

[编排与经验入口](__test__/orchestration.test.mjs)核对日常按需复用、手动总结与规则改进的边界。[独立回执](__test__/test_codex_host.py)检查 Codex 摘要和明细中可见的共享记忆调用，覆盖前审、盲探、正常检索和已收原件复核。宿主自动注入与会话回写须在派发端隔离，回执无法证明两者已关闭。

[授权、差异和独验回归](__test__/test_verification.py)在临时项目验证纯方案停止、业务反转、仅追加授权、保留与失效样例、跨目录 Python 与 ESM 调用方、真实 Git 差异、代码前审探针、盲探和实测原件的两次核收。可在 `__test__/` 运行 `python3 -B -m unittest test_verification`。宿主原件使用生命周期夹具，Git、文件读取和项目命令实际执行。核收后用相同候选与契约摘要回读，控制面改版不影响结果。业务材料变化、原件缺失或风险未闭合时拒绝交付。

[差异复核回归](__test__/test_verification.py)还覆盖已核验交付的连续变更、旧用例和只读依据复用、失效交付拒收及前审否定句和范围外说明。[业务断言回归](__test__/test_recovery.py)区分显式领域空值、空串、字段缺失和纯传输结果。

[分层工程题库](__test__/scenarios/benchmarks/README.md)含 12 道题。从仓库根运行 `python3 -B bundles/lite-workflow/__test__/scenarios/benchmarks/validate_benchmarks.py`，检查题面隔离、原项目回归和隐藏判题基线。B05 同会话分轮验收，B07 用两份副本独立对照。正式评测在题库外进行，客户按问作答，功能和过程证据分开记录。基线结果不代表模型表现。

## 0.31.0 历史检查

本版在[生命周期](__test__/test_lifecycle.py)增加 12 个用例，在[业务地图](__test__/test_atlas.py)增加 2 个。核对原话和授权、负责人交稿、指定人审、复用独审例子、前后审与联调、缺陷修复和调用方变化。地图不能显示未发生的审核，缺首测失败或新旧自测原件不能认定修复已验证。

用独立包的查班示例预览确认题。无宿主授权时未写入。用隔离夹具确认一次后，运行真实 Python 筛选，独测只登记一张测试单。交稿后、独测通过后、改动调用方后，`gate.deliveryVerified` 依次为 `false`、`true`、`false`。另测有外部稿的物流纠错，保留需求审核、用例设计、代码前审和独测。

历史的六道正式 LW 题和一次跨端重跑记录都能回读。在物流题的客服导出程序中引入排序错误，21 项检查有一项“客服原始流水”失败。原记录未登记这个程序，仍显示可交付。用本版重新登记时自动纳入 `desk.py` 和 `test_history.py`，同一改动使交付暂停并指出 `desk.py`。恢复原字节后 21 项再次通过。此项复用历史审核与测试数据，独立执行判题程序。自动补查限同目录常见静态导入，其他依赖要明确登记。

独立包在只有 LW 的套装目录中构建。从 0.30.0 双宿主安装升级、重复更新、校验及卸载，逐项比对 443 个受管文件，项目和个人工作流、旧任务记录与手册内容保持一致。两个宿主的安装副本都能在模拟宿主下核验同一旧任务。本人决定、派发和收讫使用夹具，未做新一轮真实多模型对照，未验证真实 Claude Code 派发或 Orca 群协作。

在 macOS arm64 使用 Node 24.18.0 和 Python 3.12.13，完整检查 28 个阶段通过，含 347 项 Vitest、860 项 Python 和 49 项浏览器检查。最低版本 Node 20.19.0 和 Python 3.9.6 的 21 个阶段也通过。两次均按原规则跳过一项 Windows 路径检查。两组测试使用相同的 LW 源码，Vitest 包含部分 Python 测试，不相加计数。

首轮有超时和浏览器缺失。补齐指定浏览器并分开复跑，保留原时限。Orca 离线检查发现架构评审职责表述不全，以及并行开发文档的链接让安装器带入额外的技能入口。修正原文与引用后，离线计划和校验均通过。七个已有配置逐个验证了双宿主安装，另测配置切换和本地修改保护。

## 0.30.0 历史检查

新增 12 个回归检查，覆盖单人合并步骤、只读正反例、局部修正、独审与本人授权不一致时保留审核、修复复审和跨轮复验。另验原件索引与完整回执一致、探索不能充抵规定用例、历史地图可回读，以及执行中、已停止与撤回授权的接续提示。

改动前，用 GPT-6.3 Astra 高推理独立会话跑六个隔离项目，每题分别自主开发、自主开发加独立验收、使用 0.29.0 和使用试验流程。24 次运行共 139 个工作会话，每组首交和交付均通过同一套 83 项检查。另对 12 份使用 SQLite 的交付模拟提交故障。Python 3.9.6 下有 9 份未能正确回滚，同样的代码在 3.12.13 上均通过。试验流程减掉的 10 张派单中有 5 张是单人计划。0.30.0 收紧了试验流程，业务写入保留审例。每组每题只有一次，不能推算总体质量或提速比例。

改造后另做三次隔离验收。只读查班经 4 张派单交付。旧库存单停止后开第二轮，复现并修复提交失败后的回滚问题。手机改约从人为引入过期余位的候选开始，在同一任务实际调用九个岗位，16 张派单经审核、修复、联调、后审与独立实测，预设检查从 13/15 到 15/15。三个问题均复验关闭，其中两项靠额外模拟异常请求或回包触发。三次均沿用一份用户授权，工程开工没有新增人审。产品答复和宿主事件使用隔离夹具，不计入前述对照或真人授权验收。

在 macOS arm64 用 Node 24.18.0、Python 3.12.13 完成 28 个兼容检查阶段，用 Node 20.19.0、Python 3.9.6 完成 21 个运行时检查阶段。两组均跳过一项 Windows 专用检查。独立分发包在隔离目录完成安装、校验、更新、卸载和从 0.29.0 双宿主升级。七种配置和跨配置切换通过，个人与项目自定义工作流的内容和匹配结果保持不变。

## 持续回归范围

[工作流目录测试](__test__/test_workflow_conflicts.py)覆盖项目与个人文件、同名冲突、内容去重、改版和越界链接。安装测试在升级与卸载后逐字比对自定义文件。[跨端复测回归](__test__/test_recovery.py)让两个端分别提交不同订单、请求或操作标识，验证即使两端都报通过也不能交付。独立实测须换新操作，失败记录仍能进修复流程。

[任务回归](__test__/test_lifecycle.py)覆盖独审预期与误判通过、同端分工和共享条款、只审用例再授权开发、缺陷延期与改范围、联调范围、局部原型复审、一次核收及重复调用。用真实 Git 临时仓库验证三份分工、前置依赖、部分合入后续接、汇总版本变化和清理 worktree 后的回读。[宿主测试](__test__/test_codex_host.py)覆盖纯查询、混合撤回、同轮多次单题。宿主使用隔离样本，原话能否正确转换为完整的预期仍需独立业务审核。

独立分发包和远程 CLI 读取同一份技能、岗位和命令。默认安装包含 34 个工作流技能和 11 个默认公共技能、9 个专业岗位、2 个手动命令和 52 条岗位触发条件。独立分发目录的两个入口提供相同功能。不要把套装源码直接复制到安装项目。

| 范围 | 验收标准与入口 |
| --- | --- |
| 真实打包与项目安装 | [安装测试](__test__/lite-workflow-install.test.mjs) 从生产打包器取成品，使用固定的外部样本。核对首次宿主、扩展、双端投影、回执、冲突和卸载。使用真实供应商版本复核时运行下面的 `--distribution` 检查 |
| Ponytail 按需增强 | [插件边界测试](__test__/test_ponytail.py) 核对包内四份原文、插件优先级、关闭、冲突和损坏时的降级。用 `doctor --lw` 检查可用性，用 `use --skill ponytail` 检查返回的正文。两者都不能证明原生钩子已注入 |
| 专业岗位与技能 | [编排测试](__test__/orchestration.test.mjs) 检查九份原件、声明和技能条件。七种配置由[双端校验](__test__/verify_skill_install.mjs)逐个比对。需求审核员、代码审核员在 Claude Code 的工具清单限于只读检索。Codex 的隔离由发起会话提供 |
| 按需设计和独立评审 | [岗位路由](__test__/orchestration.test.mjs)与[安装](__test__/lite-workflow-install.test.mjs)核实四份指引能按角色使用。[方案](__test__/test_solutions.py)核对阻塞不因误判通过、改名或换轮解除，放量前待验不自动阻止开工。[地图](__test__/browser_atlas.py)核对小屏提示及原件边界。测试不判断自然语言设计是否完整。用[四个场景](__test__/scenarios/technical-design.md)另做独立推演 |
| 方案、派单、交付、归档 | [生命周期](__test__/test_lifecycle.py)、[方案](__test__/test_solutions.py)、[归档](__test__/test_archive.py) 覆盖分端采用与开工、前置换版、旧单收讫、多批修复与独立复测、旧修复记录只读兼容、同号缺陷跨版复发、延期后复核、事实补录及接续 |
| 证据与业务地图 | [证据](__test__/test_evidence.py) 覆盖子进程启动时中断。[地图](__test__/test_atlas.py)和[浏览器](__test__/browser_atlas.py)区分争议、已核实归属、引用与缺失原件，复核争议深链、只读目录、跨宿主预览和正式写入 |
| 兼容性 | [兼容矩阵](__test__/run_compat_matrix.py) 按阶段检查覆盖数量与超时。新增、移动或删除测试时，先同步对应组和单文件计数，运行下方的快速检查。跳过项和宿主待验证项以当次报告为准 |

早期版本另用隔离会话演练过两类任务。退款重试只读匹配的项目流程，识别断网时重复退款的风险，复述提问后停止。撤回样例由两名开发者在独立 worktree 编写服务和界面逻辑，合入同一提交后由另外两名执行者分别审核和测试。8 项联动检查和 4 项界面检查通过。样例只使用内存模块，调用方须提供最新状态。持久化、并发与实际通知未验证。桌面审批、正式派单原件链、Orca 群协作和真实业务验收仍需在获准的宿主与项目中核验。macOS 上的本机结果不能代替 Windows、Linux 和操作系统级断网测试。

各平台将生命周期和业务地图分别按完整测试名排序，奇偶位分两批运行。每批 Python 进程限时 60 秒，直接运行的报告须逐项匹配源码声明，重复、缺失或跳过均不通过。兼容矩阵将阅读器、业务地图、生命周期、其余工作流和安装编排分开运行 Vitest，每批限时 180 秒。分批增加了可用总时间。CI 的各平台完整检查任务仍限时 30 分钟，最低版本任务仍限时 15 分钟。

## 复跑

从安装了仓库依赖的根目录运行。使用一次性用户目录，清除继承的 `CODEX_HOME` 和 `CLAUDE_CONFIG_DIR`，文件模式按 `umask 0022` 检查。下列命令假设 `WORK` 是新建的仓库外临时目录。验收记录按需移出后清理临时目录。

```bash
set -e
unset CODEX_HOME CLAUDE_CONFIG_DIR
umask 0022
: "${WORK:?请先指定本次验证的临时目录}"
LW=bundles/lite-workflow
(cd "$LW/__test__" && python3 -B -m unittest test_compat_runner)
node "$LW/scripts/compile.mjs" --check
pnpm run typecheck
pnpm run lint:check
pnpm run build
pnpm exec vitest run "$LW/__test__/orchestration.test.mjs"
pnpm exec vitest run --coverage --maxWorkers=2 --no-cache
pnpm run verify:packed-airules
pnpm pack:project --out-dir "$WORK/dist" lite-workflow
node --import tsx "$LW/__test__/verify_skill_install.mjs" --distribution "$WORK/dist/lite-workflow"
```

建议串行运行整仓检查和兼容矩阵。使用已配好的 Playwright 与 Chromium、Python 3.12 和 Node 24.18.0，按[工作流](../../.github/workflows/requirement-flow-compat.yml)提供相应运行环境。安装镜像和可选配置见[维护指南](authoring/README.md#验证与项目试用)。

```bash
python3 -B bundles/lite-workflow/__test__/run_compat_matrix.py --group full \
  --expected-node 24.18.0 --expected-python 3.12 --report-dir "$WORK/matrix"
```

## 按需复核历史资料

[历史附件检查](../../.github/workflows/historical-evidence.yml)从固定版本 `9a8bfbfc` 单独读取 41 个压缩包。该版本不含之后在本机产生的模型试跑记录。

已有外部归档时，将环境变量 `LW_VERIFICATION_DIR` 指向归档内的 `verification` 目录。以下命令分别复核附件、Skill 试跑、岗位编排和专业能力。后三项需要对应的 2026 年 12 月 15 日样本。检查只读取历史结果，不重新调用模型。

```bash
cd bundles/lite-workflow
python3 -B __test__/verify_historical_attachments.py
python3 -B __test__/replay_skill_trials.py
python3 -B __test__/replay_orchestration.py
node __test__/replay_expertise.mjs --current
```

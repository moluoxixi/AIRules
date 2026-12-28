# Lite Workflow 0.29.0 试用版验证范围

## 本版检查

本版的[工作流目录测试](__test__/test_workflow_conflicts.py)覆盖项目与个人文件、同名冲突、内容去重、改版和越界链接。安装测试在升级与卸载后逐字比对自定义文件。[跨端复测回归](__test__/test_recovery.py)让两个端分别提交不同订单、请求或操作标识，验证即使两端都报通过也不能交付。独立实测须换新操作，失败记录仍能进修复流程。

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

本版另用隔离会话演练过两类任务。退款重试只读匹配的项目流程，识别断网时重复退款的风险，复述提问后停止。撤回样例由两名开发者在独立 worktree 编写服务和界面逻辑，合入同一提交后由另外两名执行者分别审核和测试。8 项联动检查和 4 项界面检查通过。样例只使用内存模块，调用方须提供最新状态。持久化、并发与实际通知未验证。桌面审批、正式派单原件链、Orca 群协作和真实业务验收仍需在获准的宿主与项目中核验。macOS 上的本机结果不能代替 Windows、Linux 和操作系统级断网测试。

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

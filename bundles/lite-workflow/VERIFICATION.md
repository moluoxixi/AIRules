# Lite Workflow 验证范围

日常测试和安装不需要历史附件。可复用的测试与样例在 [__test__/](__test__/) 中，日志、截图、对话和附件包留在仓库外。

## 0.24.0 项目负责人和正式流程共用原件

- 默认版及六种自选配置均完成预览、生成和校验。[负责人职责](skills/lite-workflow/references/lw-lead.md)和[正式流程](skills/lite-workflow/references/flow.md)逐字节一致。默认版仍有九个专业岗位、52 条触发条件，岗位提示长度未变。
- [安装回归](__test__/role.test.ts)在临时项目核对 Codex、Claude Code 两端的文件和派发校验。两端均拒绝派发 `lw-lead`，任一原件被改动时阻止角色加载。用十个模拟 Bot 执行 [Orca 附录](ORCA.md)的 `--plan` 和 `--check`，验证负责人文件、摘要及版本不符时的拦截。未向真实群发消息，未核验三个宿主的实际协作回执。
- 在 Linux、Node.js 24、Python 3.12 下，类型检查、变更文件 ESLint 和打包安装验证通过。按下方命令使用独立的临时用户目录和临时文件目录，全仓 56 个测试文件共 1,022 项通过，跳过一项 macOS 专用检查。临时目录的祖先若有空的 `.git` 占位目录，业务地图测试会把普通目录当作无法核验的仓库。

## 0.23.0 方案设计与独立评审 · 2026 年 12 月 16 日

本地验证使用 Linux、Node.js 22、Python 3.12、Playwright 和无界面 Chromium。安装检查在临时项目中进行。下列结果不证明真实 Codex、Claude Code 或 Orca 成员会按预期协作，仍需在有相应授权和原生回执的宿主中验收。

| 范围 | 观察结果 |
| --- | --- |
| 工作流 | [11 个方案场景](__test__/test_solutions.py)通过。可只建需求或使用独立任务。作者自审、原件变动、版次或基线不符会被拦住。覆盖在途查询、终止交接、退回重审、单独采用及归档、接续开发。旧版已派出的工作按原版核收，未派出的旧授权不能直接开工。宿主事件和用户决定使用测试替身 |
| 只读资料 | 业务地图和手册可查方案版本、候选、反例、取舍与重评条件。核对了隐藏未选材料、原件变化时失去交付依据、手机宽度显示、搜索及跳转。两个浏览器套件共 40 项通过 |
| 生成和安装 | 默认 9 个专业岗位、35 个 Skill，其中有 24 个 Skill 提供 52 条触发条件。7 种配置完成预览、生成、检查和双端临时安装验证，共核对 126 份岗位文件。4 种配置切换通过。使用本地 Git 源和固定版本镜像 |
| Orca | 用模拟的本地成员名单和临时目录，运行 [Orca 附录](ORCA.md)中的计划和核验脚本。负责人及 9 个岗位文件均匹配，架构师有 4 条触发条件。未启动真实 Bot 或发送消息 |
| 回归 | 仓库 56 个测试文件共 1,020 项通过，1 项 macOS 路径检查在 Linux 上跳过。类型检查、变更脚本 ESLint 和打包安装验证通过 |

## 0.22.0 项目内编排 · 2026 年 12 月 15 日（历史基线）

本机候选在临时项目验收。安装器从隔离的本地 Git 分发源和两个固定版本的上游镜像取材。未向远程写入，未发布 npm 包，未修改真实项目或用户级安装。

| 验收项 | 本轮观察 |
| --- | --- |
| 职责和条件 | 仓库只保留 `agents/` 中的 8 份职责。7 种配置的 56 份岗位预览与迁移前逐字节一致。默认 48 条条件，34 个 Skill，新增的 `compose-agents` 只用于维护 |
| [公共安装器](../../scripts/lib/__test__/project-install.test.ts) | Node 和 Python 必需脚本按清单顺序执行。双端只跑一次。校验缺失、摘要不符、改指向、执行失败、未声明的输出。原安装和用户文件保留 |
| [项目自定义](__test__/role.test.ts) | 一份仓管交接方法只给产品和用例设计加条件。验证预览只读、正文独立更新、重复应用、冲突与并发回滚、行业和个人选用、单端切换、卸载重装及撤销。两端 `role.py` 均能按安装清单读取 |
| [七种配置](__test__/verify_skill_install.mjs) | 每种配置核对 8 份 Codex TOML 与预览、8 份 Claude Code 正文与 Codex、受管文件摘要及 32 项第三方文件投影。另用[配置切换验收](__test__/verify_profile_switch.mjs)带项目自定义切换四次配置 |
| 安装器与离线使用 | 打包安装通过。临时移开测试安装器和套装源码，并清空测试进程的 PATH 后，用 Node 运行项目脚本。零售促销只改变产品经理、需求审核员、用例设计师。模拟 0.21.0 结构升级，双端 16 份角色文件与原版完全一致，保留项目规则 |
| 回归 | `pnpm typecheck`、本次变更代码 ESLint、`pnpm verify:packed-airules` 与 56 个测试文件共 1,020 项通过。`node __test__/replay_expertise.mjs --current` 复核 89 条历史记录。没有重跑模型推理，也未验证真实 Orca 或 Claude Code 会话 |

## 复跑当前版本

在已安装开发依赖的 AIRules 根目录执行。测试子进程要使用临时用户目录。清除继承的 `CODEX_HOME`，避免安装用例写到当前宿主，文件模式用例按 `umask 0022` 验证。双端安装脚本在临时项目验证岗位内容、第三方文件和卸载。它从锁定的 Git 版本读取源文件，离线镜像和其他配置见[维护指南](authoring/README.md#验证与项目试用)。

```bash
(
  set -e
  unset CODEX_HOME
  umask 0022
  pnpm typecheck
  pnpm verify:packed-airules
  node bundles/lite-workflow/scripts/compile.mjs --check
  HOME="$(mktemp -d)" TMPDIR="$(mktemp -d)" node node_modules/vitest/vitest.mjs run --maxWorkers=2 --no-cache
  node --import tsx bundles/lite-workflow/__test__/verify_skill_install.mjs
)

# 已安装 Playwright 和 Chromium 时运行。使用系统 Chromium 可指定 RF_COMPAT_CHROMIUM。
(cd bundles/lite-workflow/__test__ && python3 -B -m unittest test_solutions test_compat_runner browser_atlas browser_compat)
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

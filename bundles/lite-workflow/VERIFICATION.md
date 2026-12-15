# Lite Workflow 验证范围

日常测试和安装不需要历史附件。可复用的测试与样例在 [__test__/](__test__/) 中，日志、截图、对话和附件包留在仓库外。

## 0.22.0 项目内编排 · 2026 年 12 月 15 日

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

在已安装开发依赖的 AIRules 根目录执行以下命令。最后一条命令会在临时项目验证双端安装、岗位内容、第三方文件和卸载。它从锁定的 Git 版本读取源文件，离线镜像和其他配置见[维护指南](authoring/README.md#验证与项目试用)。

```bash
pnpm build
node bundles/lite-workflow/scripts/compile.mjs --check
node node_modules/vitest/vitest.mjs run --maxWorkers=3 --no-cache
node --import tsx bundles/lite-workflow/__test__/verify_skill_install.mjs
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

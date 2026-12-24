# AIRules 当前任务与验收

基线：`c30694d03650a8723a6d7a69c7a6624edc354fe9`（2026 年 12 月 24 日，[PR #45](https://github.com/moluoxixi/AIRules/pull/45) 已合入）。本页是唯一现行研发任务入口；不把归档文本中的旧开工计划当作新需求，也不将归档视为验收通过。版本以 [安装器清单](../package.json)、[Common 清单](../common/manifest.yaml) 和 [工作流声明](../bundles/lite-workflow/role.yaml) 为准，源码版本不等于 npm 已发布版本。

## 已交付与证据

- V3 分发已经合入：Common 共享公共能力、五个工作流分别声明兼容版本；按宿主投影安装、独立 Common 保留及更新、离线分发、记忆模式选择、旧安装迁移、受管资产保护与失败回滚。使用方法以 [根 README](../README.md) 为准，不重新安排整套 V3 实施。
- 指定 main 基线的 [普通 CI](https://github.com/moluoxixi/AIRules/actions/runs/51555208607) 最新尝试 9/9 成功，[Requirement-flow 兼容矩阵](https://github.com/moluoxixi/AIRules/actions/runs/51555208629) 最新尝试 14/14 成功。此前取消的作业不作为失败或通过证据。
- Basic Memory 的隔离注册、原有笔记保留、真实 MCP 初始化及工具列表检查有 [脚本](../scripts/verify-basic-memory.py) 和 CI 证据；不等于已登录宿主内的全部工具调用或真实个人资料验收。LW 当前证据和复跑方式见 [VERIFICATION](../bundles/lite-workflow/VERIFICATION.md)。

## 当前仅保留实际验收

| 编号 | 待验事项 | 完成条件 |
| --- | --- | --- |
| V3-01 | Ego Browser 实际浏览器操作 | 在获准的隔离项目中核对安装、命令和技能，再使用 [Ego Browser](../capabilities/ego-browser/skills/ego-browser/SKILL.md) 实际完成指定界面操作，保存候选版本、步骤、预期与实际、截图或操作轨迹。只有命令可用、Playwright 或 Trellis Dashboard CI 成功不算 Ego 实测。 |
| V3-02 | 双宿主已登录实际使用 | 同一候选、同一个隔离合成项目分别在真实已登录 Codex Desktop 和 Claude Code 核验项目级安装、真实入口、技能/工具调用以及其支持的独立子会话。按 [LW 验证范围](../bundles/lite-workflow/VERIFICATION.md) 在支持正式审核的 Codex 项目回读发起、派发、收讫和本人决定原件；Claude Code 的能力单独记录，不要求它提供 Codex 专属凭据。安装/合成测试不替代这些实际操作。 |

上述事项均为待验，不是待实现。缺少获准环境、登录、工具就绪或实际回执时如实标注，保留证据；不得获取或导出用户凭据、真实项目数据或未经授权调用外部服务。先核对最新候选和批准范围，实际操作后由独立会话核验，记录通过、失败、受限及复验结果。未取得业务验收的历史缺口（Orca 群协作、真实业务联调、跨项目和断网等）仍然未验证；与当前范围无关的不自动重新排期或假称完成。

## 历史归档

- [2026-12-24 V3 之前的旧资料](archive/2026-12-24-pre-v3/)：86 个文件按原内容和模式归档，包含 LW 旧任务书、架构图、原型、截图及 OpenViking 旧实施和审核文档。OpenViking 方案退出本轮，不再排期；没有把它标记为已实现。
- [2026-12-09 历史归档](archive/2026-12-09-lw-task-archive/)：三份既有文件保持原样。
- [迁移前原位置快照](https://github.com/moluoxixi/AIRules/tree/c30694d03650a8723a6d7a69c7a6624edc354fe9/tasks) 可还原历史材料中的相对链接。[V3 原设计方案（已关闭 PR #44 历史候选）](https://github.com/moluoxixi/AIRules/blob/0c0105c5b215de7a32854efc99702dff15833260/tasks/airules-distribution-v3.md) 只供核对原需求，不能作为现行待办或历史授权。

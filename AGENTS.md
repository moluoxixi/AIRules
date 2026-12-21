本项目的skills，agents，hooks，rules均采用远程同步方式
本项目对应远程的moluoxixi host，以 bundle 路径全量同步

## Moluoxixi 外部基线维护边界

同步固定外部基线时：

* `bundles/moluoxixi/.sync` 内的源码镜像是指定 commit 的只读、干净输入，禁止在其中修改或提交。
* `bundles/moluoxixi/.sync/rebuild` 是从该 commit 创建的唯一适配 worktree；所有本地改造、包名调整、模板改造和同步测试都在这里完成并用本地 commit 记录。
* `.sync` 不使用额外的 `work/`、`history/` 或 `reports/` 容器；源码镜像、`rebuild`、`scripts` 和清单直接作为同级边界。
* `bundles/moluoxixi/packages` 只能作为 rebuild 验证通过后的导出目标；导出时先清空整个目录，再完整复制 `.sync/rebuild/packages`，禁止在同步决策过程中直接编辑。
* 不再创建或依赖 `bundles/moluoxixi/overlays`，也不得把 `.sync` 复制进安装项目和 npm 包。

外部基线的来源、固定 commit 和本地维护分支只记录在 ignored `.sync` 中；AIRules 仓库远端明确称为 `origin`。

套装专属测试必须放在对应的 `bundles/<role>/__test__/` 中；`scripts/lib/__test__/` 只允许存放不依赖具体套装资产的公共能力测试。
每个内置套装直接声明所需公共能力，`extends_roles` 保持为空。移走其他套装后，仍须能单独构建。交付的完整分发包能独立安装、校验、更新和卸载。

套装维护说明使用普通文档名，由各套装的 README 链接。不要在 `bundles/` 内放置会被宿主自动加载的 `AGENTS.md` 或 `CLAUDE.md`。需要向目标项目写入规则时，使用 `.tmpl` 模板，只在用户选定的安装步骤中生成或更新受管内容。

## GitHub 同步和分支清理

- `main` 为长期保留的默认分支。将改动打成补丁，交给 Codex 内置浏览器中的 ChatGPT 创建 PR 并合并到 `main`，由本会话验收。严禁从本地仓库直接推送到 GitHub。
- PR 合并后立即删除本仓库对应的远端源分支。先核实合并状态、目标分支及已合并的源提交。若 GitHub 已自动删除，确认分支不存在即可。
- 若源分支有新增提交，或还有开放 PR 依赖它，保留并说明原因。保留 `main`、其他未合并分支和本地工作。验收时核对 `origin/main` 的合并结果和远端源分支的删除结果。

## 外部基线同步的许可证策略

项目维护者声明其为外部基线作者。同步、升级或适配该基线时，默认只评估技术行为、功能差异、兼容性和测试，不处理许可证合规问题。

除非用户明确要求：

* 不审计、比较、补齐或校验 `LICENSE`、`NOTICE`、`COPYRIGHT` 等法律文件；
* 不为法律文件建立哈希、来源、账本或其它证明材料，也不因这些材料缺失而阻塞同步；
* 不新增、删除或修改法律文件，已有文件保持原状即可。

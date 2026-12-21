---
name: init-project
description: Initialize or extend a project with the Moluoxixi workflow and AIRules-owned project extensions. Use after installing the Moluoxixi AIRules role, when adding Moluoxixi to a repository, configuring AI coding platforms, or replacing a direct moluoxixi init invocation.
---

# 初始化 Moluoxixi 项目

使用角色自带的包装器完成初始化。首次运行时，包装器根据项目内配套源码构建 Moluoxixi CLI，完成初始化后再注入 AIRules 扩展。保留套装中的 `packages/` 源文件。

## 操作步骤

1. 确定项目根目录，并确认解析后的目录不是符号链接。
2. 根据用户要求选择宿主；请求不明确时先询问。仅在需要核对宿主 ID 或
   输出路径时读取 [platforms.md](references/platforms.md)。
3. 执行：

   ```bash
   node "<skill-root>/scripts/run-role-cli.mjs" --project "<项目根目录>" --platform "<宿主ID>" --yes
   ```

   多个宿主使用逗号分隔，或重复传入 `--platform`。仅当用户明确要求全部
   宿主时使用 `--platform all`。
4. 仅在用户明确授权覆盖受管文件时添加 `--force`。需要开发者标识时添加
   `--developer <名称>`；仅接受受支持的平台和初始化参数。
5. 确认 `.moluoxixi/workflow.md`、目标宿主目录以及
   `.moluoxixi/knowledge/index.md` 已生成。报告扩展摘要中的 created、updated、
   preserved 和 conflicts；退出码 `2` 表示安全内容已安装，但冲突文件被保留。
6. 读取包装器输出的 `freshInitialization`、`bootstrapTaskCreated` 和
   `bootstrapLocalization`，按下方“初始化规范治理”分支处理后再报告结果。

## 初始化规范治理

只有 `freshInitialization` 与 `bootstrapTaskCreated` 均为 `true`，且
`bootstrapLocalization.status` 为 `updated` 时，才允许自动整理。其它情况只审计
并报告 spec/task，不改写、不归档、不删除。

对可证明的首次 bootstrap：

1. 检查 Moluoxixi 生成路径之外的仓库内容，并检查生成的 spec。用户选择或修改过
   的 spec 只进入审计分支。
2. 存在真实代码或既有约定文档时，加载并遵循 `moluoxixi-spec-bootstrap`，依据仓库
   事实重塑 `.moluoxixi/spec/`。满足该 Skill 的完成条件后运行：

   ```bash
   python ./.moluoxixi/scripts/task.py archive --no-commit 00-bootstrap-guidelines
   ```

3. 仓库没有真实代码或约定依据时，重新读取生成的 task 与 spec。仅当 task 仍与本次
   本地化内容一致、spec 仍只有通用占位内容时，精确删除 `.moluoxixi/spec/` 和
   `.moluoxixi/tasks/00-bootstrap-guidelines/`。报告删除路径，并提示项目形成约定后
   运行 `moluoxixi-spec-bootstrap`。
4. 任一生成区域在 init 后发生修改，或证据存在歧义时，保留全部内容并报告差异。
   其它 task 以及上述两个精确目标之外的路径不属于清理范围。

## 知识库扩展

初始化会自动创建：

```text
.moluoxixi/knowledge/
  index.md
  relations.json
  sources/
  library/
```

用户只需把文档放进 `sources/`。Hook 只计算内容 diff 并注入索引与 pending
清单；AI 通过 `moluoxixi-knowledge` Skill 整理 `library/` 和 `index.md`，遇到
实质歧义再询问。钩子不可用时遵循项目规则中的同等流程。

初始化还会在所选宿主的受管规则块（`AGENTS.md` 或 `CLAUDE.md`）中注入临时简体中文约定：新任务标题、
`task.json` 面向人的字段以及 `prd.md`、`design.md`、`implement.md` 默认使用
简体中文；中文标题显式配套 ASCII slug。该约定位于独立的
`AIRULES:MOLUOXIXI-ZH-COMPAT` 标记内，上游提供正式汉化后只删除这个内层块。

旧项目升级或重新初始化时，若提示保留 `platform-files/agents.md`，请核对用户改动和仍引用它的文档。确认内容已迁移到 `agent-files.md` 并更新引用后再清理旧副本。

## 边界

- `bundles/moluoxixi/packages` 是外部基线，不承载 AIRules 扩展。源资产边界见
  [asset-layout.md](references/asset-layout.md)。
- 扩展使用 `.moluoxixi/airules-init-manifest.json` 记录归属，不修改上游
  `.moluoxixi/.template-hashes.json`。
- `sources/`、`library/`、`index.md`、`relations.json` 是项目数据；重复初始化和
  `--force` 都保留。
- 已存在或已修改的 spec/bootstrap task 只审计；自动治理只处理包装器可证明的
  本次首次初始化生成物。
- 扩展安装失败时回滚扩展自己的全部写入；已完成的基线 CLI 初始化保持原状。
- 首次初始化会在项目的 `.airules/moluoxixi/runtime/` 安装 CLI。失败时报告错误并停止。

## 知识扩展维护与卸载

脚本或依赖模块冲突时，安装器会跳过注册，并撤销所选宿主中可核验的受管钩子。
手写命令和无法识别的设置保持原状。未选宿主的钩子可能仍指向冲突脚本，使用前请检查
`uncheckedHooks` 列出的路径。

私有清单记录文件摘要与归属。普通合并不备份整份设置。强制覆盖或从旧版升级时，
必要的备份保存在 Git 忽略的私有目录 `.moluoxixi/.airules-init-backups/`。
卸载前请将清单和备份保留在本地。恢复文件时取原权限和当前权限的交集。
旧备份未记录权限时，在 POSIX 系统上最多允许所有者读写。升级无法清除已经提交到
Git 历史中的旧清单。

如果 1.0 版曾误删手写命令，升级时可能报告配置冲突。卸载时，只有当前配置与
旧版安装结果逐字节相同，才会恢复原件。若配置后来改过，请保留备份并对比两份
配置后再处理冲突。

若要卸载全部已初始化宿主上的知识扩展，请在**卸载套装之前**运行以下命令。
可附加 `--dry-run` 预览。

```bash
node "<skill-root>/scripts/install-extension.mjs" --project "<项目根目录>" --uninstall
```

此命令移除受管钩子、规则块、知识技能和脚本，保留项目知识数据与原生初始化内容。
退出码 `2` 表示发现冲突，未执行卸载。套装卸载器不会自动执行此步骤。

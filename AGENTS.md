# AIRules 项目规则

本项目的 skills、agents、hooks 和 rules 通过 `moluoxixi` host 按 bundle 路径从远端全量同步。AIRules 的远端是 `origin`，长期保留的默认分支是 `main`。

操作前按任务读取规则。涉及多项时一并读取。

- 修改套装、公共能力、测试、安装模板或维护文档时，读[套装开发与分发](.agents/rules/bundles.md)。
- 同步、升级、适配或导出 Moluoxixi 外部基线时，读[外部基线维护](.agents/rules/moluoxixi-baseline.md)。禁止直接编辑 `bundles/moluoxixi/packages`。
- 交付改动、处理 PR、清理分支或同步工作区时，读[GitHub 交付与合并收尾](.agents/rules/github.md)。将补丁交给 Codex 内置浏览器中的 ChatGPT 创建 PR 并合并到 `main`。严禁从本地仓库直接推送到 GitHub。

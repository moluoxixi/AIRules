本项目的skills，agents，hooks，rules均采用远程同步方式
本项目对应远程的moluoxixi host，以 bundle 路径全量同步

套装专属测试必须放在对应的 `bundles/<role>/__test__/` 中；`scripts/lib/__test__/` 只允许存放不依赖具体套装资产的公共能力测试。

套装独立构建、GitHub 同步和分支清理遵循 [AGENTS.md](AGENTS.md)。PR 合并到 `main` 后核实源提交并立即删除对应的远端源分支。保留本地工作和其他未合并分支。

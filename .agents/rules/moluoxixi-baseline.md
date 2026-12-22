# Moluoxixi 外部基线维护

## 工作目录

以 `bundles/moluoxixi/.sync/` 为维护目录。源码镜像、`rebuild`、`scripts` 和清单直接同级存放，不增设 `work/`、`history/` 或 `reports/`。外部基线来源、固定 commit 和本地维护分支只记录在被 Git 忽略的 `.sync/` 中。

## 同步与导出

1. **核对输入**。源码镜像必须保持在指定 commit，工作区干净、只读。禁止在镜像内修改或提交。
2. **适配并验证**。从该 commit 创建的 `bundles/moluoxixi/.sync/rebuild` 是唯一适配 worktree。所有本地改造、包名调整、模板改造和同步测试都在此完成，用本地提交记录。
3. **完整导出**。`bundles/moluoxixi/packages` 只作导出目标。`rebuild` 验证通过后才能导出。先清空整个目标目录，再完整复制 `bundles/moluoxixi/.sync/rebuild/packages` 的内容。

不创建或依赖 `bundles/moluoxixi/overlays`。安装项目和 npm 包中不得包含 `.sync`。

## 许可证策略

项目维护者声明其为外部基线作者。同步、升级或适配时，默认只评估技术行为、功能差异、兼容性和测试。

除非用户明确要求，否则不处理许可证合规。对 `LICENSE`、`NOTICE`、`COPYRIGHT` 等法律文件遵守以下约束。

- 保持原状，不审计、比较、补齐、校验、新增、删除或修改。
- 不建立哈希、来源、账本或其他证明材料，也不因缺少这些材料阻塞同步。

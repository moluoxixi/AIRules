# 历史验收附件收集记录

清单来源：`3ec69092fb4b25b11a9c49db07e74b25d0f22fd6`。本次只补历史附件及导航，不修改产品功能或模型必经步骤。

41/41 项 README 均已收集，清单内缺失项：无。共 34,370 个文件条目（含嵌套 ZIP），包含合成样例、冻结源码、补丁、原始回执、原始输出及失败记录。沿用本目录 ZIP + 逐文件摘要的归档方式，每项独立打包。

每项 README 可直接阅读，点击证据包后解压到该 README 所在目录。跨阶段跳转时同时解压相关包，保持各目录为同级。包内原有 `evidence.zip` 是历史盲测包，与外层新增归档包区分；重放前需继续解压内层包。迁移时复制整个 `verification/`，保留相对结构。

## 版本与原件

清单来源版本只证明引用清单，不作为历史验收运行版本。历史候选均未提交，完整候选 commit 标记为 `unknown`；可确认的基线声明 `9938d04df1db76273b9898a13074e846a67bd0eb` 单列记录。各轮源码以当时快照和摘要为依据，旧回执的 current 不能解读为当前 HEAD 有效。

原位置文件未改写。对 41 份原始 manifest 共 6,557 项原件摘要完成比对，无缺失、无不一致。原 manifest、日志及回执保留历史值；新清单另外记录原件大小/SHA-256、分发副本大小/SHA-256、模式和派生原因。原 manifest 不用于校验已脱敏的派生副本。

[完整证据清单](historical-attachments-manifest.json)包含每个归档文件及内层 ZIP 条目；`!` 分隔嵌套包。外层包与派生 README 的大小和摘要记录在各 item.delivery_files。清单不对自身建立循环摘要；本次新回执另行记录其指纹。

## 敏感排除与范围

排除两份盲测内层包的 `isolated-config.toml`（私有运行配置）。未复制认证文件或真实业务项目原件。个人 home 路径及疑似邮件地址以匿名值分发，相关文件均标记为 derived。合成地址、历史摘要与状态码不冒充新数据。3,745 个内部文件为派生副本，30,625 个内部文件逐字节保留。外层 41 份 README 均为新增归档入口的派生导航副本。

历史快照还提到下列范围外附件，本次未收集，也未声称其缺失；相应不可移植链接改为明确的历史文字引用：

- `docs-layout-2026-11-27/README.md`
- `peer-review-complete-2026-11-27/README.md`
- `peer-review-final-2026-11-27/README.md`
- `review-0.15.1-2026-11-27/README.md`
- `text-overflow-2026-11-27/README.md`

这些目录不属于指定的 41 项，完整清单保留每处受影响引用。原文中的合成故障链接、localhost 地址、已清理目录及回执命令是历史输入/观察，不是仍可访问的服务；不会为它们制造占位文件。

## 本次复核

复核脚本：`roles/requirement-flow/__test__/verify_historical_attachments.py`。检查全部文件与嵌套包的字节摘要、ZIP CRC、安全相对路径，并将 verification 复制到系统临时目录、解压全部 41 包后验证两份审核报告、41 README 及包内 71 份历史报告的导航。合成 fixture 内故意失效的链接不作为人类归档入口检查。临时副本在检查结束后自动清理。

运行：`python3 -B roles/requirement-flow/__test__/verify_historical_attachments.py`。本次结果另存 [最终新回执](historical-attachments-2026-12-01-final-check.json)与[最终新日志](historical-attachments-2026-12-01-final-check.json.output.txt)。[首份新回执](historical-attachments-2026-12-01-check.json)与[日志](historical-attachments-2026-12-01-check.json.output.txt)仍保留；扩大报告导航检查并修复 10 条历史相对链接后，首份回执已不代表最终文件指纹。11 张去重图片均为山水资源或合成业务场景，已检查可见内容。此次不重跑历史模型、浏览器或产品测试，不据归档完整性认定历史业务结论仍有效。

## 附件目录

| 项 | README | 外层 ZIP 字节数 | 历史候选提交 |
| --- | --- | ---: | --- |
| 01 | [peer-review-links-2026-11-27](historical-attachments/peer-review-links-2026-11-27/README.md) | 144144 | unknown |
| 02 | [peer-review-semantics-2026-11-27](historical-attachments/peer-review-semantics-2026-11-27/README.md) | 163619 | unknown |
| 03 | [peer-review-boundaries-2026-11-27](historical-attachments/peer-review-boundaries-2026-11-27/README.md) | 180687 | unknown |
| 04 | [peer-review-visible-2026-11-27](historical-attachments/peer-review-visible-2026-11-27/README.md) | 100226 | unknown |
| 05 | [reader-handoff-2026-11-27](historical-attachments/reader-handoff-2026-11-27/README.md) | 2916249 | unknown |
| 06 | [reader-ui-2026-11-27](historical-attachments/reader-ui-2026-11-27/README.md) | 2825448 | unknown |
| 07 | [reader-entry-2026-11-27](historical-attachments/reader-entry-2026-11-27/README.md) | 2869031 | unknown |
| 08 | [reader-author-anchors-2026-11-27](historical-attachments/reader-author-anchors-2026-11-27/README.md) | 2880342 | unknown |
| 09 | [reader-scope-batch-2026-11-27](historical-attachments/reader-scope-batch-2026-11-27/README.md) | 2912621 | unknown |
| 10 | [reader-summary-pairs-2026-11-27](historical-attachments/reader-summary-pairs-2026-11-27/README.md) | 2919182 | unknown |
| 11 | [reader-model-cache-2026-11-27](historical-attachments/reader-model-cache-2026-11-27/README.md) | 2935708 | unknown |
| 12 | [reader-source-identity-2026-11-27](historical-attachments/reader-source-identity-2026-11-27/README.md) | 2949912 | unknown |
| 13 | [reader-pair-confidence-2026-11-27](historical-attachments/reader-pair-confidence-2026-11-27/README.md) | 3297596 | unknown |
| 14 | [reader-lifecycle-2026-11-27](historical-attachments/reader-lifecycle-2026-11-27/README.md) | 3238238 | unknown |
| 15 | [reader-cold-handoff-2026-11-27](historical-attachments/reader-cold-handoff-2026-11-27/README.md) | 3023939 | unknown |
| 16 | [reader-catalog-consistency-2026-11-27](historical-attachments/reader-catalog-consistency-2026-11-27/README.md) | 3070117 | unknown |
| 17 | [reader-task-context-2026-11-27](historical-attachments/reader-task-context-2026-11-27/README.md) | 3132097 | unknown |
| 18 | [reader-batch-cards-2026-11-27](historical-attachments/reader-batch-cards-2026-11-27/README.md) | 3182962 | unknown |
| 19 | [reader-dependent-sources-2026-11-27](historical-attachments/reader-dependent-sources-2026-11-27/README.md) | 3593177 | unknown |
| 20 | [reader-source-checks-2026-11-27](historical-attachments/reader-source-checks-2026-11-27/README.md) | 3688745 | unknown |
| 21 | [reader-rejected-state-2026-11-27](historical-attachments/reader-rejected-state-2026-11-27/README.md) | 752233 | unknown |
| 22 | [reader-task-recovery-2026-11-28](historical-attachments/reader-task-recovery-2026-11-28/README.md) | 3125596 | unknown |
| 23 | [reader-reachable-context-2026-11-28](historical-attachments/reader-reachable-context-2026-11-28/README.md) | 3136849 | unknown |
| 24 | [reader-navigation-state-2026-11-28](historical-attachments/reader-navigation-state-2026-11-28/README.md) | 3151362 | unknown |
| 25 | [reader-read-failures-2026-11-28](historical-attachments/reader-read-failures-2026-11-28/README.md) | 3185963 | unknown |
| 26 | [reader-catalog-errors-2026-11-28](historical-attachments/reader-catalog-errors-2026-11-28/README.md) | 3197815 | unknown |
| 27 | [reader-frame-status-2026-11-28](historical-attachments/reader-frame-status-2026-11-28/README.md) | 3215922 | unknown |
| 28 | [reader-frame-concurrency-2026-11-28](historical-attachments/reader-frame-concurrency-2026-11-28/README.md) | 3225615 | unknown |
| 29 | [reader-read-order-2026-11-28](historical-attachments/reader-read-order-2026-11-28/README.md) | 3239442 | unknown |
| 30 | [reader-catalog-scope-2026-11-28](historical-attachments/reader-catalog-scope-2026-11-28/README.md) | 3253725 | unknown |
| 31 | [reader-directory-owner-2026-11-28](historical-attachments/reader-directory-owner-2026-11-28/README.md) | 3269668 | unknown |
| 32 | [reader-source-owner-2026-11-28](historical-attachments/reader-source-owner-2026-11-28/README.md) | 3278355 | unknown |
| 33 | [reader-read-lifecycle-2026-11-28](historical-attachments/reader-read-lifecycle-2026-11-28/README.md) | 6501503 | unknown |
| 34 | [reader-pending-proof-2026-11-28](historical-attachments/reader-pending-proof-2026-11-28/README.md) | 3338018 | unknown |
| 35 | [reader-link-description-2026-11-28](historical-attachments/reader-link-description-2026-11-28/README.md) | 3325567 | unknown |
| 36 | [reader-known-errors-2026-11-28](historical-attachments/reader-known-errors-2026-11-28/README.md) | 3338594 | unknown |
| 37 | [reader-recovery-copy-2026-11-28](historical-attachments/reader-recovery-copy-2026-11-28/README.md) | 3350731 | unknown |
| 38 | [reader-pair-errors-2026-11-28](historical-attachments/reader-pair-errors-2026-11-28/README.md) | 3390560 | unknown |
| 39 | [blind-autonomous-2026-11-27](historical-attachments/blind-autonomous-2026-11-27/README.md) | 2464214 | unknown |
| 40 | [blind-business-decision-2026-11-27](historical-attachments/blind-business-decision-2026-11-27/README.md) | 2460311 | unknown |
| 41 | [peer-review-fixes-2026-11-27](historical-attachments/peer-review-fixes-2026-11-27/README.md) | 161474 | unknown |

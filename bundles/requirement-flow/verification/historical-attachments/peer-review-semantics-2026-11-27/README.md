> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# Markdown 语义与证据来源复验

2026-11-27，本地候选，HEAD 9938d04，未提交、安装或同步。

独立全量审查留下两项 Reader 问题：普通文本来源的复制地址未固定版本；目录手写 Markdown 提取与正文实际语义不同。当前以同一 Marked 和离线 parse5 提取目录标题/链接，Python 仍负责文件安全边界；浏览器搜索/摘录复用正文净化后的可见文本。普通来源真实 href 固定单文件摘要，任务模型保留双摘要。

`fixture-r2/` 是人工合成输入，唯一变更前文本保留于 `guide-r1.txt`。`browser-observations.json` 记录实际 IAB 30/31，目录排除隐藏/代码示例、合法规则入口、正文独有词查询、可见代码查询和任务 detail/甲/退款节点均实际观察。搜索器 role 与结果数量的两次错误预期未计通过，按真实 DOM 重新核验。

两处 guide href 在 R1 相同，R1 请求200；替换文本后旧页弹窗拒绝、旧地址新标签明确提示刷新。新目录读取后旧链接仍409，新链接200及R2文本，见 `source-http.json`。刷新后两处 href 同时变为R2摘要。隐藏注释独有词0项，可见代码独有词1项，例外正文独有词1项且原文实际打开。

`candidate-source/verification/peer-review-semantics-check.json` 独立 check 为 succeeded/current。三个 Vitest文件12项通过，内部包含 reader42项/doctor22项等 Python回归，以及类型检查和定点ESLint退出0。current只覆盖回执声明的输入；全仓tsc在采集时通过，跨检出应重新运行 pnpm run typecheck。重放采集命令需省略或替换已清理的TMPDIR。

Worker 两项测试覆盖重复引用取首条、嵌套/转义标签、注释标题、实体和异常请求恢复；Python验证每个catalog只启动一个worker并在正常、入口错误、协议失败、超时后回收。保留20/40文档线性读取断言。Node24.18实际运行，最低20.19声明未在该版本实跑；解析资产重建摘要一致，176612字节。不宣称跨平台新增运行通过。

真实61789入口已重启到候选，原任务 iframe 及外层AI记录读取成功；复验时revision327，较前轮219已被外部工作更新，本轮未修改或复制真实文件。见 real-reader-observation.json。无Claude、当前GPT6.2与Ponytail组合、真实画布悬停或全仓通过的新结论。核心604ea706…bd2f未变。

临时IAB30/31已关闭；临时项目、测试服务及临时环境的最终清理见cleanup.json。仅61789正式预览为用户保留。

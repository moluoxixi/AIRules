> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# Reader 摘要分类与配对入口

2026-11-27，9938d04上的未提交候选。最新独立审查2项P2均认同，无判断分歧；核心604ea706…bd2f不变，未安装、提交、远程同步或流水线。

原生IAB中，details摘要的“现状七天”H3及badge在拟议视图均hidden，正文只有十四天拟议条款。summary保留中性“查看拟议变更内容”，仍可原生开合；复制拟议链接重开结果一致，现状只七天，全部两类都有，fallback隐藏。普通未标记summary原文不改，空普通summary也由回归确认保留。

project-a没有docs/changes，配对只由Markdown链接引入，HTML含真实model-sha256声明。保存view=detail及中文node签收的交接URL后，只删model.json；刷新后保存地址精确说明缺失模型与恢复条件。正文和来源区保留不可用态、提示同一缺失文件，不打开HTML源码。普通无声明、无model的同名handbook控制例仍可通过来源弹窗阅读原文。

project-b显式以--tasks handoffs/elm/model.json启动；删模型后保存handbook链接同样指出实际缺失模型入口。补回两原字节模型并刷新，两个原URL均恢复iframe，无故障提示。project-a/project-b保存的是恢复后的输入，删各自model即可复现。UI细节见ui-observations.json，源映射与特殊片段另有当前自动回归。

reader-summary-pairs-check.json：正式六文件54项全过（role5/search8/metadata4/links20/anchors5/records12，内含reader51、普通doctor22等）；类型/定点lint0，追加ESM临时项目内doctor22实际通过并清理。独立check succeeded/current；同command/roots，旧50项scope-batch等回执只对应各自历史输入。类型检查跨检出需重跑，不推导全仓、最低Node20.19、Windows、Claude或GPT6.2与Ponytail联用。

临时IAB41/42、两个服务和临时根已清理；正式61789只读预览保留，用户原页面不更改。下一次审核仍仅发送“帮我审核 requirement-flow”，不限制范围或结论。

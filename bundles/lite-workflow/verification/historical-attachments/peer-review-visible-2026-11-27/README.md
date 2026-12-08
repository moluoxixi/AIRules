> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 可见内容与折叠复验

2026-11-27，本地候选。原8项已由独立会话确认关闭，本轮针对其后3 P2/1 P3直接路径继续修复：隐藏控件、卡片首段、原生details、标题/链接换行。核心604ea706…bd2f未变，未提交/安装/同步/发流水线。

Markdown先在未挂载的惰性template中解析并整体移除hidden子树，再执行既有DOMPurify安全配置；避免剥除button外壳后泄出隐藏文本。卡片首段、搜索、标题和目录共用可见节点文本规则；保留首段/截断/tooltip，并统一br/块间隔，inline强调仍连接。worker标题/label用同语义边界。

details保留summary为直接子节点，主体仍按容器范围分类；导航到内部标题时展开全部祖先details，不借助新控件或替换原生折叠。IAB33实际默认3个details关闭且summary直接可操作；首标签手动打开和关闭正常，拟议筛选仍保留标签；点击目录/复制URL重载后目标可见且open=true；嵌套实测深链两层祖先均展开；回现状只显示原条款与容器后七天，不混入草案/实测。

hidden button/div/Card独有词搜索均0；确认正文只显示人工确认与可见控件文字。卡片text/title均“现行方案为七天。 Refund Deadline 可以复核。”，不含撤案词。Warehouse Approval页签/标题、Store Confirmation目录/slug、Return Window关联标签一致；WarehouseApproval零项、Warehouse Approval一项；Inline Approval同词强调连接。实际DOM观察见browser-observations.json；fixture为人工输入，未改真实陈列。

当前peer-review-visible-check.json独立check succeeded/current：4个Vitest文件20项（role5/search5/metadata4/links6，内含reader44/doctor22等Python）、typecheck及定点ESLint退出0，17.45s。firstParagraph单元只验证共享提取调用边界，真正hidden/br/details由IAB观察证明。current仅覆盖声明输入，tsc是采集时通过，跨检出重跑pnpm run typecheck。之前18项边界回执因本轮修改已过期，首次启动failed记录仍保留。

Node最低20.19、Windows、当前全仓、Claude或GPT6.2与Ponytail联用未实测。独立原会话定点复核本轮四项的结果写回主报告。临时IAB33已关闭，样例/服务最终清理见cleanup.json；正式61789为用户保留。

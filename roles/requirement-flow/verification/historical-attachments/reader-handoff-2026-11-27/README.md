> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# Reader 交接与热搜索复验

2026-11-27，9938d04 上未提交候选。真实陈列只读；没有安装、提交、远程同步或流水线。原生 IAB 截图已在会话内显示，未另存本地图片。

本轮独立审核全部发现均认同。修复与实际 IAB 结果：当前分类下目录排除其它分类 summary；切分类清除不相容旧章节、保留相容章节，重载一致；指定历史分类已消失时保留分类并说明，只有读者主动选全部才展示未分类原文。精确 ID 优先于别名。含失效依据的首 H1 和同名后续标题保留旧锚点；Rule/Rule/Rule-1 的 ID 不冲突。侧栏选择仅一项，不继承当前分类。1110 字 tooltip 在实际1350×640视口跨8px间隙可进入、滚到底（257.5+623≥880）、读到末尾，Escape关闭；viewport已reset。

## 本地搜索

200篇、3,844,904字节的合成英文字段资料，输入保留在performance-after-removal；删除前p198原文/修订分别为p198-before.md、p198-revised.md。通过真实IAB输入并等到目标结果可见：首次683ms；随后三次323/318/323ms。CDP TaskDuration增量分别0.472127/0.051693/0.032310/0.032913秒。时间包括输入防抖、HTTP和渲染，不等于纯索引时间；没有复刻另一会话的3.86MB输入，不把这些数字当作前后加速比或CI阈值。

旧目录下只改p198，旧词0项且提示原文变化；未改Amber仍1项。刷新后新词1项。再删除p198，刷新前后新词均0项，目录199条；没有缓存旧内容冒充当前来源。每次搜索仍检查当前批次和摘要，复用范围仅有效相同摘要的可见文本及相同文档集合索引。

## 回执与边界

reader-handoff-check.json：四份Vitest共32项（role5/search8/metadata4/links15）、类型检查、定点lint均通过；同一正式配置使用--configLoader runner，旧默认加载器启动失败记录没有冒充通过。current只覆盖回执声明输入，跨检出重新运行类型检查。未跑全仓、最低Node20.19、Windows、Claude或当前GPT6.2与Ponytail联用。核心604ea706…bd2f不变；三份附页入口句对齐核心，本次没有再跑模型行为。

fixture-after保留历史分类已撤下和首H1依据已删状态；history-before.md及terms-before.md可恢复原输入。ui-observations.json记录实际DOM事实。candidate-role和manifest保留当前源码与已采回执；旧阶段附件各自仅证明各自输入。独立交叉审查继续只发送“帮我审核 requirement-flow”，不限制范围或预设结论。

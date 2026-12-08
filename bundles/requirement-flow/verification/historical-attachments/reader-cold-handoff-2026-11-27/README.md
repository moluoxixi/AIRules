> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 冷启动配对、证据共存与原文归属

2026-11-27，HEAD 9938d04上的未提交候选。最新两项P2、两项P3均认同并修复；验收历史指代是执行方漏改，现明确回归各自候选。核心604ea706…bd2f不变，未增加固定步骤或持久关系库。未安装、提交、同步或发流水线。

冷启动增加两种已有正面依据：模型自身精确的protocol.publication.human=handbook.html / agent=model.json；同一Markdown中的受支持任务视图/非空node与同目录model双引用。视图支持省略（默认overview）、overview、detail，空/未知值不作为声明，重复参数按最后值判定。仅含通用work/id/title的普通接口样例，扫描内外都可读。链接意图复用相同URL规范化并先收集，不受模型与图页引用顺序影响。

fixture-protocol为带BOM的明确发布协议模型，缺图；fixture-query-scan和fixture-query-linked分别覆盖目录先弱扫及只沿Markdown发现，两个任务交叉引用顺序，模型分别截断/缺work。各服务第一次冷目录即有两侧具体错误，原文均404，普通工单均200。IAB实际确认协议及detail样例的图页/AI无可点原文入口，提示缺图、JSON无效或缺work对象；普通工单链接保留单SHA。另启动两个全新HTTP进程，分别以default-view.md、overview-view.md为入口，两组四个故障成员也各404、普通工单200。见http-observations.json、supported-views-http.json。

fixture-audit-retirement-initial保留健康初始输入。实际同一服务确认任务后移除两份文件及全部引用，但保留audit.csv：刷新0任务/0错误，再在原路径放普通周排班并重新引用，原文200。最终fixture-audit-retirement保留复用结果。退役不再被无关父目录或资料阻挡；仍有具体任务文件、显式入口或可达引用时保留故障保护。

来源弹窗保存打开时的路由归属。文档/视图/搜索/任务参数/分类改变时关闭并使来源请求失效，同页section及主题重绘不误关。IAB实际从售后七天进入门店十四天草案，完整打开原文后浏览器后退，旧弹窗关闭。再用proxy.py只暂缓guide.md原文请求，返回现行七天后才放行真实200：弹窗仍关闭，旧hash/href为空，当前原文可重新打开。route-observations.json保留事件顺序与实际原文SHA。迟到错误、原生关闭及同页保留控制另由回归覆盖，不冒称全都另做了本轮IAB操作。

常规50个明确健康任务的单次读取结果只适用于对应输入。目录先弱探测、之后才取得作者依据的少数分支，可能重新探测以计算此前未保留的任务摘要；这是避免整库保存原文的取舍，不声称所有分支永不重读。普通JSON仍不做无用canonical，错误缓存仍只保存纯值。

统一检查与完整独立审核结果以仓库verification/peer-review-final.md为准；未返回结论不计通过。当前临时根、八个服务端口和IAB48均已清理，见cleanup.json；真实61789只读预览另行保留。未新增全仓、最低Node、Windows、Claude/Fable或当前GPT6.2与Ponytail联用的结论。

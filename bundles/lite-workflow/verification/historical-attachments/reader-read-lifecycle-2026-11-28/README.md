> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 读页生命周期、局部事实与背景说明

2026-11-28，HEAD `9938d04` 上本地未提交候选。上一完整独立审核关闭277项候选的关窗目录错误原例，另发现同路重绘吞目录故障、关窗吞局部404/409及本页背景提示矛盾三组问题。执行方认同并合并修复；本阶段未提交、安装、同步远程或启动流水线。

Reader JS最终SHA-256 `1015e33a3d7a66ad66461cc2ebf14e4010befd9a4abc7dc1e7ee8f53c3f18f88`；下列六组根IAB属于其前一版8f56，最终追加的共同渲染收尾另有实际红绿重放。核对事实按catalog与语义读页生命周期归属；render/DOM/modal代际只约束对应呈现。theme/同hash不换读页epoch，真实换路由（含离开再返回）换；目录与单来源接受序仍分别保护。局部失败只影响该来源/配对，关闭弹窗不抹掉已得事实。背景按本页最新结果与其余目录待核对分别生成，目录错误自身不夹带本页未核对结论。背景微任务再取latest，已复现的较新proof能保护页面；不声称所有UI更新都是事务化。

后端仍 `cbeefc575845cf6f7c814c7b869fd662ffa2e32beebf7c80e3b9e9a6d08b347d`，核心仍 `604ea7062ead1557030fd3e7fdd0c4c974e8b3e3392990f29b3363bb6366bd2f`。官方Ponytail配置未动，正常路径未增加预检或重试，未新增核心步骤。

## 根会话六组真实IAB

`initial-project/`为相同R1输入，`index-r2.md`撤fast改manual，规程本身始终保留两个章节。`server.py`运行正式Reader，只暂缓已经由真实生产读取产生的结果；不伪造状态、正文、消息或导航。`*-before-recovery.jsonl`、`observed-before-recovery.json`保留恢复前状态，`*-events.jsonl`与`recovery-ui.json`保留后续恢复。

1. CSV实际catalog404暂缓，关窗恢复R2，仅切主题保持同URL；重绘实际读取hub200，再送旧404。旧导航无href，正文仍可读，页头及notice明确“本页原文已重新核对。其余目录尚待刷新核对。”。
2. 入口和邻项健康，删除CSV，实际局部404暂缓；关窗后新ticket实际200，再送404。正文与依据的运价两处均无href，title分别说明缺失路径与恢复/刷新条件；R1四条业务导航仍有效，新回单正文、完整摘要和原文链接保留。
3. 已正常加载A画布，仅将A模型换合法revision2，使旧双摘要AI实际409暂缓。关窗送达后A画布、原网页/AI和A导航撤下；B仍有链接，实际点击加载“任务画布 B”且HTTP200。
4. 旧CSV目录404暂缓，关窗恢复R2，再实际读取当前hub Markdown200。旧404晚到时导航撤下，Markdown正文、64位摘要和原文href保留，本页说明已核对而其余目录待刷新。
5. 同上但hub换版，较新Markdown实际409先显示，旧目录404后到。保留精准本页换版提示，并说明其余目录待刷新；页头/正文不再让人选择空的左侧导航。
6. 业务入口缺失使首iframe实际404，其父复核也实际catalog404后暂缓；恢复R2，保持完整任务URL只切主题，新iframe实际200。先发目录错送达后仍撤旧导航、未核对A画布及原始操作；未把新iframe正常读取自动当完整目录核对。

六组恢复前各只有首次`/api/catalog`一次、无`/api/document-texts`，不靠暗中刷新或整批覆盖。四个目录组主动刷新后实际进入manual并看到“转人工审批。”；两个局部组恢复原字节后实际读回CSV十五元与A revision1双摘要原文。关闭来源后的较新同项、真实leaveback、同章、整批/刷新保护由回归覆盖；本轮根未另开所有控制的IAB，不以此冒充。

主题与原生summary第一次用AX角色定位未匹配，按实际DOM的button/summary改用对应已观察定位后继续；没有修改产品或把定位失败计为产品红测。

## 回执与边界

13项新增中关键业务反例已在旧源实红、修后绿，scope控制直接绿；原VM夹具补实际新增的epoch/dataset字段，未放宽业务断言。8f56候选五Reader285、正式六套290/290、typecheck与10文件lint通过，额外ESM doctor22实际1.837秒通过并清理。原命令、绑定输入和超时不变，采集前后指纹815a9854c4b8549527d2a28c1b9ffed5064a30eda7ef90453f4b52e8620f9158相同。根独立check在归档时为succeeded/current，277旧回执stale。该已验证输入另存`validated-8f56-role/`及manifest，不被后续改写。

收尾追加复查：已核对本页、目录待刷新后，再同路切主题会让待核对提示回到通用说明/空notice。根在IAB104与真实HTTP独立确认，导航仍停用，没有旧入口重新启用，属于显示回退，见`repeat-view-red.json`与事件。MD及正常A的实际调用链另独立复现，VM初次缺phases在业务前退出不计产品红。最终只在成功render仍属当前且目录pending时复用现有refreshCurrentReadState，MD/A两条回归实际先红后绿，不增请求。

根在最终1015e33a的全新IAB105重放同一顺序：真实CSV目录404后暂缓，关窗恢复R2、取得本页MD200，再送旧404、关窗、切主题。切换前后description/notice均为“本页原文已重新核对。其余目录尚待刷新核对。”，notice不隐藏、导航无href；主动刷新后实际到manual。证据见`repeat-view-green.json`与事件。红/绿两套服务、标签104/105及专属临时根清理见`followup-cleanup.json`。最终五Reader287项、正式六套292项、typecheck及10文件lint退出0，额外ESM doctor22实际1.825秒通过并清理。最终回执reader-read-lifecycle-final-check.json与原始输出，原command/roots/runner/maxWorkers/timeout未变，输入前后指纹均f62a6f0999d7b64111a649a681d2e838294ea4c3c11ce510c0e05c3230e0514b。根独立check新succeeded/current、旧290 succeeded/stale，历史不改。current只覆盖声明输入，跨检出需重跑pnpm run typecheck。完整独立审核待冻结后请求，不把292项当整体审核通过。

六个服务、标签98–103及专属临时根已清理，见`cleanup.json`。61789原用户阅读页重载最终JS，正文2129字innerText、830/830且无故障提示，真实陈列只读。正式附件保留，不作为临时目录删除。

没有本轮全仓、最低Node、Windows、当前GPT-6.2与Ponytail full联用或Claude/Fable的新增实测。完整角色快照含未跟踪文件；tracked patch不能替代全量输入。

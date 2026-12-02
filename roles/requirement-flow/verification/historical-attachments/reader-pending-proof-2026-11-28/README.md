> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 已接受的核对事实、链接恢复和在途弹窗

本地未提交候选，最终Reader JS `a9f99be5368ffa532219b2077f75febe5f83f06a9ceeef1e4e56f81321263b05`。上一完整独立审核以1015e33a/215个角色文件为输入，独立292项通过，上轮三组原例关闭；另有正文/任务卡禁用不能恢复或更新原因、同文档章节或任务节点变化后在途弹窗永远加载两项P2。执行方认同；根补查另确认同源新请求仅发起就会丢弃已产生的旧局部404/409。三项已合并修复及实际验证，完整独立审核待新快照，不记整体通过。

## 已确认的修复前输入

根IAB106、正式Reader HTTP，JS1015e33a，业务入口始终健康。运价CSV删除后，生产读取真实产生局部404并暂缓响应；关弹窗，恢复CSV原字节，再次打开同一来源。新请求已发出，服务在实际读取之前停住，尚无任何新结果。释放旧404后，新弹窗仍“正在读取来源…”，正文费用仍有可点的旧单摘要href。此处不能把尚未完成的新请求视为核对成功。见`red-csv-pending-events.jsonl`与`red-csv-pending-ui.json`。旧服务、标签106及已用完的red-csv子目录已清理，父临时目录为后续验证保留，见`red-cleanup.json`。

CSV/A各404/409的实际caller在独立内存夹具中也复现；较新200已经接受时忽略旧错是正确的，另有正控。结束deferred时补送200只作清理，不混入pending阶段的证据。

## 验收输入与责任

`initial-project/`保留最初R1材料。`server.py`围绕当前正式Reader，仅控制真实读取何时执行及真实结果何时送达，不伪造状态、正文或浏览器消息。第二次同源读取会先停在正式读取之前，区分“请求发出”和“已有核对结果”。

实际五组如下，事件见各case的`*-events.jsonl`及`observed-ui.json`；被阻在正式读取之前的pending阶段另有`*-pending-events.jsonl`，未混入清理后送达的成功。

1. CSV先实际404，关窗恢复原字节，第二请求停在正式读取之前。旧404送达时正文及依据禁用、给具体缺失与恢复条件，无关导航与回单保留；取消新弹窗仍不抹故障。第二请求随后实际200，即使弹窗已关，正文与依据恢复单摘要href，strong/code内联节点仍在；再次实点读到十五元CSV、完整摘要。
2. 已正常A画布仅改模型，使首次AI实际409；同样关窗、恢复R1、发第二pending，再送旧409，A画布/原始操作/A导航撤，B仍有效。取消等待不清故障；真实第二200后A导航恢复、背景说明来源已核对但画布未加载，刷新实载A画布。
3. A实际409暂缓，恢复R1，第二请求真正200并先送达。再送旧409，A原画布、原网页/AI、revision1原文与完整摘要保留，B仍有效；把这一正控与单纯发起新请求分开。
4. 任务列表基于R1初次batch已载入，A模型读取在index移除时真实catalog404后暂缓。关窗恢复R2再开A AI，第二请求先pending；旧目录404送达后卡片均停用。第二请求真实200后，A侧栏及卡片标题/AI一起恢复，B仍未核不可点。恢复的AI再实点读revision1，卡片标题再实点实际A画布200，不靠整目录刷新复原。
5. MD从Order实际进入Signed，打开已由生产读取200但未送达的回执；真实浏览器Back回Order，pending弹窗立即关闭并清正文/摘要/href，旧200送达不重开。重新打开同一回执实际显示签收文字及64位摘要，不再永久加载。

CSV标签的strong/code覆盖见`case-inputs/csv-hub.md`；章节覆盖见`case-inputs/section-hub.md`，应用到各自initial-project的hub.md。卡片R2见`index-r2.md`。其他材料沿用initial-project。较新具体404/409的原因更新、冷未知目标、撤声明、初始生成禁用span以及任务节点pending控制由相关回归覆盖，不冒充另做根IAB。

生产事实只用scope/已接受顺序，移除按请求发起取消事实的门槛及frame专项特例。已退化链接保留原净化anchor/用途，当前a/span双向更新、版本URL重新校验、作者锚映射双向维护；初始typed span也注册。父Markdown已核才重建依据，leaf200不替未知父确认。换section/node仅收起未完成弹窗，已完成同源原文保留原约定。未新增正常请求/核心流程。

源码先在唯一隔离副本修复并验证，再一次导入共享三文件。隔离移交材料见`isolated-handoff/`，patch SHA-256 d8e50077113c46d4e0feb0a6499ee46a6520c1877ed0eb708ac3a39bce6f44ee；candidate.json的shared_unchanged是导入前基线断言，shared_imported记录随后导入。共享最终五Reader297项、typecheck与定点lint通过；旧7处模拟“较新核验”夹具改为显式接受同一global proof顺序，业务断言保留，未用issued请求伪造已核验。pending四原例、body恢复/原因更新、section/node已实际先红后绿，cold/unknown-from等控制直接绿。

当前回执reader-pending-proof-check.json及原始输出实际六套302/302（role5+Reader297，含内部Reader Python88/普通doctor22），typecheck与10文件lint退出0，额外ESM doctor22实际1.767秒通过并清理。与292原command/roots/runner/maxWorkers/超时完全一致，输入前后指纹均9baa8cf36a9607ff2f1e52a12f12d9f194d3c8eb4801418e03d37c95c5969640。根独立check新succeeded/current、292旧回执succeeded/stale。current仅覆盖声明输入，跨检出需重跑pnpm run typecheck，不外推全仓测试。

根五IAB标签107–111、旧红106、全部测试服务及专属根已清理，见cleanup及red-cleanup；隔离副本亦实核不存在，见isolated-cleanup。真实61789原URL重载a9f99，正文2129字innerText、830/830且无故障提示，真实陈列只读。正式证据保留，不作临时目录删除。

未提交、安装或同步远程，核心604ea706与官方Ponytail配置未改。未运行全仓测试、最低Node/Windows，或当前GPT-6.2与Ponytail full联用/Claude/Fable的新模型测试。完整独立审核待当前快照冻结后请求，相关检查通过不等于整体审核通过。

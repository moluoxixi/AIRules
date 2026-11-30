> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 同一路由下目录复核的归属

2026-11-28，HEAD `9938d04` 上的本地未提交候选。当前阶段不安装、不提交、不远程同步。最新完整独立审核指出：A 的较新局部409/404清除画布后，先前已发出的目录404复核会因画布DOM消失而被丢弃；旧入口与未核对B继续可点。执行方认同，并修复目录结果的归属。核心SKILL和Ponytail配置未改。

## 实现边界

`reader.js` SHA-256 `b77ab626724f6403a8d5a81054ca4c147999df976272e985b5ca30ca7fae27bd`。已认证的在途画布复核仅在处理目录级错误时使用目录、render、任务元数据身份，不要求原iframe仍挂载。普通来源、画布收尾及换路由/刷新后的迟到保护保留。A较新的成功或精确局部错误只作用于A，不替旧导航或B确认有效。未增加正常路径请求、重试或核心步骤。

后端 `reader.py` SHA-256 `cbeefc575845cf6f7c814c7b869fd662ffa2e32beebf7c80e3b9e9a6d08b347d`，核心 `604ea7062ead1557030fd3e7fdd0c4c974e8b3e3392990f29b3363bb6366bd2f`。

## 根会话实际浏览器验证

`initial-project/`为四组相同的初始输入，`index-r2.md`为恢复后入口，`server.py`只围绕当前正式Reader暂缓真实文件读取及其结果送达，未伪造HTTP状态、正文或浏览器消息。只读项目、文件校验、sandbox及双摘要仍由正式代码执行。

四个全新IAB从稳定票据台进入A，首个HTML读取暂缓；移除业务index，放行首屏HTML实际404及父页实际目录404核对，暂缓后者响应。按R2恢复index（撤掉直接通过、改人工审批），删除B模型；两组将A模型换为合法revision2，使旧双摘要得到409，两组删除A模型得到404。保持同一路由，打开AI，交换目录404与较新A局部409/404的真实送达顺序。

`*-before-recovery.jsonl`记录恢复前的HTTP、捕获及送达；`observed-before-recovery.json`记录实际观察。四组均撤掉iframe、原网页/AI入口和未核对任务href，保留A对应的换版或缺失诊断，并说明其余目录待刷新。关闭弹窗真实浏览器返回票据台，旧fast入口不可点，页面说明目录待核对。各组此时只有首次 `/api/catalog` 一次、没有 `/api/document-texts`，不靠后台整批或刷新碰巧修正。

随后实际搜索“收件”，四组均1个健康票据台命中；主动刷新后均只有人工退还导览、人工审批、稳定票据台三个入口。实际点击人工审批，地址section=manual，正文含“转人工审批。”。原规程保留fast段落的字节不变，证明仅更换入口声明不会据此删除目标正文。完整事件见`*-events.jsonl`，界面观察见`recovery-ui.json`。

两项新增失败顺序回归实际先红后绿；A=200与反向送达四项控制在修后通过。六种自动化组合不是六次新的根IAB：本轮根实际四组失败输入，A=200两顺序的根IAB属于前阶段catalog-scope附件。换路由、同任务节点及刷新隔离由保留回归覆盖，不声称本轮另做全部浏览器操作。

## 回执、交接和清理

统一回执 `roles/requirement-flow/verification/reader-directory-owner-check.json`及其原始输出：正式6套267/267（role5+Reader262），内含Reader Python88及普通doctor22；类型检查、10文件lint退出0，额外ESM TMPDIR doctor22实际1.761秒通过并清理。原command/roots/runner/maxWorkers/超时不变，输入指纹前后均为 `70e4912b1a1a00e5824dc26feda9cac062a61ee1039062b01363815d844fa617`。根独立check新回执succeeded/current、263项旧回执succeeded/stale。`current`仅涵盖声明输入；类型检查跨检出需重跑 `pnpm run typecheck`。最新完整独立审核待本轮候选冻结后请求，不把267项测试作为整体审核通过。

四个测试标签90–93、四个服务、独占临时根均清理，见`cleanup.json`。正式附件是保留的交付证据，不是临时运行目录。真实陈列仅只读，61789原用户页重载最终JS，正文innerText2129字、830/830无横向溢出、无故障notice；该数字仅是当时原文，不是陈列业务验收。真实预览保留。

不外推全仓、最低Node、Windows、GPT-6.2与Ponytail full联用或Claude/Fable。本轮没有这些新增实测。完整角色快照（含未跟踪文件）及manifest将作为本轮独立审核输入，tracked patch不单独代表完整候选。

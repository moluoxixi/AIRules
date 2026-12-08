> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 来源弹窗关闭与目录故障

2026-11-28，HEAD `9938d04` 上本地未提交候选。267项候选的完整独立审核已关闭画布六组合，另发现来源弹窗关闭会吞掉同页已取得的目录错误。执行方认同并修复；本阶段不提交、安装、同步或启动流水线。

当前Reader JS SHA-256为 `ed63a890dd0e02a5790c271e03a00c984b467a3c9c71a7edb0aff67b1083c196`。openSource为普通读取和Markdown分支共用当前catalog/render的目录归属；modal/sourceVersion只控制弹窗写回。目录故障确实使当前任务未核对时，统一故障页移除已加载画布及原网页/AI操作；较新有效任务事实仍保护该任务。真正换路由、较新整批和刷新继续隔离旧结果。没有增加正常路径请求、核心规则或步骤。

后端仍 `cbeefc575845cf6f7c814c7b869fd662ffa2e32beebf7c80e3b9e9a6d08b347d`，核心仍 `604ea7062ead1557030fd3e7fdd0c4c974e8b3e3392990f29b3363bb6366bd2f`，官方Ponytail配置不变。

## 实际浏览器与HTTP

`initial-project/`是四组相同的初始业务输入。`server.py`运行当前正式Reader，仅暂缓目标读取已经产生的真实结果；不伪造状态、正文、消息或浏览器导航。当前业务index R1指向fast、票据台和A，R2改指manual、保留票据台；目标规程本身一直保留fast/manual正文，A配对字节未变。

四个全新IAB实际覆盖：CSV关闭后不再打开来源；CSV关闭后先成功打开较新ticket；当前Markdown“查看Markdown”关闭；已成功加载A画布后打开AI再关闭。移除index时正式读取均实际产生catalog404（error_source=index），响应暂缓。关窗后恢复R2、移除B模型，再送达旧目录404。新ticket场景先实际得到200、保持弹窗打开。

四组旧业务导航均无href；AI组A/B均不再可点，已加载画布及头部原始操作清除，提示目录来源未核对。CSV/MD旧弹窗不重开、旧正文/摘要/href不被写回。新ticket仍显示“回单已由门店签收。”、完整字节摘要 `1a0440e6aec6b7d00c64acacb9fbee558d782647dc2bcbc26a4e85595299e293`及相同单摘要原文href。每组此时只有首次catalog一次、无document-texts，不靠暗中刷新或批次恢复。

随后主动刷新，四组实际进入section=manual，看到“转人工审批。”，侧栏仅人工退还导览、人工审批、稳定票据台。事件、真实响应顺序及UI观察见 `*-events.jsonl` 和 `observed-ui.json`。已成功画布只是路由探针；未声明模型摘要的警告保留，不把原文可读当业务节点/声明一致性验收。

六个三类入口关闭/新回单原触发实际先红后绿；scope控制直接绿。本轮根IAB是上述四组，MD/AI另开新ticket组合及跨路由/批次/刷新由自动化控制验证，不冒充另外做过浏览器操作。旧VM夹具曾因缺新增实际renderVersion global在业务前报ReferenceError，补真实初值后通过，未放宽断言；这不算产品根因或业务红测。

## 回执、范围与清理

统一回执 `reader-source-owner-check.json`及原始输出实际6套277/277（role5+Reader272），内含Reader Python88、普通doctor22；typecheck及10文件lint退出0。额外ESM TMPDIR doctor22实际1.929秒通过并清理。与267回执原command/roots/runner/maxWorkers/超时一致，采集前后输入指纹均为 `8d01318217e04b69a92fb58b9516e57c8655838cf1eea8214a57d32a21dbeeb5`。根独立check新succeeded/current、旧267项succeeded/stale。current仅涵盖声明输入，跨检出需重跑 `pnpm run typecheck`。最新完整独立审核待本轮候选冻结后请求，不把测试通过当整体审核通过。

四个测试服务、标签94–97及专属临时根已清理，见 `cleanup.json`。正式交付证据保留。真实陈列只读，61789原用户页重载本版，正文innerText2129字、830/830无横向溢出且无故障提示；该数字只说明当时原文，非陈列业务验收。

未重跑全仓、最低Node、Windows、GPT-6.2与Ponytail full联用或Claude/Fable。完整角色快照和manifest将作为本轮独立审核输入；tracked patch不能代表未跟踪文件。

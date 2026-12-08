> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 来源身份生命周期与迟到原文

2026-11-27，9938d04上的本地候选，核心604ea706…bd2f不变。最新六项审核意见均认同，未增加核心步骤、持久关系库或第二份任务状态。未安装、提交、同步或发流水线。

任务模型改为对已通过UTF-8检查的原bytes解析一次，BOM属于实际文件SHA。普通文件名、目录、work及其通用id/title/revision都不足以单独识别任务；自动识别还需实际配套图页或模型声明，显式单任务入口及仍可达已确认身份保留故障保护。已确认路径不按500份读取额度淘汰；当前目录、两文件及引用完全退役后释放，允许该路径改作普通资料。所有探测错误仅保存(message,status)，不挂源异常的traceback或全文对象。

HTTP实际验证：fixture-bom的BOM模型synchronized=true、双摘要200、文件SHA包含BOM；工单样例在examples及docs/changes内均200。fixture-retirement先确认Depot，再移除整个任务目录及两条引用，刷新0任务/0错误；在同位置新建普通排班JSON并重新引用，同一服务200。最终fixture-retirement保留复用后的普通资料，原配对为work{id:depot,title:Depot task,revision:1}及无声明的<h1>Task page</h1>，入口两条链接分别指图和模型。

fixture-history先用000–499确认500份无摘要声明的配对；截断000模型并新增健康500后，连续两次目录读取及各自原文请求均保持000两侧不可用、模型404。最终输入恢复了000模型并保留新500，重放原始流程时先移走task-500。完整观察在http-observations.json；这些是HTTP路径，不冒称另做了每种IAB操作。

IAB实际打开BOM模型原文（revision7、原文链接双摘要）、普通工单JSON、.%2Fguide.md及..%2Ftax5%25.json。正文与导航的导览同到docs/business/guide.md，税率弹窗实际读到{"tax":0.05}。相对点段归一化、项目边界、控制字符和任务raw片段的进一步矩阵由回归覆盖。

race用原Reader前后端，proxy.py仅控制HTTP响应顺序，不改应用。先打开R1，每单十元；把文件换R2，代理同时暂缓刷新目录及R1原文。实际点击刷新后查看Markdown，再放行目录：IAB出现R2和每单十五元，旧弹窗关闭且hash/href清空。最后才放行R1请求，上游真实409；IAB仍显示R2，重新查看Markdown取得R2原文和新SHA。事件顺序、状态码与浏览器观察在race-observations.json。夹具已保留最终R2及两份初始/新原文；代理脚本及已释放控制标记仅供复核，重放需清空旧release标记。

普通JSON另用50份、8,102,690字节输入：本轮catalog取得50份source、0任务，全量规范化序列化0次；直接探测结果均为纯元数据，不含异常对象。见ordinary-io-observations.json。这不是内存峰值或速度比较；上一附件只对健康任务计数的“仅派生元数据”结论不外推到其当时的普通分支。

当前统一检查回执及独立审核状态由仓库verification/peer-review-final.md说明，未返回的审查不计通过。临时根、六个服务和IAB47已清理并核验，见cleanup.json；真实61789预览单独保留。未新增全仓、最低Node20.19、Windows、Claude/Fable或当前GPT6.2+Ponytail联用的通过结论。

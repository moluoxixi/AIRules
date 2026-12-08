> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 保留同一目录已经核实的故障

2026-11-28；HEAD `9938d04` 上的本地未提交候选。本轮未提交、安装、同步远程或启动流水线。

上一轮独立审核核对219份角色文件、独立重跑304项，确认作者业务说明提示P3已关闭；仍发现一项P3：无关来源失败后，正文把目录已经查明的404/413/坏配对改称尚未核对，右侧依据却仍正确。执行方认同，没有分歧。上一轮完整输入在 `../reader-link-description-2026-11-28/candidate-role/`，其回执不替代这轮修源后的验证。

## 根独立红例

使用219文件冻结的正式Reader脚本和随包资产、独占项目，在IAB113新开。`initial-input.json`保存入口、HTML声明、大小及有无文件的初态。CSV、规则MD、任务model初始即缺失，另有2MiB+1的CSV与健康回单/附件。初次正文五处与右栏都显示精确原因。仅删除ticket.txt，实点回单收到正式404并关闭弹窗，五处正文均改成未核对，右栏仍是具体缺失/超限；作者title仍在，健在附件保有有效单摘要地址。这直接确认审核结论。

`red-observation.json`记录输入版本、实际结果和已关闭的旧服务/标签。它不是修改HTTP响应或模拟浏览器消息；运行时只改代理自建的票据文件。

## 修复与复验

修复Reader JS `5f052c6ac6565f7025c1e0e6b9a70e6199d6b375b92b4c80b6cf7a326a54ed28`：链接绑定保存同一catalog已有结构化故障，最新核对错误和成功metadata优先；仅缺项且没有更晚事实时复用已知原因，真正未知仍待核对。没有新增核心规则、依赖或请求。

根IAB114新开完全相同初态，五条title/data-reason与冻结旧Reader一致。只删除ticket、实点404并关闭：五条原提示完全不变，正文/右栏六条原因一致；健在附件实际打开文字及64位字节摘要。`green-observation.json`保存详细结果。

随后创建缺失文件、缩小超限报价、补齐模型与匹配HTML摘要，显式刷新，七个链接均恢复。实际分别读取CSV、双摘要AI模型revision1、缩小报价、七天规则及原节点画布。作者title仅保留原话。该恢复含显式刷新；真正unknown及较新409/200优先由本轮回归覆盖，不冒充根另做IAB。图页是路由探针，不代表真实业务通过。

正式六文件309/309（role5+Reader304）、32.28秒，typecheck/10文件lint退出0；额外ESM doctor22项1.867秒且已清理。根独立check `reader-known-errors-check.json`为succeeded/current，304项旧回执为stale；command/roots完全相同，前后指纹`f5dacf1705271352ffe3a19daeef462c60acd4e15937e880f234222bad93e7f1`一致。完整独立审核待返回。

## 范围

真实陈列仅作只读预览，不写业务材料。全仓、最低Node、Windows、Claude/Fable或GPT-6.2+Ponytail full未在本轮新实测。核心与Ponytail职责不因这项Reader显示缺陷改变。

本轮旧/新服务55097/58234、标签113/114及owned临时根均已清理，见`cleanup.json`。真实61789与用户标签10保留最终5f预览，2129字、830/830且无故障提示。

已冻结`candidate-role/`共221个角色文件（含未跟踪文件和执行位），清单为`candidate-manifest.json`，patch仅含git已跟踪差异。向指定审核会话只发送“帮我审核 requirement-flow”，不限定范围或预设结论。

> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 请求结果顺序与开放原文验收

2026-11-28；HEAD9938d04未提交本地候选。最终JS a5ee7f6f3456de2a35dba977eddfe76257a22ccd437b693f1a7238d896ed2b0b，后端cbeefc57…8b347d/核心604ea706…bd2f未变。未安装、提交、同步或发流水线；最新完整独立审核待返回。

认同审核两项P2：旧结果到达时递增共享计数会取消后发请求；真正较新故障未同步已显示的开放原文。现接受结果使用请求自身顺序，后发结果可更新自己的弹窗/配对；单读200不启用全份旧目录。同步弹窗只清被新故障取代的已显示text/hash/href，不取消更晚pending读取。取消、换页、换catalog与反向旧错隔离保留。

## 输入和真实受控结果

`initial-project/`是R1；`server.py`只延迟生产task_page_content调用/响应，日志分captured/delivered。没有伪造返回、注入父JS或外推自然发生概率。HTML是view/node路由探针，未声明发布摘要的警告保留，不是业务节点或发布一致性验收。

`ui-d04-observations.json`对应前三份`*-events.jsonl`：

- IAB84：首frame和父复核真实409，复核响应挂起；恢复R1后发AI，服务实际200/revision1已产生也挂起。先送旧409，modal仍pending；后送AI200，正确显示body/hash/双SHA原文。
- IAB85：先实际AI200并让modal一直开，再改model，frame/verify真实409；modal清body/hash/href并关，父保配对失效原因。
- IAB86：先实际AI200并让modal一直开，再删entry，frame/verify真实catalog404；modal清body/hash/href并关，父全目录未核对/导航0。

此时root另发现84关成功modal后背景仍用旧409，记录为未关闭细节；已追加最小copy修复。

`ui-final-observations.json`及`final-newer-result-later-events.jsonl`为最终a5ee IAB87：同样从R1完整复验旧409先/新AI200后，pending未被旧错取消，body/hash/双SHA原文实际出现；关闭后背景只说画布未加载、原任务来源已重新核对及刷新重开。frame/原始操作仍0；刷新实际HTML第3次200和view=detail/node=fast。日志已断言capture/送达次序。最终小改只修背景说明，开放modal双scope根实测在d04；不把不同SHA写成同一次浏览器运行。

## 当前验证及界限

六项本轮原缺陷回归实际先红后绿；closed-modal及两scope较新批次恢复等相邻控制在修后通过，不称另采红。背景copy也在旧copy上实际先红。最终五Reader252/252，正式6文件257/257（role5；内Python Reader88/普通doctor22）、typecheck/10文件lint0，额外有效ESM项目doctor22通过。

`verification/reader-read-order-check.json`及原始输出为succeeded/current，248旧回执stale保留；原command/roots/超时不变，前后ea04f97b…9d49ece一致。current仅覆盖声明输入；跨检出需重跑pnpm run typecheck。不外推全仓、最低Node、Windows、Claude/Fable或当前GPT-6.2+Ponytail联用。

## 归档和清理

`candidate-role/`含未跟踪文件；`candidate-manifest.json`登记内容/模式。`candidate.patch`只含已跟踪diff，不能单独重建新增文件。正式附件保留原始输入与观察。

`cleanup.json`确认4个测试服务/标签84–87及独占root/gates全清理；`running-resources.json`无活动测试资源。仅保留61789真实只读预览，最终JS在原用户URL实载2186字、830/830无横向溢出，真实陈列未写入。

> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 存续画布与 AI 并发验收

2026-11-28；HEAD9938d04上未提交本地候选。最终JS7844dab76f149001147bb95a61e61f4f5fc36adf5fe30d49e7ac60fb2268f682；后端cbeefc57…8b347d、核心604ea706…bd2f未变。未安装、提交、同步或启动流水线；最新完整独立审核待返回。

本轮认同完整审核唯一P2：同页AI读取/取消推进共享计数，并不意味着当前iframe已成功加载或替换。原实现会在通知前/复核中吞掉存续画布故障。保留当前frame/任务双SHA/nonce/路由/catalog身份，只为frame故障复核区分‘较新请求仅发起’与‘较新结果已接受’；普通原文守卫不放宽，真实HTTP决定诊断。新AI200压过旧错误也不等于画布已加载，独立清失败frame/原始操作并中性提示刷新重开。未加正常预检、自动循环或核心流程。

## 实际输入与受控顺序

`initial-project/`是三个独占项目的R1；HTML仅为view/node路由探针，不作业务节点或发布一致性验收。`server.py`运行生产Reader，仅以gate文件延迟task_page_content调用/响应，记录真实状态；没有替换父JS或造HTTP错误。是明确受控时序，不宣称自然概率/性能。

`ui-concurrency-observations.json`与三份`*-events.jsonl`相互对应：

- IAB81/before-notice：首HTML挂起，AI实际200并读到revision1/字节摘要/双SHA原文后关；删除entry再放HTML，真实catalog404。父收到通知后实际二次非embed404，frame/原始操作清除、目录无href，准确指向entry。
- IAB82/during-verification：首HTML实际409；父复核开始挂起，恢复model R1，AI实际200后关；再放复核200。已接受模型text/hash/双SHA原文保留，未加载画布与原始操作清空，中性提示刷新重开，无失效模型或完成结论。
- IAB83/cancel-verification：首HTML真实catalog404，父复核挂起；AI pending时按Escape，放复核及模型，两者均真实404。父全目录尚未核对，frame/原始操作清、navhref0；取消没有吞掉故障。

`ui-recovery-observations.json`：三条刷新后都实际加载原画布，日志各第3次HTML真实200；两entry以`index-r2.md`恢复，business侧栏只有人工导览/人工核对/票据台，实际点到manual.check。原任务仍可独立从任务目录访问，不把业务撤快捷当删除任务。

## 验证范围

六项并发回归实际先红后绿；另两个catalog取消/旧catalog错误迟到对照是修后通过，不称单独先红。最终五Reader243/243，正式六文件248/248（role5，内Python Reader88/普通doctor22）、typecheck、10文件lint均0；附加有效ESM项目doctor22通过。原command/roots/超时未改，回执输入前后8b2afdee…922ba72一致；`verification/reader-frame-concurrency-check.json`独立check succeeded/current，240旧回执stale保留。

`current`仅覆盖声明输入；类型检查在采集时通过，跨检出需重跑`pnpm run typecheck`。不外推全仓、最低Node、Windows、Claude/Fable或当前GPT-6.2与Ponytail组合。更换frame/路由/刷新后的迟到保护另有当前回归及上一轮独立实测；本轮根浏览器只实跑上述三组。

## 快照和清理

`candidate-role/`含未跟踪文件，`candidate-manifest.json`记录字节/模式；`candidate.patch`仅含已跟踪差异，不单独代表新增资产。快照/日志是正式附件。

`cleanup.json`与`running-resources.json`确认3个临时服务、3个标签及独占根已清理。仅保留真实61789只读预览，最终JS在原用户URL实载2186字、830/830无横向溢出；真实陈列未写入。

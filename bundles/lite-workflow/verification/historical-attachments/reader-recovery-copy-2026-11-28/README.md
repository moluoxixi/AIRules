> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 容量恢复提示与实际操作一致

2026-11-28；HEAD `9938d04` 上的本地未提交候选。本轮未提交、安装、同步远程或启动流水线。

上一轮完整独立审核比对221份角色文件、独立重跑309项，关闭已知错误退化P3，未发现影响本地Beta使用的阻塞问题；唯一剩余P3是容量提示无条件要求重启。执行方认同；修复只更新两处前端提示、两处后端汇总和已有文字断言，读取/限额逻辑及核心保持原样，没有新增测试。

## 最终输入

Reader JS `ee56c67b6d1b501fa620cd1e6b4a5dff3d57e074d83fb4713513f511254993c2`，后端 `135b19d9e7a46fcfa86beb94d22e9707d5d406b12e32fbc4bb7b41b91a2b2ddc`。统一提示为“请收窄当前入口或任务目录后点击刷新；如需改变启动参数，再重新启动阅读器”。普通2MiB体积问题仍提示缩小内容或外链，没有改成刷新即可解决。

## 根实际复验

`initial-input.json`可重建真实501份可读Markdown（入口加500目标），末尾再放一个不存在的链接。正式Reader同一服务、project/entry/tasks不变，IAB115初次有500份目录、499个正文可点项，最后有效规则和未检查目标均被容量限制且给出新提示。实际HTTP目录汇总新文字保存于`initial-catalog-summary.json`。

只将当前index的链接收窄到这两个目标，点击刷新，不重启进程：有效rule-499成为可点链接，实际打开“本条签收规则有效”；缺失目标明确为具体路径404，未误报不存在的有效文件。`narrowed-entry.md`、`observed-ui.json`保留输入/操作。501个原任务上限用同措辞及回归断言覆盖，不冒充根又做了一次任务IAB。

测试服务51948、IAB115、owned临时目录均已清理，见`cleanup.json`。初次写归档的临时Python stdin编码报错，没有执行文件操作；改用ASCII脚本后归档、清理成功。真实61789已由根原owned会话停止并按原参数重启新后端，原用户标签10实载最终版本：2129字、830/830，无故障提示，真实陈列只读。

## 执行与审查

正式回执`reader-recovery-copy-check.json`由根独立check为succeeded/current；6文件309/309、32.76秒，typecheck/10文件lint均0，额外ESM doctor22项1.951秒通过且已清理。command/roots/runner/worker/超时与前轮完全相同，前后指纹`6686a809055246664ea08ba155ec11b4dcaf6abe3edad87ab82d2f75d22dc945`一致。known-errors旧309回执为stale。完整独立审核仍待返回，不将测试通过当作审核完成。

全仓、最低Node、Windows、Claude/Fable和GPT-6.2与Ponytail full联用未在本轮新实测。核心仍604ea706，官方Ponytail的full/按需专项与业务理解、交接和证据职责不变。

已冻结`candidate-role/`共223个角色文件（含未跟踪文件/执行位），清单`candidate-manifest.json`与patch保留；patch不含未跟踪文件，以完整副本为输入。审核请求仅为“帮我审核 requirement-flow”。

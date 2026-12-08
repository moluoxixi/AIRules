> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 原任务配对故障状态一致性

2026-11-28；HEAD `9938d04` 上本地未提交候选，未安装、同步远程或启动流水线。上一轮完整独立审核核对223文件、309项，关闭容量恢复文案P3，仅余配对故障状态不一致P3。故障内容一直被拒读，未当成功；执行方认同状态/恢复提示缺陷，无分歧。

## 最小修复

后端`773b9e3eb99b0a606fddb723246f8c1751289cea991fd33111e41f888a73b5e1`。任务故障复用已有ReaderError.status，仅未分类错误兜底404；scope_limited仍独立。更新旧固定404断言，新增一项集中的真实HTTP状态/恢复回归，Python89项通过。前端ee56c67b、核心604ea706和Ponytail不变，没有新增读取、流程或配置。

## 独立根复验

`initial-input.json`保留健康业务Markdown、HTML/模型字节及SHA。用上一轮223冻结后端135b，真实服务依次运行健康、模型超限、HTML超限、JSON无效、模型非UTF8、缺模型、缺HTML、同字节恢复。每状态比较目录两link、两task_error_statuses、all批次任务行、两双SHA URL和两/content URL，共72状态项。`red-matrix.json`实证四类413/422/415在部分入口变404；健康200与真实缺失404、最终恢复200原本正确。

最终773b在同一fixture/脚本的`green-matrix.json`八状态72项全一致，scope_limited均空。模型和HTML原字节在每子例前重置，最后恢复，未伪造HTTP。`http-matrix.py`是实际运行脚本；重放时在独占临时根重建project与初始文件，将脚本复制到该根，使用`--port`、`--stage`、`--output`；新源加`--consistent`。此根矩阵用all批次，tasks批次及HTML非UTF8由新增正式Python集中回归覆盖，不冒充额外根HTTP操作。

根另在IAB116打开健康保存任务地址，只把模型扩为2MiB+1后刷新：画布和原始操作撤下，路径具体，恢复条件仅缩小内容或外链，没有通用恢复配对指示。还原原模型字节刷新后，原双SHA画布恢复，见`ui-observation.json`。这不认证路由样例的真实业务。

## 验证与清理

正式回执`reader-pair-errors-check.json`经根独立check为succeeded/current：6文件309/309（role5+Reader304，wrapper内Python Reader89）、34.24秒；typecheck/10文件lint0，额外ESM doctor22项1.863秒通过且已清理。command/roots/runner/worker/超时与上一轮相同，前后指纹`80c10882c3de44d3962cea6b19413b43724fbaa0ed4834c99a088c37ba25c320`一致；recovery-copy旧309回执stale。指定会话完整独立审核已通过，无剩余需修项，详见`independent-review.json`。审核另独立重放八类故障、all/tasks批次、原节点/模型版本恢复、真实500任务边界与邻项；此结论限于本地候选。

60346/62252服务、IAB116及owned临时根均已清理，脚本正式归档。初次启动误写临时路径退出2，没有服务或文件操作，不计产品红例。真实61789按原参数重启最终后端，原用户10实际加载2129字、830/830且无故障提示；真实陈列只读。

本轮未运行全仓、最低Node、Windows、Claude/Fable或GPT-6.2与Ponytail full组合，不把局部通过当作这些目标已完成。

已冻结`candidate-role/`共225个角色文件（含未跟踪文件/执行位），清单`candidate-manifest.json`与patch保留；patch不含未跟踪文件，以完整副本为输入。审核请求仅为“帮我审核 requirement-flow”。

审核后的仓库内改动仅总览说明`verification/peer-review-final.md`：记录最终结论并解释历史轮次状态。原225文件冻结快照/manifest保留，`final-report.md`与`final-prose-update.json`保存这次纯文字更新。最终源码/测试/配置未改，无须为纯说明重复测试。

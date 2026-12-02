> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 单来源与目录核对范围验收

2026-11-28；HEAD9938d04未提交本地候选。JS4bb0191f44b9cfeea9798a63c8e90a7b0f6d92e277bd13a9aefa7dcb026376e5；后端cbeefc57…8b347d、核心604ea706…bd2f未变。未安装、提交、同步或启动流水线；最新完整独立审核待返回。

本轮接受审核唯一P2：A单来源200不能确认整份旧目录，也不能让旧导航/邻项故障因送达顺序而消失。目录接受序独立于单来源；逐metadata的新事实只保护对应来源。单读/frame及bulk的catalog失败按目录范围处理，较新完整批次/刷新才解除所覆盖目录失信。普通成功批次的正文/索引守卫不放宽。当前A画布未加载与A原文已核对、其余目录待刷新分别呈现。

## 输入和两种实际送达顺序

`initial-project/`为相同R1：直接通过→rules.fast、稳定hub、办理任务A，两份任务A/B健康；rules含fast与manual通用原文。`index-r2.md`仅声明人工审批→rules.manual及hub。

`server.py`仅gate生产task_page_content调用/响应并记录HTTP路由；没有造状态或改父JS。两份项目均先把hub加入真实浏览历史，首frame挂起后移entry，实际frame/父复核生成catalog404及index来源；复核响应挂起。恢复R2、删B模型，A/rules/hub字节不变；后发A真实200/revision1也挂起。

- IAB88/success-first先送A200，再送旧目录404。
- IAB89/failure-first先送目录404，再送A200。

`ui-scope-observations.json`及两份`*-before-batch-events.jsonl`证明：两边A模型text/hash/双SHA原文都有效；任务nav仅Ahref，B保持尚未核对（保先前目录故障说明，未凭A的响应判断B文件）；A页头/正文/notice相同，明确画布未加载、A来源已核对、其余目录待刷新。

关modal后两次真实browser back回原hub，旧直接通过不再可点。HTTP日志两项目各只有1次/api/catalog、0次document-texts，未偷偷刷新或整批读取来关闭反例；hub保持待核对，没有把未读内容当当前原文。

`ui-recovery-observations.json`与两份完整`*-events.jsonl`：随后实际all搜索，hub命中1恢复可用，旧fast仍撤；B缺失此时按完整新读取确认。显式刷新后R2三项导航出现，实际点到rules.manual和“转人工审批”。原作者通用规则中fast段仍保留，不把入口撤快捷当删除规则。HTML只作路由探针，保留未声明发布摘要的警告，不是业务节点/发布一致性验收。

## 当前验证与界限

两顺序原例和bulk两scope同根回归实际先红后绿，较新完整批次前/后送达等控制在修后通过。records四处共享常量改为拷贝，防proof字段跨测试污染，断言未削弱。

最终五Reader258/258；正式6文件263/263（role5；内Python Reader88/普通doctor22）、typecheck/10文件lint0，额外有效ESM项目doctor22通过。`verification/reader-catalog-scope-check.json`独立check succeeded/current，257旧回执stale保留；原command/roots/超时不变，前后f3fa5246…ae5789b相同。current仅覆盖声明输入，跨检出需重跑pnpm run typecheck。

本轮根IAB只实跑上述两种真实受控顺序及恢复；bulk并发等是回归，不冒称额外浏览器实测。不外推全仓、最低Node、Windows、Claude/Fable或当前GPT-6.2与Ponytail联用。

## 快照与清理

`candidate-role/`含所有角色文件和未跟踪资产，`candidate-manifest.json`登记字节/模式；`candidate.patch`仅跟踪文件diff，不能单独重建新增文件。正式快照及观察保留。

`cleanup.json`确认两服务/标签88–89和独占root/gates清完；`running-resources.json`无活动测试资源。仅保留61789真实只读预览，最终JS原URL实载2186字、830/830无横向溢出，未写陈列资料。

> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 禁用来源的业务说明与故障提示

2026-11-28；HEAD `9938d04` 上的本地未提交候选。Reader JS `9b6084cfc2b8ee5d6cffb05cc530814b5e89370851b34ab7f35f0521e65fa74b`。本轮未提交、安装、同步远程或启动流水线。

上一轮完整独立审核关闭了两项 P2，仅剩 P3：链接失效时，tooltip 覆盖作者原有链接说明，可能让业务例外消失。执行方认同并修复；尚待本轮完整独立审核，测试成功不代替这一结论。

修复复用现有链接绑定，只新增共用提示赋值逻辑。首次禁用和后续状态更新都把原始 title 与最新失败/恢复原因组成同一条提示，供原生 title 与悬停/键盘 CSS 提示使用；恢复时只还原作者原话。没有新增依赖、业务内容、核心规则或请求。

## 实际操作

`initial-project/` 保留输入。根会话用独占项目和正式 Reader 在 IAB 112 实测 `[运价依据](freight.csv "合同例外：到期后可延三十天")`，并设置无原说明的同源链接、另一附件和回单对照。实际删除 CSV，首次请求得到 404 后关闭弹窗：原生 title、data-reason、真实鼠标悬停及 Shift+Tab 键盘聚焦的提示均完整保留业务例外与具体缺失/恢复条件，无说明对照只出现一次原因。

再删除另一附件并实际打开其 404，触发持续更新；原链接再次悬停、键盘聚焦仍显示同一条完整说明，没有重复原因。恢复两附件的原字节，使用刷新后 title 仅为作者原话；实点 CSV 显示 `route,fee / store,15`，字节摘要 `afacf60e9e398665a7522c5ee6edba99032e8425583c7deb529df17efadf25dc`。本轮恢复验证包含显式刷新，不冒充同 DOM 无刷新恢复的独立 IAB 观察。

完整观察在 `observed-ui.json`。旧异步/卡片恢复、业务阅读、任务跳转和证据场景保留各自轮次的输入与观察；本轮小场景不代表把它们全都重新操作了一遍。

## 验证与审查

正式回执已由根独立 check 为 `execution=succeeded / freshness=current`：`roles/requirement-flow/verification/reader-link-description-check.json`。按既有六文件 runner/worker、原输入边界和超时执行，类型检查、定点 lint 及额外 ESM 临时目录 doctor 也沿用原命令。实际六文件304/304，31.50秒；role5与Reader299，类型检查和10文件lint退出0，额外ESM doctor22项2.032秒通过且已清理。输入指纹 `21246b07a4288e057e8297f8d9472fa863b0476cb4882e7417232278fe33e4ab`；command/roots与302项不变，旧302回执已独立 check 为 stale。

已冻结 `candidate-role/`（219个文件，含未跟踪文件及执行位）、`candidate-manifest.json` 和 `candidate.patch`。完整副本与清单是输入依据，patch不含未跟踪文件。接着只发送“帮我审核 requirement-flow”给指定审核会话，不限定检查范围。此处仍为执行验收，不宣称完整审查已通过。

## 清理与可用预览

独占 root、端口59191服务和测试标签112已清理，见 `cleanup.json`。真实陈列仅读取；原用户标签10保留最新预览 `http://127.0.0.1:61789/`，正文2129字、830/830无横向溢出、无故障提示。

未重跑全仓、最低 Node、Windows、Claude/Fable 或 GPT-6.2 与 Ponytail full 联用。核心 SHA `604ea706…bd2f`、官方 Ponytail 配置和职责不变。

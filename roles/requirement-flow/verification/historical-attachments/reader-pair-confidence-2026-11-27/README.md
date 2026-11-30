> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 配对依据、数量上限与百分号原文

2026-11-27，HEAD 9938d04上的本地未提交候选。本轮审核发现全部认同；修复只涉及Reader与回归，核心604ea706…bd2f未变，不增加模型必经步骤。未安装、提交、同步或发流水线。

fixture-default、fixture-explicit、fixture-linked分别使用默认docs/changes、显式--tasks release、仅Markdown发现的handoffs。HTML均没有模型摘要声明，健康模型有任务id/title/revision，普通排班JSON也有work对象但没有任务元数据。先读健康目录，再同进程截断任务JSON、去掉work：三组两侧均为具体配对错误，原文404，排班JSON始终200。恢复并只改HTML后旧双摘要409、新双摘要200。最终输入恢复为R1。仅在内存保留最近已健康确认的路径；冷启动缺少声明、任务元数据或显式入口时，不声称确认了配对。

fixture-capacity实际包含501份有效任务。默认和额外显式指定第501模型的服务均收录500份，该模型正文直链不可用、HTTP404且带容量原因，普通报价200。另暂时移走第501目录，恰好500份加普通报价，不误报已超过500；完成后已恢复。尚未检查的文件名候选只提示已达读取上限，不声称它们已被识别为任务。IAB实际确认超限tooltip要求缩小任务入口并重启，普通报价弹窗读到{"currency":"CNY","quote":12}。

IAB实际点击tax5%.json及handbook.html#折扣50%，可读对应税率与折扣原文；与%25写法、依据区使用同一单SHA版本。把税率改非UTF-8后，字面/编码链接和依据区都保留实际原因。任务JSON同时截断时，图页和AI记录显示配对错误而非原文入口；恢复后不可用链接0，任务AI回到双摘要。任务片段%26/%2F及20组与Python unquote的容错比较由回归/工具对照覆盖，不冒称另做本轮IAB节点实验。

fixture-model-io共50份模型、10,003,630字节；独立单次catalog逐份计数：文件读取50次、JSON解析50次，累计读取字节等于模型原量。计数识别JSON解析结果的io-*任务id，不混入Markdown元数据响应。没有整库保留raw/parsed模型，只复用本次派生元数据；这不是浏览器耗时或前后速度比较。

reader-pair-confidence-ui-check.json正式6文件64项、typecheck、10文件lint及附加ESM doctor22均通过，独立check=succeeded/current，仅覆盖声明输入。首轮63项后typecheck失败及次轮60秒测试子进程超时均保留失败回执，现为stale；未改超时/配置，重跑成功不证明超时根因。跨检出仍需重跑类型检查。

HTTP、IAB与计数记录分别见http-observations.json、ui-observations.json、model-io-observations.json。输入与候选完整保存，临时目录/五服务/两IAB标签已清理并核验，见cleanup.json；真实61789只读预览单独保留。没有全仓、最低Node20.19、Windows、Claude/Fable或当前GPT6.2+Ponytail联用的新结论。

修后向指定会话仍只发送“帮我审核 requirement-flow”，不限制审查范围。完整审查返回前不计为通过。

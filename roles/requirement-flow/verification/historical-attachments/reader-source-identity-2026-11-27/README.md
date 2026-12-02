> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 普通依据、任务身份与来源故障

2026-11-27，HEAD 9938d04上的未提交候选。两项审核意见均认同并修复，未增加核心规则或流程；未安装、提交、同步或发流水线。

目录扫描中的handbook.html/model.json只是候选文件名；显式单任务文件、HTML模型声明或模型work对象才确认任务配对。fixture-default使用默认docs/changes；fixture-explicit使用--tasks release。两目录中的运费JSON及无模型声明的普通HTML，在HTTP与实际IAB正文/关联区/弹窗中均按单文件SHA阅读，真实任务AI仍走双摘要。删掉confirmed图页时，其两侧拒读，运费JSON仍200；恢复后原任务可读。

两项目的manual/handbook.html在业务Markdown里一直有#cutoff链接。先保存健康单SHA地址，再分别让源文件超过2MiB、写入非UTF-8、删除，HTTP分别413/415/404且说明实际原因；目录链接始终保留规范source身份和cutoff片段。恢复原字节后保存地址200。实际IAB验证了非UTF-8状态的正文与依据提示，不将其称为任务故障；真实任务缺图时给配对恢复条件。恢复两文件并刷新后不可用链接0项。完整状态见http-observations.json与ui-observations.json。

reader-source-identity-check.json：正式6个Vitest文件59项通过（role5/search8/metadata4/links25/anchors5/records12，内含reader56与普通doctor22），typecheck及10文件lint退出0；附加type:module临时项目内doctor22也实跑通过。独立check为succeeded/current，只覆盖声明输入。16片段只probe一次、显式单文件诊断及强任务身份恢复由回归覆盖，不冒称另做了IAB操作。此前57项回执已stale。

自有IAB44已关闭，两临时服务已停止；临时根清理见cleanup.json。真实61789只读预览另行重启保留。无全仓、最低Node20.19、Windows、Claude/Fable或当前GPT6.2与Ponytail联用的新结论。审核请求仅发送“帮我审核 requirement-flow”。

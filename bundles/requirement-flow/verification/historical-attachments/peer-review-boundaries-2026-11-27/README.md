> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 阅读范围、相对路径与性能复验

2026-11-27，HEAD9938d04上的本地候选，核心604ea706…bd2f未变。未提交、安装、同步或发流水线。

本轮针对独立审查的6个P2及2个轻项：引用/list内分类、特殊目录相对地址、HTML hidden子树、标题依据链接、可见文本边界、重复解析、独立构建依赖和BOM摘要。fixture为完全人工输入，IAB32真实操作见browser-observations.json，服务目录见catalog.json。三筛选显示1/1/2个分类标题，current只7天和容器外两段，proposed只14天草案，observed为两项收件；TOC深链保留分类。H1和引用H3作者链接可操作。hidden和退役独有词0，Deadline/硬换行Break/表格FROZEN各1，RefundDeadline0，inline强调保持同一单词。#/%/?三目录同名来源均读取本批次7天，锚点仍指本文件。BOM CSV原文字节摘要/tooltip/href/磁盘一致。

ReaderProject只限量复用相同字节SHA的不可变标题/链接；每次重查路径、可达、正文/版本。44项Python reader含并发、热0次解析、改单页1次解析、删除/入口变更/凭据路径与有界回归。200篇、3.29MB人工字段表走真实loopback HTTP：冷目录0.445s/200parse，热目录/正文/搜索批次各3次中位0.022/0.021/0.044s且0parse，改单页0.079s/1parse；不含IAB建索引，不作跨机器或与审查样本直接倍率比较，见performance-http.json，性能子树已即刻清理。

peer-review-boundaries-final-check.json实际成功，独立check succeeded/current，4个Vitest文件18项（role5/search5/metadata3/links5，内含reader44、doctor22等Python）通过，类型检查/定点ESLint退出0。current只覆盖显式输入；类型检查是采集时通过，跨检出需重新运行pnpm run typecheck。

peer-review-boundaries-check.json是明确失败尝试：Vitest在RUN前闲置等待，主动结束本次子进程后保留execution=failed；没有测试通过结果。只读sample显示事件循环等待、非暂停/自旋/输出背压，但不能确定根因。默认临时环境同命令重跑15.06s成功，不据此认定TMPDIR是根因；未改测试、超时或配置。诊断sample已清理。

reader-build单独只复制package/build脚本离线安装构建成功，不依赖根node_modules，6个vendor摘要相同，实际Node26.5；临时树/npm本次日志清理，见build-observation.json。运行reader实际Node24.18，最低20.19/Windows未实跑。真实61789已重启候选，原iframe/AI双摘要读取当时revision327且字节hash一致，未复制或修改真实任务文件。

独立原审核会话正在定点复核这8个原始反例，结果另行写回主报告。没有新增核心步骤或附页。临时样例与服务最终清理见cleanup.json；正式61789为用户保留。

> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# Reader 已知坏配对的两侧与单次探测

2026-11-27，9938d04上的未提交候选。最新两项P2均认同，无判断分歧；核心604ea706…bd2f不变，不加编排；未安装、提交、同步或流水线。

真实IAB先以model链接在HTML链接前的业务入口打开健康AI记录，两处原文地址均为双摘要，revision22。只删HTML保留模型：从旧页面再读，弹窗显示缺图原因，旧成功hash清空、原文href移除并隐藏；刷新后正文和依据区AI链接都为不可用，说明缺失文件及恢复条件，不降单摘要。恢复图后截断JSON，正文/依据均指出JSON无效，没有AI原文链接。真正独立的standalone/model.json仍以单SHA读取revision777。

HTTP独立确认删图及坏JSON两状态下，已知模型的普通/content地址和旧配对地址均404并带实际原因，独立JSON均200。最后恢复原模型、只把图页标题R1改R2，原双摘要URL409，新双摘要200；IAB正文和弹窗恢复同一新双摘要，模型原始字节摘要不变。当前fixture-repaired-R2保留最终输入，model-before/handbook-before可重建各状态。基准用broken/model缺失是故意的另一任务，不把该全局警告当作Ship恢复失败。

同一目录扫描按规范handbook路径复用类型判定/sha/失败，新扫描重查变化。自动计数16片段普通HTML只1读1解析、声明失败同次也不重复探测，调用参数及片段独立保留。35链接的当前fixture含159046字节普通手册和154140字节声明坏配对手册，各16片段；3轮热HTTP/catalog从旧374.07/380.86/381.24ms到当前25.66/25.79/26.11ms，同一输入，完整数据在http-probe-performance.json，不设CI时间阈值。旧源码为前一reader-summary-pairs快照，完整hash在观察记录。

reader-model-cache-check.json正式六文件57项通过（role5/search8/metadata4/links23/anchors5/records12，内含reader53、普通doctor22等），类型/定点lint0，追加ESM doctor22实际通过并清理。独立check succeeded/current，只覆盖声明输入；跨检出类型需重跑。迟到原文请求不能恢复旧摘要由actual-function回归覆盖，本轮没有另做IAB网络延迟实验。未验证全仓、最低Node20.19、Windows、Claude或当前GPT6.2与Ponytail联用。

临时IAB43、两服务和临时根已清理，正式61789只读预览保留。下一次审核仍只发送“帮我审核 requirement-flow”，不限制检查范围。

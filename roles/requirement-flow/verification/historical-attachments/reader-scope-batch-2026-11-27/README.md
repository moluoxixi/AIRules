> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# Reader 分类范围、本次告警与引用块性能

2026-11-27，9938d04上的未提交候选。最新独立审查的四组问题均认同；没有判断分歧。核心604ea706…bd2f不变，不加模型流程；未安装、提交、远程同步或流水线。

## 原生IAB复验

两个独立空段的r17-old/r17-new在拟议视图均可定位，保留phase重开无误。继承现状的details#scope可见且不误判未分类；mixed容器在现状/拟议中均保留地址、明确只显示当前部分，全部视图清提示；页首映射在分类内仍可用。当前集合按结构计算，不受上一分类hidden影响。

旧目录后新增只有HTML的DepotNew，无需刷新，搜索和任务列表均得到本次扫描缺model.json的具体原因和恢复办法，健康Copper仍可读。再删Copper模型并刷新，保存的原任务地址显示缺失模型的实际原因；补回两份模型后，本次扫描清掉旧故障，只有新来源待刷新提示，目录刷新后Copper原URL可打开，DepotNew搜索1项且无警告。逐条JSON流保留，批次为{records,warnings}；catalog.task_errors用于失败深链，不纳入坏配对。

## 性能输入与观察

fixture-repaired含120/240/480条同一引用块的Markdown。本机IAB实际核对每页恰好1个blockquote及对应全部heading。当前两轮CDP TaskDuration为120条49.371/34.693ms、240条69.426/65.211ms、480条139.895/135.958ms；同一480输入在上一reader-author-anchors快照98cc0ce1…为606.419/633.237ms。旧版完整摘要见ui-observations.json，旧源码留在前一附件candidate-role。顺序归并空别名，只缓存本轮容器是否为空；回归断言480条共享父引用块只读一次。

最初样例误分成480个引用块，已用DOM计数识别并废弃该组时间；未作为性能结论。修正后才测上列同输入数据。不设CI时间阈值，不外推其它项目/机器。

## 执行与限制

reader-scope-batch-final-check.json正式六文件50项通过（role5/search8/metadata4/links17/anchors4/records12，内含reader50、普通doctor22等），类型及定点lint0。追加在独立type:module项目内指定AIRULES_TEST_TMPDIR，doctor22实际通过并清理。首次scope-batch回执在lint发现两处测试格式时失败，虽50项/类型已过但ESM未运行；保留失败历史，修正格式后同command重采成功。current只覆盖声明输入。

没有全仓、Windows、最低Node20.19、Claude或当前GPT6.2与Ponytail联用结论。正式61789只读预览已在同端口重启到当前后端；真实门店查询118项，已恢复用户原先页面。临时IAB38/39/40、两套临时服务和目录清理；正式预览保留。

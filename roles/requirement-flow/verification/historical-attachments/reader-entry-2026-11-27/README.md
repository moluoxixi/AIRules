> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# Reader 新增来源、原文标签与交接锚点

2026-11-27，9938d04上的本地未提交候选。上一轮独立审查3项P2、2项P3均认同，没有判断分歧。本轮运行时修复没有改核心SKILL604ea706…bd2f，也未增加模型流程；未安装、提交、同步或启动流水线。

## 实际验证

同一默认命令（仅--project，缺省业务入口）在没有docs/changes的隔离项目启动成功。启动后建目录并新增first.md，刷新即收录，没有重启；后续新添second.md及既有格式HTML/JSON配对。旧搜索分别查询新词，零项但明确提示两个新增路径需刷新；旧任务列表同样提示。刷新后列表为2份Markdown+1个原任务，原任务标题查询1项。这里保持目录快照，不静默混入未核对元数据。

原文[现状]/[拟议变更]标签在左栏、搜索、页面及浏览器标题保留。政策R17作者id锚点定位到长文末尾当前规则（窗口1600×900，段落top787.64可见），首H1深链到实际页标题（top79.98），name锚点展开折叠内草案。作者page-title不会替换宿主：宿主ID恰好一个，正文没有原始id/name。DOMPurify原有禁止属性不放宽，映射只保留净化后实际呈现的节点。

文末滚到底时，关闭折叠内草案目录仍可点击，但当前高亮为实际可读的夜间门店例外；回归还覆盖可见summary。真实浏览器中关闭details的正文可能仍有client rect，因此补了显式祖先折叠判断；前一份45项回执已stale，最终重新采集同组检查。

本轮实际DOM细节与未计通过的读取/选择器尝试在ui-observations.json。fixture-after-addition包含最终输入，删除docs/changes即可恢复初始项目。临时IAB36、样例服务及目录均清理，正式只读61789预览保留，用户当前已切换的页面不重置。

## 当前证据

reader-entry-final-check.json：同一正式Vitest配置使用--configLoader runner，6文件45项（role5/search8/metadata4/links17/anchors3/records8）全部通过，内含reader47项、doctor22项等Python及投影检查；随后类型检查和指定ESLint退出0。独立check为succeeded/current，current只覆盖声明输入。旧失败/历史stale回执原样保留，类型检查跨检出须重跑。

未验证全仓、最低Node20.19、Windows、Claude或当前GPT6.2与Ponytail联用；两次原生RF单装样例只证明各自包内输入，三附页入口句未另做模型复测。完整角色与回执保留candidate-role，manifest用于对应本轮快照。下一次独立审核仅发送“帮我审核 requirement-flow”，不限制范围、不预设结论。

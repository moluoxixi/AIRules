> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 全局目录一致性与单次链接规范化

2026-11-27，9938d04上的本地候选。指定审核的全局任务判定和重复路径解析两项均认同并修复；核心604ea706…bd2f未变，不增加模型步骤或内容源。未安装、提交、同步或发流水线。

目录改为先收集全部可达Markdown和规范化链接，再汇总全局任务依据，最终统一生成kind/query/错误、正文关联、导航和反链。不保存另一份正文，实际文件读取仍检查安全路径、可达性及版本。显式overview/detail不要求node；省略view时仍由非空node提供任务意图。与同目录模型的引用可以分散在不同可达Markdown，顺序不改变结果。协议、显式入口与已有身份保护保持。

fixture-no-node、split-page-first、split-model-first分别核无node、图在入口/模型在交接页、模型在入口/图在交接页：损坏模型均HTTP404且有配对原因；普通同名HTML/JSON和普通工单均200。两次目录除read_at外完全相同。fixture-valid-first使用work:{}，在后页才取得完整依据；最终新服务第一次由IAB进入，正文与左侧已同时有正确任务地址，携带view=detail/node=pickup，点击后“关联业务文档”同时有入口页和交接页，不靠第二次刷新。原HTML没有摘要声明，IAB明确提示版本待核；这里只验证入口/反链/参数，未认证合成页不存在的业务节点。另核普通手册单SHA原文。

内部只读交叉检查还发现坏MD占容量的回退，已补先红后绿回归并按成功收录数计数。真实默认500上限的fixture-capacity-skips先放500个缺失链接、后放有效guide：当前目录只有两份真实文档，guide有导航并HTTP200，无虚假超限。初次手工检查发现BFS裸错误和关系错误重复成1000条，修正后同一输入正好500条context提示；无入链的独立坏任务MD仍有一条裸提示，真实第3份超MAX2文档仍会提示上限。当前统一回归含这些断言，不把早期68项通过当最终通过。

fixture-normalization相同121篇Markdown、721条链接、24个普通来源，前一b0bb3e候选与当前3b3d09候选各测一次热目录：link_target调用1442→721，local_path调用4112→2069。只是同输入调用计数，不是浏览器耗时、速度比或CI门槛。规范化结果和错误本次复用，实际读取时的路径、内容SHA与来源更新检查保留。

原生close事件另按审核提供的受控顺序加两行守卫：弹窗已重开时忽略旧close事件，真正关闭仍失效旧读取。两项受控成功/错误回归通过；审核明确未在普通IAB复现这一观察，不把它写成第三项实际浏览器缺陷。

当前统一回执reader-catalog-consistency-check.json：正式6文件86项、内层Reader Python70项、typecheck、10文件lint及附加ESM doctor22均通过，独立check=succeeded/current，仅覆盖声明输入。历史成功/失败回执不改；完整指定会话审核返回前不计为通过。具体HTTP/IAB与调用计数见相应JSON。

本轮临时根、16个历次服务端口、IAB49/50均已清理并核验，见cleanup.json。真实61789预览单独保留。未新增全仓、最低Node、Windows、Claude/Fable或当前GPT6.2与Ponytail联用的结论。

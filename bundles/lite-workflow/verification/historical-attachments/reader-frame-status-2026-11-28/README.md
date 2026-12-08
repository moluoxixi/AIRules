> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 首次画布失败与冷诊断验收

2026-11-28；HEAD 9938d04 的未提交本地候选。核心604ea706…bd2f未变；未安装、同步或启动流水线。最新完整独立审核待返回。

本轮认同审核三项：首次iframe失败未回父页、冷错误停留初次原因、目录整体失败却建议切文档。根实测另发现折叠警告残留旧原因，也已修复。

## 输入、实现与实际结果

`initial-frame-project/`、`initial-cold-project/`分别是首屏与冷错误初态；`index-r2.md`为换版恢复声明。原任务HTML仅是路由探针，未声明模型摘要的警告保留，不作真实业务节点/发布一致性的通过证明。

后端cbeefc57…8b347d仅对双摘要handbook embed错误返回受限HTML通知；原HTTP状态不变，非embed/AI仍JSON，成功HTML与相对model地址不变。脚本/正文转义及每请求只一次底层读取有实际HTTP回归。

父页匹配当前frame、nonce、路径/双SHA及路由/目录/读取代际，每frame一次。消息不作错误依据；仅故障通知后沿现有readSource实际复核同一非embed双摘要原页，真实HTTP决定诊断。复核已200仍清未加载frame/原始操作并提示刷新重开；不放宽sandbox，不增加正常画布preflight或签名设施。

- `red-iframe-observation.json`：冻结33669f2e旧角色，真实IAB77单击原反例；目录缺失，iframe404而父仍给可点任务/原页/模型。
- `http-iframe-status.json`：当前后端真实HTTP，首配对409、目录404的embed HTML通知及非embed JSON对照，恢复200。
- `ui-8614-observations.json`：8614 IAB78/79各单击一次即可父页精确catalog404/配对409，未另点AI。目录错撤全部可信操作；局部错保健康入口，实际读票据。搜索/tasks不再建议切不可用文档。冷菜单/正文/依据新原因与待刷新已核；此时另发现折叠warnings旧值，记录而不算关闭。
- `ui-new-entry-recovery.json`：恢复新版入口并刷新后，旧fast不再作业务快捷入口，实际进入manual.check。配对刷新后实际iframe保留view=detail/node=fast。
- `ui-final-cold-observations.json`：最终3f44候选重载冷缺失初态，在同一目录内两次all搜索：新编码/JSON原因同步菜单/正文/依据及展开warnings；有效后旧missing/warnings清空，三处提示已读到待刷新。刷新实际读到七天规则。

最终JS3f44f2f0e4c64151dc4d4ec5e2910dea3d15f7e0d9b1ae9969a3044ce85e47d5。相对8614最后仅同guard的本批warnings消费变化；没有把两个SHA的根浏览器记录写成同一轮。最终源码全235Reader回归另覆盖frame、sender/payload伪造、重复、路由/刷新迟到及冷路径。

## 当前验证与界限

仓库`verification/reader-frame-status-check.json`及输出：正式6文件240/240，role5、Reader235；内层Python Reader88与普通doctor22。typecheck/10文件lint0，附加ESM项目doctor22通过。独立check succeeded/current，214旧回执stale保留；前后指纹00e9abab…c41411相同。`current`仅覆盖声明输入，跨检出需重跑`pnpm run typecheck`。

未重跑全仓、最低Node、Windows、Claude/Fable或当前GPT-6.2与Ponytail组合。正常画布未额外读取；受控异步与伪造消息是回归观察，不作根IAB网络时序实测。

## 归档与清理

`candidate-role/`含所有角色文件（含未跟踪文件）；`candidate-manifest.json`登记字节/模式。`candidate.patch`只含已跟踪文件diff，不单独代表新增资产。归档快照为正式交付附件。

`cleanup.json`确认独占临时根、3测试服务、4标签全部清理；`running-resources.json`无活动测试资源。真实61789只读预览保留，最新backend/JS已在用户原URL实际载入2186字、830/830无横向溢出，未写真实陈列材料。

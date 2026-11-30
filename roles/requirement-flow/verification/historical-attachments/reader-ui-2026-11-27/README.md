> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 最新导航UI与阅读路径验收

2026-11-27，9938d04上的未提交候选。candidate-role完整保存当时角色（排除临时缓存/依赖），candidate-manifest按字节SHA列出；candidate.patch为相对HEAD的已跟踪改动，新资产已在candidate-role。核心604ea706…bd2f未变；未安装、同步或发流水线。

用户新反馈实际在真实61789复验：左任务标题单行省略，hover与键盘focus显示完整H5任务标题，aria-describedby关联；细滚动条/透明轨道/主题thumb，朱砂文字与细边底线选中，不再绿色大块；无原文标记的规则页phase-filter为空且display:none。CSS实际视口576x744、1600x1000、450x930无横向溢出，窄屏tooltip位于视口内。viewport override已reset，主题恢复light，用户10页保留最新H5目标。真实项目同时被其它工作更新，计数从85到87等按当时读取，不当作固定数据或本轮写入。

长目录PageDown实际scrollTop538.75；聚焦上方长链接自动滚回0后，tooltip仍可见且aria-describedby保留。这个场景最初发现焦点show后scroll又hide，已经修复并独立重跑；手动wheel/touch/滚动键、Escape、resize、换页会dismiss，滚出navigation自身scrollport不浮在页面。一次初始hover未开drawer，复核实际visibility后重开并确认hover成功；不把失败尝试当通过。最新原生IAB JPEG已内联显示，未落成独立图片文件。

fixture-target-removed为完全人工样例的目标删除后状态，terms-before.md恢复为fixture/terms.md即可重放：summary里显式H3拟议会正确分类本details正文，外部现状恢复；summary保持直接子项，手动开合、目录和重载深链展开可用；折叠历史和块引文的“可以交付”不再升格卡片首段，卡片/title显示当前“本轮已退回，必须补实测”；hidden/br首段仍正确。移除terms目标后复制的store-approval地址、目录、alias均稳定，失效提示保留br/inline并说明恢复条件。Diagram Review内联图、图像名称和放大dialog一致，不混入自动#。实际DOM事实见browser-observations.json。

当前candidate-role/verification/reader-ui-runner-check.json独立check为succeeded/current：4 Vitest文件24项（role5/search5/metadata4/links10，内含reader44/doctor22等Python）、typecheck、定点ESLint0，16.29s。使用官方--configLoader runner加载同一份配置，不改测试/超时/配置文件。默认bundle再次在RUN前等待，结束后reader-ui-final-check.json保留execution=failed；具体启动根因未定，不当测试pass，也不因重跑成功归因TMPDIR。旧20/18项等回执已stale，只证明各自历史输入。current只覆盖声明输入，tsc仅采集时通过，跨检出重新pnpm run typecheck。

按用户纠正，当前给原审核会话的请求只有“帮我审核 requirement-flow”，没有预设检查范围/结论；最终完整审核另写回主记录。若双方判断分歧，需保留理由、复现与影响向用户说明。最低Node20.19、Windows、当前全仓、Claude或GPT6.2与Ponytail组合未实测。

IAB34临时标签已关闭；临时项目/服务最终清理见cleanup.json。正式61789只读预览为用户保留。未复制或修改真实陈列内容。

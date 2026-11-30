> 派生导航副本：新增归档入口，并可能脱敏或修复历史链接；原件与副本摘要见[证据清单](../../historical-attachments-manifest.json)。
> [下载本项证据包](attachments.zip)，解压到本目录后阅读包内 README。跨项链接需同时解压对应包；冻结源码与历史回执均不代表当前 HEAD。

# 目录故障归属与冷导航验收

2026-11-28；本地 HEAD 9938d04 的未提交候选。核心 604ea706…bd2f 未变，未安装、提交、同步远程或启动流水线。最新完整独立审核待返回。

上一轮审核的两项实际问题均认同：目录无法建立不应归咎于健康目标；作者仍声明的失效分支应在热目录、刷新及新窗口保留原因。此次不增加核心编排或业务文档要求。

## 输入与实现范围

`initial-project/` 是三个独占合成项目的起点，`index-r2.md` 是只改变声明的新入口。三项目分别覆盖目录故障、配对读取和冷热导航。HTML 为路由探针，保留没有模型发布摘要的警告；不宣称真实业务节点或图/模型发布一致性通过。

最终 reader.py SHA-256 为 5a505268effb83e46b58c12ac236f6c0bf6fb8c5aadc7b571891b9aa4080b7a8，reader.js 为 33669f2e99fff77e1ac448a276e1c95b211a705f8c9bf8dad7a80da3494a38ea。

catalog建立失败独立携带阶段与实际来源，客户端统一撤旧目录可信度并将目标标成尚未核对。单读、all/tasks共用处理；普通目标自身错误仍保留。恢复成功按当前摘要重新核对。冷导航沿精确声明和错误表生成不可点击条目，不创造内容或第二份任务状态。

## 实测与回执

- `http-catalog-attribution.json`：真实五条路由分别在入口缺失404、非UTF8 415下点名入口；恢复同字节目标200。普通目标自身404/409没有catalog阶段标记。
- `ui-failure-observations.json`：IAB71–74实际普通票据、配对模型、all搜索和tasks整批失败；目标尚未核对、旧导航无href，明确指出目录故障。
- `ui-recovery-observations.json`：同版恢复实际读到原票据和revision1双摘要模型；新版先all批次不复活旧fast，刷新实际到check。IAB75–76热/刷新/新窗口各保留5项声明、2项精确禁用；作者撤声明才变3项，恢复来源和声明后5项可点。
- `http-cold-declarations.json` 与 `http-restored-r2.json`：对应后端目录对照。
- 仓库 `verification/reader-catalog-errors-check.json`：正式6文件214/214（role5、Reader209；内层reader87与普通doctor22），typecheck、10文件lint退出0；额外ESM目录doctor22通过。独立check为succeeded/current。前194项为stale，保留原始记录。
- 双向迟到请求、代际、局部状态字段由受控回归覆盖，不宣称根IAB注入过相应网络时序。

`current`只覆盖回执声明的输入。类型检查采集时通过，跨检出需重跑 `pnpm run typecheck`。未实跑全仓、最低Node、Windows、Claude/Fable或当前GPT-6.2与Ponytail组合。

## 归档与清理

`candidate-role/` 是含未跟踪文件的完整角色快照；`candidate-manifest.json`记录字节与权限。`candidate.patch`仅包含已跟踪文件的Git差异，不能单独重建新增文件。正式快照与本文为交付附件，不是临时资源。

`cleanup.json`确认三个样例服务、六个标签和独占临时根已清理。真实61789只读预览保留给用户，未写陈列材料；原URL实载2186字、830/830无横向溢出。

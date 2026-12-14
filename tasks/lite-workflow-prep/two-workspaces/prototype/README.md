# LW 双工作台 · 星禾门店运营

打开 [需求中心](http://127.0.0.1:4319/requirements) 跟进产品需求，或打开 [项目全景](http://127.0.0.1:4319/project) 查现行规则。这两页可以分别收藏、刷新和同时使用。所有示例均在本机运行。

## 怎样看数字

初始示例有 **5 条产品需求**。未完成 3 条，待归档 0 条，已归档 1 条。还有一条已终止的 R15，只在「全部需求」里保留。要找它，点「全部需求」并选择「已终止」。点编号或整行都能进详情。

四个页签的数字会跟着模块、阶段和「只看需要我决定的」一起变化。比如选「时效分析」，未完成 1 条，已归档 1 条，全部 2 条。当前页没有匹配时，可以直接去有结果的页签。点「清除筛选」会保留排序。加载失败时先提示重试。

## 三分钟走查

1. **今天要管哪件事。** 需求中心默认展示「未完成」，一行就是一条产品需求。看中间的进度和右边的下一步。R19 等你决定，R18 的计时规则有分歧，R17 的手机端验收有缺口。点「只看需要我决定的」可筛出 R19。
2. **为什么手机会误撤。** 进入 [R17 允许店长撤回申请](http://127.0.0.1:4319/requirements?project=xinghe&r=R17&v=V1)，在手机上可从进度下方的章节直达任务、验收和审核。也可以从流程图点击 [二次确认](http://127.0.0.1:4319/requirements?project=xinghe&r=R17&v=V1&rule=C02)。分别查看电脑和手机的结果。点手机端的「查看证据」，展开 [T06 首轮原件](http://127.0.0.1:4319/requirements?project=xinghe&r=R17&v=V1&rule=C02&device=mobile&record=T06#raw)。
3. **自己试一次。** 在 R17 点「试走撤回流程」。可以确认、取消，也能试「审核抢先」和「确认后断网」。断网后选择「恢复网络，查询原结果」。体验展示预期行为，不会改写示例中的验收结果。再展开 [状态机](http://127.0.0.1:4319/requirements?project=xinghe&r=R17&v=V1#state) 和 [前后端逻辑闭环](http://127.0.0.1:4319/requirements?project=xinghe&r=R17&v=V1#loop)，查看触发条件、结果和独立审核原件。
4. **查项目现在能做什么。** 从项目全景点「申请管理」和「查询申请」。现行说明 1.8 允许查询，尚不支持自行撤回。打开 [查看在研影响](http://127.0.0.1:4319/project?impact=1) 才显示拟改动。悬停或用键盘聚焦编号可读完整标题、状态和涉及的功能。手机直接点编号看需求。按返回恢复位置。
5. **查谁配合谁。** [技术架构](http://127.0.0.1:4319/project?view=tech) 里选「申请服务」可以反查关联功能。选 [查询申请](http://127.0.0.1:4319/project?view=tech&f=query#sequence) 可以按编号看处理顺序，展开「数据流」看各步传递的内容。
6. **核对什么时候能归档。** 在需求页顶部点「示例」，或在 R17 页面下方切换「演示进度」。修复后未复验仍有缺口。复验通过后重新打开首轮链接，原记录仍显示当时的失败，旁边可看 T08。整项独立复核通过，R17 才移入「待归档」，由本人决定。项目说明仍为 1.8。

## 直接找答案

按 `⌘ K`、`Ctrl K` 或 `/` 打开搜索，也可以点页头的搜索框。回车进入高亮结果，上下键可换一条。按浏览器返回恢复搜索和清单。推荐问题会定位并展开相应条款。

| 从哪里搜 | 输入示例 | 会打开什么 |
| --- | --- | --- |
| 需求 | `R17 V1 二次确认`、`手机失败`、`T07` | 对应版本的规则、首轮失败证据或修复任务 |
| 需求 | `R18 逻辑闭环` | 同一张单在列表计了 26 小时，报表只计 2 小时的原因 |
| 项目 | `申请服务`、`查询申请 时序图`、`查询申请 数据流图` | 组件职责或指定功能的图 |
| 需求 | `R19 24 小时`、`R19 开工范围`、`为什么手机端没通过？` | 提醒条件、需确认的范围或首轮失败原件 |
| 项目 | `审批`、`审批流程图` | 「通过或驳回」的规则或功能流程图 |
| 项目 | `撤回` | 现行 1.8 的结论。要看拟议规则可按提示到需求中心搜 |

## 核对原稿与操作页面

[核验页](http://127.0.0.1:4319/verify?page=3) 可切换五页原稿和三张阅读图。电脑为 1276 × 796，手机为 390 × 844。原稿未提供手机稿，手机按桌面稿做响应式适配。右侧可点击、搜索、滚动和打开弹层。原稿完整可见时保持原位，原寸或放大后可按滚动范围同步。[第 5 页复核通过](http://127.0.0.1:4319/verify?page=5&scene=3) 的右侧写明「尚未归档」和「整项归档成功后」。

独立页面只在本地浏览器保留 R17 演示进度，同源标签页共享。需要重新开始时选「首轮实测失败」。核验页进度独立。「单独打开」沿用独立页面保存的进度。核验页点击「复位」即可恢复。推荐问题和证据使用预置的星禾样例。未接入模型、真实业务、审批、归档、消息或部署服务。复制只生成文字，不改变任何决定。

## 本机服务

服务仅监听本机回环地址，按固定清单提供页面和资源。启动命令退出后，后台进程仍可访问。未安装登录项或开机自启。重启电脑或停止进程后，在 AIRules 仓库根目录运行以下命令即可恢复。

```sh
node tasks/lite-workflow-prep/two-workspaces/prototype/server.mjs 4319 --background
```

查看监听进程可用 `lsof -nP -iTCP:4319 -sTCP:LISTEN`。停止前用 `ps -p <PID> -o command=` 核实属于本目录的 server.mjs，再运行 `kill -TERM <PID>`。服务依赖 Node.js，无需安装包。

## 交付文件

| 文件 | 用途 |
| --- | --- |
| [index.html](index.html)、[app.js](app.js) | 两个入口、地址与历史记录、搜索、弹层和键盘交互 |
| [data.js](data.js)、[ui.js](ui.js) | 星禾样例、流程、任务、公共导航和控件 |
| [project.js](project.js)、[store.svg](store.svg) | 项目全景、业务、12 个功能、技术组件、历史和拟议影响 |
| [requirements.js](requirements.js)、[evidence.js](evidence.js) | 需求清单、版本与审核、各端记录、修复复验和归档预览 |
| [style.css](style.css)、[server.mjs](server.mjs) | 响应式样式和只读本地服务 |
| [verify/index.html](verify/index.html)、[check.js](verify/check.js)、[check.css](verify/check.css) | 独立左右核验工具，仅供开发 |
| verify/design-1.png 至 verify/design-5.png | PDF 五页原尺寸渲染，核验页长期使用 |
| [verify/screens/](verify/screens/) | 浏览器验收截图，文件索引见下方 |

## 验收记录

2026-12-14 用 Codex 内置浏览器核对页签数量及筛选。内置浏览器在收尾时断开连接，最终版用本机 Chromium 与 Playwright 复核两个入口、状态切换、搜索及核验页，保留 51 张验收截图。以下是原型的检查结果，页面里的星禾业务记录均为示例。

- **列表与数量**　4 种进度 × 4 种排序 × 5 种模块选择 × 8 种阶段选择 × 2 种本人筛选 × 4 个页签，共 5,120 种组合。用独立的示例清单核对四个数字、本人待决定数、需求编号、顺序及空结果提示。另在 34 种宽度下检查页签间距与触控范围。
- **定位与返回**　从需求、项目、在研影响和版本入口遍历 693 个地址，检查页面、锚点和重复元素编号。在 100 个页面或版本上逐次点开并返回 344 个推荐问题，检查目标可见性和焦点恢复。另测 12 条无效链接、空资料、加载重试、存储不可用。
- **布局**　32 种页面或展开状态各测 33 种宽度，从 320 到 1920 像素共 1,056 组。检查页面和主要控件没有横向溢出、标题与内容间距至少 16 像素、筛选项文字完整。
- **搜索**　34 次需求搜索、21 次项目搜索和 6 个无匹配场景。覆盖全角字符、编号后跟数字、版本隔离、日常问法、键盘选择、跨页返回及保留在研影响。指定 V1 时不混入 V2 草案。
- **流程**　检查 8 个在研编号的状态色和标题，覆盖触屏、悬停、禁用提示与恢复条件、V0/V1/V2 切换。分别体验确认、取消、审核抢先、断网查回结果，均未改写首轮证据。
- **进度**　9 个同源页面同时核对首轮、已修复、独立复验通过、整项复核通过和恢复首轮。任务完成数依次为 6/8、7/8、8/8、8/8、6/8。前两种保留缺口，第三种等待独立复核，第四种待本人决定归档。T06 保留首轮记录，T08 产生前提示尚不可用，复验通过后可从首轮直达 T08。项目说明仍为 1.8。
- **左右核验**　检查五页原稿和三张阅读图、桌面与固定手机视口、手机弹层、独立进度及复位。在 150% 下检查 80 个双向滚动位置，左右进度差均不超过 0.6 个百分点。自动检查未检测到外部请求。
- **范围**　手机使用触屏模拟与固定视口，未在实体手机、Safari 或 Firefox 复测。未验证生产账号、真实审批、线上部署或归档同步。

### 截图索引

| 场景 | 桌面 | 手机 | 原稿与可操作页面 |
| --- | --- | --- | --- |
| 项目全景 | [全景](verify/screens/project.png) | [全景](verify/screens/phone-project.png) | [第 1 页](verify/screens/compare-project.png) |
| 需求中心 | [清单](verify/screens/requirements.png) | [清单](verify/screens/phone-requirements.png) | [第 2 页](verify/screens/compare-requirements.png) |
| 全部需求 | [5 条记录](verify/screens/all-requirements.png) | [含终止记录](verify/screens/phone-all.png) | [页签数量](verify/screens/compare-all.png) |
| 筛选和跳转 | [时效分析](verify/screens/filtered.png) · [待归档](verify/screens/pending-list.png) | [无匹配时直达](verify/screens/phone-no-match.png) | [交互核验](http://127.0.0.1:4319/verify?page=2) |
| R17 | [详情](verify/screens/detail.png) | [详情](verify/screens/phone-detail.png) | [第 3 页](verify/screens/compare-detail.png) |
| 二次确认 | [规则](verify/screens/rule.png) | [规则](verify/screens/phone-rule.png) | [第 4 页](verify/screens/compare-rule.png) · [手机](verify/screens/compare-phone.png) |
| 归档预览 | [有缺口](verify/screens/archive.png) | [有缺口](verify/screens/phone-archive.png) | [第 5 页](verify/screens/compare-archive.png) |
| 待本人决定 | [尚未归档](verify/screens/archive-ready.png) | [尚未归档](verify/screens/phone-archive-ready.png) | [电脑](verify/screens/compare-archive-ready.png) · [手机](verify/screens/compare-phone-archive.png) |

- [手机章节直达](verify/screens/phone-sections.png) · [手机首轮记录与最新复验](verify/screens/phone-history.png)
- [在研影响](verify/screens/impact.png) · [需求搜索](verify/screens/search.png) · [手机搜索对照](verify/screens/compare-phone-search.png) · [320 宽](verify/screens/small-list.png) · [820 宽](verify/screens/tablet-list.png)
- [R18](verify/screens/r18.png) · [R19](verify/screens/r19.png) · [V2 草案](verify/screens/draft.png) · [双审核](verify/screens/reviews.png) · [禁用原因](verify/screens/disabled.png)
- [首轮记录](verify/screens/first-evidence.png) · [手机原件](verify/screens/phone-evidence.png) · [修复后回看首轮](verify/screens/resolved-history.png) · [T08 复验](verify/screens/retest.png)
- [在研标记对照](verify/screens/compare-impact.png) · [手机在研标记](verify/screens/phone-impact.png) · [系统架构](verify/screens/architecture.png) · [时序与数据流](verify/screens/timing.png)
- [撤回演示](verify/screens/walkthrough.png) · [手机审核抢先](verify/screens/phone-walk.png) · [手机断网恢复对照](verify/screens/compare-phone-walk.png)
- [状态机对照](verify/screens/compare-reviews.png) · [R18 计时分歧](verify/screens/r18-review.png)

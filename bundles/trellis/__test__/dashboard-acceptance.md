# Trellis Dashboard：补齐三项验收

这组测试补 PR #19 回执里仍未验收的三件事：真实页面操作、系统默认浏览器自动打开、Windows Ctrl+C 后退出与端口释放。保留原来的 `dashboard-windows-smoke.ps1`；原脚本的 API 测试和强制清理不能代替这里的验收。

## 每个脚本负责什么

| 文件 | 做什么 | 可以证明什么 |
| --- | --- | --- |
| `dashboard-browser-acceptance.mjs` | 用真实浏览器点击任务、PRD、规范与工作区，检查前进后退、刷新和错误 | 当前操作系统与当前浏览器的页面渲染、导航和只读行为 |
| `dashboard-console-acceptance.py` | 在独立 Windows console 中启动原 launcher，发送真正的 `CTRL_C_EVENT`，等待退出后重新绑定端口 | 原生 Windows console 事件、launcher、采样到的后代、真实服务进程退出及端口可复用 |
| `dashboard-auto-open.ps1` | 不传 `--no-open`，观察系统默认浏览器的地址栏和本次项目的唯一页面标题 | 本次默认浏览器实际出现并显示正确项目；支持 UI Automation 或明确的人工确认 |
| `dashboard-acceptance-fixture.mjs` | 新建一次性中文、空格路径项目，并用真实 `installExtension` 投影 launcher | 供 console 测试使用的独立项目，拒绝覆盖已有目录 |

三个结果分别保存，不把一次 HTTP 200、一次手动 `page.goto()` 或一次强杀算作三项全部通过。

## 准备：在 Windows 的 PowerShell 7.3+ 中执行

需要 Node.js（新增 CI 用 22）、npm、Python 3.9+。先应用补丁，再在 AIRules 仓库根目录打开 PowerShell。首次准备需要下载固定的 dashboard 包及浏览器测试依赖。

浏览器工具装进本次临时目录。不要把 `node_modules` 装到 `bundles/trellis` 目录内：角色投影测试会检查整个角色来源，嵌套依赖的符号链接会影响原有测试。

```powershell
$DashboardEvidence = Join-Path $env:TEMP ('AIRules-dashboard-' + [guid]::NewGuid().ToString('N'))
$DashboardTools = Join-Path $DashboardEvidence 'tools'
New-Item -ItemType Directory -Path $DashboardTools -Force | Out-Null
Copy-Item bundles/trellis/__test__/dashboard-acceptance-tools/package.json,bundles/trellis/__test__/dashboard-acceptance-tools/package-lock.json -Destination $DashboardTools
npm ci --prefix $DashboardTools --ignore-scripts --no-audit --no-fund
if ($LASTEXITCODE -ne 0) { throw '浏览器测试依赖安装失败' }
node "$DashboardTools/node_modules/playwright/cli.js" install chromium
if ($LASTEXITCODE -ne 0) { throw '浏览器安装失败；也可使用下面的本机 Edge 方案' }
```

`package-lock.json` 固定 Playwright 1.62.1 及其依赖。已装 Microsoft Edge 时，可跳过 Chromium 下载，并在页面测试命令后加 `--channel msedge`。两种方式都会在回执中记录实际浏览器版本。

## 1. 真实页面渲染与导航

```powershell
node bundles/trellis/__test__/dashboard-browser-acceptance.mjs --tools-directory $DashboardTools --output "$DashboardEvidence/browser"
```

想同时看见浏览器窗口，加 `--headed`。端口默认 3784；若已占用，可以显式加 `--port 38784`。工具目录和输出目录都使用明确参数；输出目录必须是新的，已有目录会被拒绝。

测试会创建自己的中文、空格路径项目，启动原始 launcher 和 `@terranc/trellis-dashboard@0.1.5`，然后实际执行：

1. 等待页面、样式和中文项目标题可见。
2. 点击任务，打开详情并显示 PRD/Markdown。
3. 搜索规范文档、点击结果。
4. 切换工作区、开发者与会话，检查浏览器前进后退。
5. 比较浏览前后的全部项目文件 SHA-256。
6. 由测试修改任务状态，再刷新并重载详情深链接，确认 Review 可见。
7. 检查 JavaScript 错误、控制台错误、同源失败请求、HTTP 错误以及写入请求。

它保存 `result.json`、五张截图、`trace.zip`、launcher 日志及文件哈希清单。进程清理明确标注为测试收尾，不是 Ctrl+C 证据。依赖或浏览器缺失是 `BLOCKED` / 退出码 2；业务断言失败为 `FAIL` / 退出码 1。

## 2. Windows Ctrl+C、进程退出与端口复用

```powershell
node bundles/trellis/__test__/dashboard-acceptance-fixture.mjs --output "$DashboardEvidence/console-fixture"
if ($LASTEXITCODE -ne 0) { throw '一次性测试项目创建失败' }
$DashboardFixture = Get-Content -LiteralPath "$DashboardEvidence/console-fixture/fixture.json" -Raw | ConvertFrom-Json
python bundles/trellis/__test__/dashboard-console-acceptance.py --project $DashboardFixture.project --launcher $DashboardFixture.launcher --output "$DashboardEvidence/console/result.json"
```

脚本自动选空闲端口。默认启动超时 120 秒、退出超时 15 秒，可用 `--startup-seconds` / `--shutdown-seconds` 调整。它保留真实 `launcher → npm.cmd → dashboard` 链路；不向 stdin 写入伪造的 Ctrl+C 字节，也不发送 Ctrl+Break。

发送真实 `CTRL_C_EVENT` 以后，必须同时满足：launcher 退出、采样到的全部后代退出、真实服务 PID 退出、IPv4/IPv6 均无监听、同一 IPv4 端口能够独占重新绑定。进程身份通过句柄、PID、创建时间和父进程生存期关联，避免误认复用的 PID。

**先写验收结论，再清理残留。只要需要强制清理，最终结果就是 FAIL。** Linux/WSL 会返回 `BLOCKED` / 退出码 2。

范围说明：这验证 Windows 控制台 Ctrl+C 事件，不验证某个终端软件的物理快捷键映射。进程树使用轮询，覆盖已观察到的后代与实际服务 PID；它不是操作系统内核的全部进程创建审计。

## 3. 默认浏览器自动打开

在未锁屏、具有交互桌面的 Windows 上执行（CI 也允许执行，但不能跳过桌面环境检查）：

```powershell
pwsh -NoProfile -File bundles/trellis/__test__/dashboard-auto-open.ps1 -RepoRoot .
```

脚本会自动投影新项目、选取端口，启动时不加 `--no-open`。它不会自己打开地址、输入地址或修改默认浏览器。

默认模式用只读 UI Automation 观察 Edge、Chrome、Firefox：真实页面 Document 内必须显示本次独有的项目标题；网址必须来自浏览器地址栏的 UIA 读数，或（浏览器不暴露地址栏时）浏览器本身进程启动参数里准确的本次 URL。两种证据都不能单独算通过，必须同时观察到网页实际内容。上游根页面默认打开 Docs，因此用项目标题作为标记。观察不到时记录 `BLOCKED`，不会凭“浏览器进程存在”判定通过。诊断记录只保存控件数量与匹配状态，不保存无关网址或进程命令行。对 Chromium UIA 文档还会尝试只在内存中匹配可访问的页面正文（不写入正文内容）；仅在一次性的 GitHub CI 虚拟机上可保存浏览器窗口截图以供复核。

若本机浏览器不提供 UI Automation 信息，可以运行人工辅助模式：

```powershell
pwsh -NoProfile -File bundles/trellis/__test__/dashboard-auto-open.ps1 -RepoRoot . -Manual
```

按提示先按 B 确认启动前没有目标页，再按 P 确认浏览器确实自动出现、URL 正确、唯一项目标题可见。只观察，不手动输入或打开 URL。人工通过保存为 **PASS_MANUAL**，与自动观察的 PASS 分开。

此脚本在结束时打印自己的证据目录，保留 JSON 和 launcher 日志。它只按记录的进程身份清理本次服务进程，保留浏览器。其清理同样不算 Ctrl+C 验收。

## CI 接入

`.github/workflows/ci.yml` 新增独立 Windows job：安装临时测试工具、真实 Chromium 页面测试、原生 console Ctrl+C 测试，最后无论成功失败都上传回执、日志、截图和 trace。沿用原有 push / pull_request 触发，没有新增发布动作。

自动打开浏览器现在也接入 Windows CI 的 **非人工 UI Automation 验收**，与原有两个测试一起构成强制检查。脚本不修改默认浏览器设置，也不主动打开 URL。若 GitHub-hosted runner 没有可用的交互桌面，测试将返回 `BLOCKED`（退出码 2），**CI 会显示失败**；不能因为其它检查通过就合并。此时应在有未锁定交互桌面的 Windows runner 上执行相同的测试并取得 PASS 回执，再决定是否合并。

CI 通过 `-EvidenceParent` 将独立的 `result.json`、UIA 观察结果、进程日志和安装日志上传为工件，方便追查。`PASS_MANUAL` 不能在 CI 中使用；CI 必须取得 `PASS`。

## 最新验收回执（2026-12-01，PR #21）

PR #21 已于 2026-12-01 合并到 `main`，合并提交为 `77cb68b236aa1012c28c2c3bb93feb27ac4a36b1`。早期版本中关于 Windows 原生测试和桌面自动打开的待验收说明已过期；PR #21 合入后，这两项均已取得实际 Windows CI PASS 回执，当前结论以本节为准。

**结论：三项验收全部通过。** 证据来自 GitHub Actions run [46556731289](https://github.com/moluoxixi/AIRules/actions/runs/46556731289)，其中 Windows 验收 job [142333587645](https://github.com/moluoxixi/AIRules/actions/runs/46556731289/job/142333587645) 的浏览器、Ctrl+C、默认浏览器自动打开步骤均为 `success`；该次 CI 共 9/9 个 job 成功。

| 验收项 | 结果 | 实际回执 |
| --- | --- | --- |
| 真实浏览器页面与导航 | **PASS** | 原生 Windows runner；Playwright 1.62.1、Chromium Headless Shell 151.0.7922.34；8/8 项检查通过，覆盖真实包启动、页面渲染、任务/PRD、规范搜索、工作区和历史导航、查看不改写项目文件、状态更新与深链接重载，以及浏览器/网络错误检查。 |
| Windows Ctrl+C 与端口释放 | **PASS** | Windows Server 2025（build 10.0.26100）、Node.js 22.23.5、Python 3.12.10；通过真实 `GenerateConsoleCtrlEvent(CTRL_C_EVENT)` 发送控制台事件。Launcher 与已观察到的后代全部退出，IPv4/IPv6 均无监听，同一 IPv4 端口独占重新绑定成功；`forcedCleanup=false`。 |
| 系统默认浏览器自动打开 | **PASS** | Windows Server 2025（build 10.0.26100）、PowerShell 7.6.10；启动时未传 `--no-open`，未手动打开 URL。UI Automation 观察到 Microsoft Edge 158.0.4370.33、地址栏目标 URL 匹配、可见网页文档及本次唯一项目标记文本，`projectMarkerVisible=true`。启动前基线为 `NO_VISIBLE_TARGET`。 |

### 回执边界

- 浏览器测试证明 Chromium 中的实际页面渲染与交互；它不是对所有用户浏览器版本的覆盖。
- Ctrl+C 测试验证 Windows 控制台事件和进程/端口退出结果，不验证不同终端软件的物理键盘快捷键映射；轮询只能覆盖已观察到的进程后代。
- 默认浏览器测试在 GitHub-hosted 一次性 Windows 桌面上通过，实际打开的是该 runner 的系统默认 Edge。它不等于已在用户自己的 Windows 电脑上复验。
- 默认浏览器脚本结束时会清理本次测试服务进程；该清理不是 Ctrl+C 证据。回执记录清理无错误（`errors=[]`），浏览器进程未被终止。
- GitHub-hosted runner 为跳过 Edge 首次运行向导，在一次性 VM 的当前用户范围设置了 `HideFirstRunExperience=1`。这不修改默认浏览器关联，也不代表测试覆盖了用户首次配置 Edge 的向导流程；详见下节。

### CI 证据工件

- [PR #21](https://github.com/moluoxixi/AIRules/pull/21)
- [CI run 46556731289](https://github.com/moluoxixi/AIRules/actions/runs/46556731289)
- [Windows 验收 job 142333587645](https://github.com/moluoxixi/AIRules/actions/runs/46556731289/job/142333587645)
- [合并提交 77cb68b](https://github.com/moluoxixi/AIRules/commit/77cb68b236aa1012c28c2c3bb93feb27ac4a36b1)
- 工件：`trellis-dashboard-acceptance-46556731289-1`（Artifact ID `15443247877`），SHA-256：`080c319aa9eec30df87dcbaad4fc6525ad6a23256ce2245a002cb62664e51bb3`；GitHub 保留至 2026-12-15。
- [Windows GenerateConsoleCtrlEvent 规则](https://learn.microsoft.com/en-us/windows/console/generateconsolectrlevent)
- [Windows 进程创建标志](https://learn.microsoft.com/en-us/windows/win32/procthread/process-creation-flags)

Ctrl+C 不能通过非零 process group ID 定向发送，`CREATE_NEW_PROCESS_GROUP` 还会改变 Ctrl+C 行为；因此测试使用独立新 console，辅助进程附着后发送 `CTRL_C_EVENT(0, 0)`。这些 API 的投递成功不等于进程已经退出，后续退出和端口断言仍不可省略。

### GitHub 托管 Windows 测试机的 Edge 首次运行界面

原生 Windows CI 已证明默认 Edge 进程收到本次唯一的 `http://localhost:<port>`，但空白用户配置会先显示“Make Microsoft Edge your own”首次运行向导，盖住页面。为让默认浏览器打开功能可重复自动验收，CI 在 **GitHub-hosted 一次性虚拟机** 的当前用户范围内设置 Microsoft Edge 官方策略 `HKCU:\\Software\\Policies\\Microsoft\\Edge / HideFirstRunExperience=1`，跳过该首次运行向导。此策略不改变 Windows 默认浏览器关联、不指定额外浏览器，也不影响 AIRules 安装用户。CI 仍必须观察到真实 Edge 的正确 URL 与唯一项目标题才会 PASS；仅看到 Edge 欢迎页不会通过。该 CI 不宣称覆盖首次打开完全未配置的 Edge 向导操作。微软文档：https://learn.microsoft.com/en-us/deployedge/microsoft-edge-policies/hidefirstrunexperience

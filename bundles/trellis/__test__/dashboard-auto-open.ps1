# Native Windows desktop acceptance for the system-default browser only.
# This script never navigates a browser, changes its defaults, or sets BROWSER.
# Automatic observation is deliberately conservative; use -Manual when UIA is unavailable.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$RepoRoot,
    [string]$EvidenceParent,
    [switch]$Manual,
    [ValidateRange(30, 600)][int]$StartupSeconds = 120,
    [ValidateRange(10, 180)][int]$ObserveSeconds = 45,
    [ValidateRange(30, 600)][int]$ManualSeconds = 120
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$RunId = [guid]::NewGuid().ToString('N')
$EvidenceBase = if ([string]::IsNullOrWhiteSpace($EvidenceParent)) { [IO.Path]::GetTempPath() } else { [IO.Path]::GetFullPath($EvidenceParent) }
$TestRoot = Join-Path $EvidenceBase "AIRules-auto-open-$RunId"
$Fixture = Join-Path $TestRoot 'project with spaces 中文'
$TaskTitle = "自动打开验收 $RunId"
$ProjectName = "AIRules-auto-open-$RunId"
$Utf8 = [Text.UTF8Encoding]::new($false)
$Server = $null
$Observer = $null
$Reservation = $null
$Tracked = @{}
$OldCache = $env:npm_config_cache
$CacheChanged = $false
$Phase = 'preflight'
$Result = [ordered]@{
    schemaVersion = 1; gate = 'automatic-default-browser-launch'; result = 'BLOCKED'
    method = $(if ($Manual) { 'human-confirmed' } else { 'read-only-windows-uia' })
    startedAt = [DateTime]::UtcNow.ToString('o'); finishedAt = $null
    platform = [Environment]::OSVersion.VersionString; powershell = $PSVersionTable.PSVersion.ToString()
    repoHead = $null; launcherSha256 = $null; testSha256 = $null; node = $null; npm = $null
    package = '@terranc/trellis-dashboard@0.1.5'; fixture = $Fixture; taskTitle = $TaskTitle; projectName = $ProjectName
    fixtureApiVerified = $false
    requestedPort = $null; actualUrl = $null; baseline = $null; observation = $null
    stdout = (Join-Path $TestRoot 'launcher.stdout.log'); stderr = (Join-Path $TestRoot 'launcher.stderr.log')
    failure = $null; cleanup = $null
    scope = 'Automatic opening of the default browser; does not certify navigation or Ctrl+C.'
}

function Write-Utf8([string]$Path, [string]$Text) {
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($Path)) | Out-Null
    [IO.File]::WriteAllText($Path, $Text, $Utf8)
}
function Block([string]$Message) { throw "BLOCKED: $Message" }
function Read-SharedLog([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return '' }
    $Stream = [IO.File]::Open($Path, 'Open', 'Read', 'ReadWrite')
    try {
        $Reader = [IO.StreamReader]::new($Stream, $Utf8, $true)
        try { return $Reader.ReadToEnd() } finally { $Reader.Dispose() }
    } finally { $Stream.Dispose() }
}
function Track-ServerProcesses {
    if ($null -eq $Server) { return }
    # Only the service and its command interpreters are eligible for cleanup.
    # Never use taskkill /T: a browser opened by the service can be a descendant.
    $Rows = @(Get-CimInstance Win32_Process -ErrorAction Stop |
        Where-Object { $_.Name -in @('node.exe', 'cmd.exe', 'powershell.exe', 'pwsh.exe', 'conhost.exe', 'OpenConsole.exe') })
    for ($Depth = 0; $Depth -lt 12; $Depth++) {
        $Added = $false
        foreach ($Row in $Rows) {
            $ChildId = [int]$Row.ProcessId
            $ParentId = [int]$Row.ParentProcessId
            if ($Tracked.ContainsKey($ChildId) -or -not $Tracked.ContainsKey($ParentId)) { continue }
            try {
                $Parent = Get-Process -Id $ParentId -ErrorAction Stop
                if ($Parent.StartTime.ToUniversalTime().Ticks -ne $Tracked[$ParentId].startTicks) { continue }
                $Child = Get-Process -Id $ChildId -ErrorAction Stop
                if ($Child.StartTime -lt $Parent.StartTime) { continue }
                $Tracked[$ChildId] = @{ id = $ChildId; startTicks = $Child.StartTime.ToUniversalTime().Ticks; depth = ($Tracked[$ParentId].depth + 1) }
                $Added = $true
            } catch { } # A child can exit between enumeration and inspection.
        }
        if (-not $Added) { break }
    }
}
function Confirm-Manual([string]$Question, [char]$AcceptKey) {
    if ([Console]::IsInputRedirected) { Block 'Manual mode requires an interactive console.' }
    while ([Console]::KeyAvailable) { [Console]::ReadKey($true) | Out-Null }
    Write-Host $Question
    Write-Host "Press $AcceptKey to confirm, N to reject. Timeout: $ManualSeconds seconds."
    $Deadline = [DateTime]::UtcNow.AddSeconds($ManualSeconds)
    while ([DateTime]::UtcNow -lt $Deadline) {
        Track-ServerProcesses
        if ([Console]::KeyAvailable) {
            $Key = [char]::ToUpperInvariant([Console]::ReadKey($true).KeyChar)
            if ($Key -eq $AcceptKey) { return $true }
            if ($Key -eq 'N') { return $false }
        }
        Start-Sleep -Milliseconds 250
    }
    Block 'Manual confirmation timed out; no acceptance was recorded.'
}
function Observe-Browser([string]$Mode, [int]$Seconds) {
    $Output = Join-Path $TestRoot "$Mode.uia.json"
    $Arguments = '-NoProfile -NonInteractive -MTA -File "{0}" -Port {1} -Marker "{2}" -Mode {3} -Seconds {4} -Output "{5}"' -f `
        (Join-Path $TestRoot 'observe-uia.ps1'), $Result.requestedPort, $ProjectName, $Mode, $Seconds, $Output
    $script:Observer = Start-Process -FilePath (Join-Path $PSHOME 'pwsh.exe') -ArgumentList $Arguments `
        -RedirectStandardOutput (Join-Path $TestRoot "$Mode.uia.stdout.log") `
        -RedirectStandardError (Join-Path $TestRoot "$Mode.uia.stderr.log") -WindowStyle Hidden -PassThru
    $Deadline = [DateTime]::UtcNow.AddSeconds($Seconds + 10)
    do {
        Track-ServerProcesses
        $Observer.Refresh()
        if ($Observer.HasExited) { break }
        if ([DateTime]::UtcNow -ge $Deadline) {
            $Observer.Kill()
            $Observer.WaitForExit(5000) | Out-Null
            Block 'UI Automation observer timed out. Try -Manual on an unlocked desktop.'
        }
        Start-Sleep -Milliseconds 250
    } while ($true)
    if (-not (Test-Path -LiteralPath $Output)) { Block 'UI Automation did not produce an observation. Try -Manual.' }
    return [IO.File]::ReadAllText($Output) | ConvertFrom-Json
}

try {
    [IO.Directory]::CreateDirectory($TestRoot) | Out-Null
    if ($PSVersionTable.PSVersion -lt [version]'7.3' -or -not $IsWindows) { Block 'Native Windows and PowerShell 7.3+ are required; WSL is not Windows evidence.' }
    if (-not [Environment]::UserInteractive -or [Diagnostics.Process]::GetCurrentProcess().SessionId -eq 0) { Block 'An interactive Windows desktop is required, not a service or ordinary CI runner.' }
    # CI is allowed only when it really provides an interactive desktop;
    # a service/Session-0 runner must return BLOCKED rather than claiming PASS.
    if ($Manual -and $env:GITHUB_ACTIONS -eq 'true') { Block 'CI must use unattended UIA; manual confirmation cannot count as a CI PASS.' }
    if (-not [string]::IsNullOrWhiteSpace($env:BROWSER)) { Block 'BROWSER is set. Remove that override yourself before testing the system default browser.' }
    $RepoRoot = (Resolve-Path -LiteralPath $RepoRoot).Path
    $NodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
    $NpmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if ($null -eq $NodeCommand -or $null -eq $NpmCommand) { Block 'Node.js with npm must be installed.' }
    $Node = $NodeCommand.Source
    $Result.node = (& $Node --version | Out-String).Trim()
    $Result.npm = (& $NpmCommand.Source --version | Out-String).Trim()
    if (Get-Command git.exe -ErrorAction SilentlyContinue) {
        $Head = (& git.exe -C $RepoRoot rev-parse HEAD 2>$null | Out-String).Trim()
        if ($LASTEXITCODE -eq 0 -and $Head -match '^[0-9a-f]{40}$') { $Result.repoHead = $Head }
    }
    $Result.testSha256 = (Get-FileHash -LiteralPath $PSCommandPath -Algorithm SHA256).Hash
    $Installer = Join-Path $RepoRoot 'bundles/trellis/skills/init-project/scripts/install-extension.mjs'
    $Asset = Join-Path $RepoRoot 'bundles/trellis/skills/init-project/assets/project-extension/runtime/airules-dashboard.mjs'
    if (-not (Test-Path -LiteralPath $Asset)) { Block 'The Trellis launcher asset is missing.' }
    if (-not [IO.File]::ReadAllText($Asset).Contains($Result.package)) { Block 'The pinned dashboard package changed; review this acceptance before running it.' }

    # UIA is queried in a disposable process, so a hung accessibility provider is bounded.
    # Only a matching test URL and matching project heading are retained; no window titles,
    # unrelated URLs, document text, screenshots, or browser profile data are saved.
    Write-Utf8 (Join-Path $TestRoot 'observe-uia.ps1') @'
param([int]$Port, [string]$Marker, [string]$Mode, [int]$Seconds, [string]$Output)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$Result = [ordered]@{ result = 'BLOCKED'; reason = $null; supportedWindows = 0; addressBars = 0; targetUrls = 0; visibleDocuments = 0; markerElements = 0; browserInvocationUrl = $false; markerTextMatches = 0; projectMarkerVisible = $false; browser = $null; browserVersion = $null }
function Is-TestUrl([string]$Value) {
    $Candidate = $Value.Trim()
    if ($Candidate -notmatch '^https?://') { $Candidate = "http://$Candidate" }
    $Uri = $null
    return [Uri]::TryCreate($Candidate, [UriKind]::Absolute, [ref]$Uri) -and
        $Uri.Scheme -eq 'http' -and $Uri.Host -eq 'localhost' -and $Uri.Port -eq $Port -and $Uri.UserInfo -eq ''
}
try {
    Add-Type -AssemblyName @('UIAutomationClient', 'UIAutomationTypes')
    $EditCondition = [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Edit)
    $DocCondition = [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Document)
    $MarkerCondition = [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::NameProperty, $Marker)
    function Has-BrowserInvocationUrl($Browsers) {
        # Read the launcher's URL from a browser process command line only as
        # a fallback when the native address bar is not exposed to UIA.
        # Never save command lines or inspect unrelated process content.
        foreach ($Proc in @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -in @('msedge.exe', 'chrome.exe', 'firefox.exe') })) {
            if (-not $Browsers.ContainsKey([int]$Proc.ProcessId)) { continue }
            foreach ($Match in [regex]::Matches([string]$Proc.CommandLine, 'https?://localhost:\d+[^\s"''<>]*')) {
                if (Is-TestUrl $Match.Value) { return $true }
            }
        }
        return $false
    }
    $Deadline = [DateTime]::UtcNow.AddSeconds($Seconds)
    $NextCommandLineProbe = [DateTime]::MinValue
    $LastBrowserWindow = $null
    do {
        $Browsers = @{}
        Get-Process -Name @('msedge', 'chrome', 'firefox') -ErrorAction SilentlyContinue | Where-Object { $_.SessionId -eq [Diagnostics.Process]::GetCurrentProcess().SessionId } | ForEach-Object { $Browsers[$_.Id] = $_ }
        $Windows = [System.Windows.Automation.AutomationElement]::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
        $Result.supportedWindows = 0; $Result.addressBars = 0; $Result.targetUrls = 0; $Result.visibleDocuments = 0; $Result.markerElements = 0
        if ($Mode -ne 'baseline' -and -not $Result.browserInvocationUrl -and $Browsers.Count -gt 0 -and [DateTime]::UtcNow -ge $NextCommandLineProbe) {
            $Result.browserInvocationUrl = Has-BrowserInvocationUrl $Browsers
            $NextCommandLineProbe = [DateTime]::UtcNow.AddSeconds(2)
        }
        foreach ($Window in $Windows) {
            $BrowserId = $Window.Current.ProcessId
            if (-not $Browsers.ContainsKey($BrowserId) -or $Window.Current.IsOffscreen) { continue }
            $Result.supportedWindows++
            $LastBrowserWindow = $Window
            $UrlMatched = $false
            foreach ($Edit in $Window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $EditCondition)) {
                if ($Edit.Current.IsOffscreen) { continue }
                # Restrict to an address/URL control outside web document content.
                if ($Edit.Current.AutomationId -notmatch '(?i)(omnibox|address|urlbar)' -and $Edit.Current.Name -notmatch '(?i)(address|地址|网址|url)') { continue }
                $Parent = $Edit; $OutsideDocument = $false
                for ($Depth = 0; $Depth -lt 80; $Depth++) {
                    $Parent = [System.Windows.Automation.TreeWalker]::ControlViewWalker.GetParent($Parent)
                    if ($null -eq $Parent -or $Parent.Current.ControlType -eq [System.Windows.Automation.ControlType]::Document) { break }
                    if ([System.Windows.Automation.Automation]::Compare($Parent, $Window)) { $OutsideDocument = $true; break }
                }
                if (-not $OutsideDocument) { continue }
                $Pattern = $null
                if (-not $Edit.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$Pattern)) { continue }
                $Result.addressBars++
                if (Is-TestUrl ([System.Windows.Automation.ValuePattern]$Pattern).Current.Value) { $UrlMatched = $true; $Result.targetUrls++ }
            }
            # Inspect rendered web content even if Edge hides the address bar
            # from UIA. A browser process alone never proves page rendering.
            $MarkerVisible = $false
            foreach ($Doc in $Window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $DocCondition)) {
                if ($Doc.Current.IsOffscreen -or $Doc.Current.BoundingRectangle.IsEmpty) { continue }
                $Result.visibleDocuments++
                # Some Chromium accessibility providers expose only a Document
                # TextPattern, not an individually named heading element.
                try {
                    $TextPattern = $null
                    if ($Doc.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern, [ref]$TextPattern)) {
                        $DocText = ([System.Windows.Automation.TextPattern]$TextPattern).DocumentRange.GetText(-1)
                        if ($DocText -and $DocText.Contains($Marker)) {
                            $Result.markerTextMatches++; $MarkerVisible = $true; break
                        }
                    }
                } catch { } # Do not persist private document text or provider errors.
                foreach ($Heading in $Doc.FindAll([System.Windows.Automation.TreeScope]::Descendants, $MarkerCondition)) {
                    $Result.markerElements++
                    if ($Heading.Current.IsOffscreen -or $Heading.Current.BoundingRectangle.IsEmpty -or $Heading.Current.BoundingRectangle.Width -le 0 -or $Heading.Current.BoundingRectangle.Height -le 0) { continue }
                    $MarkerVisible = $true; break
                }
                if ($MarkerVisible) { break }
            }
            if ($Mode -eq 'baseline') {
                if ($UrlMatched -or $MarkerVisible) { $Result.result = 'TARGET_ALREADY_OPEN'; break }
                continue
            }
            if ($MarkerVisible -and -not $UrlMatched -and $Result.browserInvocationUrl) {
                $UrlMatched = $true
                $Result.browserInvocationUrl = $true
                $Result.targetUrls++
            }
            if ($MarkerVisible -and $UrlMatched) {
                $Result.projectMarkerVisible = $true; $Result.browser = $Browsers[$BrowserId].ProcessName
                try { $Result.browserVersion = $Browsers[$BrowserId].MainModule.FileVersionInfo.ProductVersion } catch { $Result.browserVersion = $null }
                $Result.result = 'PASS'; break
            }
        }
        if ($Mode -eq 'baseline') {
            if ($Result.result -ne 'TARGET_ALREADY_OPEN') {
                # The port is reserved and the project marker is unique. Another
                # browser window with no UIA address bar is not our target.
                $Result.result = 'NO_VISIBLE_TARGET'
            }
            break
        }
        if ($Result.result -eq 'PASS') { break }
        Start-Sleep -Milliseconds 500
    } while ([DateTime]::UtcNow -lt $Deadline)
    if ($Result.result -eq 'BLOCKED' -and $null -eq $Result.reason) { $Result.reason = 'The test URL and visible project heading could not both be observed. Use -Manual; no automatic launch is certified.' }
    # On disposable CI VMs only, retain the launched browser window pixels
    # for troubleshooting. Do not capture private local browsing sessions.
    if ($Mode -eq 'observe' -and $env:GITHUB_ACTIONS -eq 'true' -and $null -ne $LastBrowserWindow) {
        try {
            Add-Type -AssemblyName System.Drawing
            $Rect = $LastBrowserWindow.Current.BoundingRectangle
            $Width = [Math]::Min(1920, [int]$Rect.Width)
            $Height = [Math]::Min(1080, [int]$Rect.Height)
            if ($Width -gt 100 -and $Height -gt 100) {
                $Bitmap = [System.Drawing.Bitmap]::new($Width, $Height)
                $Graphics = [System.Drawing.Graphics]::FromImage($Bitmap)
                try {
                    $Graphics.CopyFromScreen([System.Drawing.Point]::new([int]$Rect.X, [int]$Rect.Y), [System.Drawing.Point]::Empty, [System.Drawing.Size]::new($Width, $Height))
                    $Bitmap.Save([IO.Path]::ChangeExtension($Output, '.png'), [System.Drawing.Imaging.ImageFormat]::Png)
                } finally { $Graphics.Dispose(); $Bitmap.Dispose() }
            }
        } catch { } # Diagnostic capture must never affect the gate verdict.
    }
} catch {
    $Result.result = 'BLOCKED'; $Result.reason = 'UI Automation is unavailable or a provider could not be inspected. Use -Manual.'
}
[IO.File]::WriteAllText($Output, ($Result | ConvertTo-Json -Depth 5), [Text.UTF8Encoding]::new($false))
'@

    $Phase = 'fixture'
    Write-Utf8 (Join-Path $Fixture '.trellis/config.yaml') "project_name: $ProjectName`n"
    Write-Utf8 (Join-Path $Fixture '.trellis/tasks/auto-open/task.json') (@{ title = $TaskTitle; description = 'Disposable default-browser acceptance'; status = 'planning'; priority = 'P1' } | ConvertTo-Json)
    Write-Utf8 (Join-Path $Fixture '.trellis/tasks/auto-open/prd.md') "# Automatic browser acceptance`n$TaskTitle`n"
    Write-Utf8 (Join-Path $TestRoot 'project-fixture.mjs') @'
import assert from 'node:assert/strict'
import { pathToFileURL } from 'node:url'
const [installer, project] = process.argv.slice(2)
const { installExtension } = await import(pathToFileURL(installer).href)
const result = installExtension({ project, platforms: ['codex'] })
assert.equal(result.conflicts.length, 0)
assert.ok(result.created.includes('.trellis/scripts/airules-dashboard.mjs'))
console.log(JSON.stringify(result, null, 2))
'@
    & $Node (Join-Path $TestRoot 'project-fixture.mjs') $Installer $Fixture *> (Join-Path $TestRoot 'projection.log')
    if ($LASTEXITCODE -ne 0) { throw 'Managed fixture projection failed; see projection.log.' }
    $Launcher = Join-Path $Fixture '.trellis/scripts/airules-dashboard.mjs'
    $Result.launcherSha256 = (Get-FileHash -LiteralPath $Launcher -Algorithm SHA256).Hash
    if ($Result.launcherSha256 -ne (Get-FileHash -LiteralPath $Asset -Algorithm SHA256).Hash) { throw 'Projected launcher differs from the reviewed asset.' }
    $Reservation = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    $Reservation.Start()
    $Result.requestedPort = $Reservation.LocalEndpoint.Port
    $Phase = 'baseline'
    Write-Host 'Do not type or open any URL. The launcher must open the default browser; keep that page visible.'
    if ($Manual) {
        if (-not (Confirm-Manual "Before starting, confirm no browser window already displays http://localhost:$($Result.requestedPort). Do not type/open that URL yourself during this test." 'B')) { Block 'The manual baseline was not confirmed.' }
        $Result.baseline = @{ result = 'NO_TARGET_CONFIRMED_MANUALLY'; noSelfNavigation = $true }
    } else {
        $Result.baseline = Observe-Browser 'baseline' 10
        if ($Result.baseline.result -ne 'NO_VISIBLE_TARGET') { Block 'A clean browser baseline could not be observed; inspect baseline.uia.json or retry with -Manual.' }
    }

    $Phase = 'startup'
    $env:npm_config_cache = Join-Path $TestRoot 'npm-cache'
    $CacheChanged = $true
    $Reservation.Stop(); $Reservation = $null
    # Deliberately omit --no-open. The original projected launcher opens the browser.
    $Arguments = '"{0}" --port {1}' -f $Launcher, $Result.requestedPort
    $Server = Start-Process -FilePath $Node -ArgumentList $Arguments -WorkingDirectory $Fixture `
        -RedirectStandardOutput $Result.stdout -RedirectStandardError $Result.stderr -WindowStyle Hidden -PassThru
    $Tracked[$Server.Id] = @{ id = $Server.Id; startTicks = $Server.StartTime.ToUniversalTime().Ticks; depth = 0 }
    $Deadline = [DateTime]::UtcNow.AddSeconds($StartupSeconds)
    do {
        Track-ServerProcesses
        $Server.Refresh()
        if ($Server.HasExited) { throw "Launcher exited before readiness (exit $($Server.ExitCode)); see launcher logs." }
        $Match = [regex]::Match((Read-SharedLog $Result.stdout), 'Trellis Dashboard: .* -> (http://localhost:(\d+))')
        if ($Match.Success) { $Result.actualUrl = $Match.Groups[1].Value; break }
        if ([DateTime]::UtcNow -ge $Deadline) { throw "Launcher did not become ready within $StartupSeconds seconds; see launcher logs." }
        Start-Sleep -Milliseconds 250
    } while ($true)
    if ([int]$Match.Groups[2].Value -ne $Result.requestedPort) { Block 'The port changed after reservation. Rerun so the before/after browser observations cover the actual port.' }
    $Config = Invoke-RestMethod "$($Result.actualUrl)/api/config" -TimeoutSec 10
    $Task = (Invoke-RestMethod "$($Result.actualUrl)/api/tasks/auto-open" -TimeoutSec 10).task
    if ($Config.project.root -ne $Fixture -or $Task.title -cne $TaskTitle) { throw 'The actual URL does not serve this disposable fixture.' }
    $Result.fixtureApiVerified = $true

    $Phase = 'browser-observation'
    if ($Manual) {
        $Question = "Confirm ALL: the browser appeared automatically (you did not open/type the URL); its address is $($Result.actualUrl); the project heading '$ProjectName' is visible inside the page. Only observe; do not navigate the browser yourself."
        if (-not (Confirm-Manual $Question 'P')) { throw 'Human observer reported missing automatic launch, wrong URL, or missing rendered project heading.' }
        $Result.observation = @{ result = 'PASS_MANUAL'; appearedAutomatically = $true; actualUrlConfirmed = $Result.actualUrl; projectMarkerVisible = $true; noSelfNavigation = $true }
        $Result.result = 'PASS_MANUAL'
    } else {
        $Result.observation = Observe-Browser 'observe' $ObserveSeconds
        if ($Result.observation.result -ne 'PASS') { Block $Result.observation.reason }
        $Result.result = 'PASS'
    }
} catch {
    $Message = $_.Exception.Message
    $Result.result = $(if ($Message.StartsWith('BLOCKED:')) { 'BLOCKED' } else { 'FAIL' })
    $Result.failure = @{ phase = $Phase; message = $Message }
} finally {
    $CleanupErrors = [Collections.Generic.List[string]]::new()
    $Stopped = [Collections.Generic.List[int]]::new()
    if ($null -ne $Reservation) { $Reservation.Stop() }
    if ($null -ne $Observer) {
        try { $Observer.Refresh(); if (-not $Observer.HasExited) { $Observer.Kill(); $Observer.WaitForExit(5000) | Out-Null } }
        catch { $CleanupErrors.Add('Could not stop the UIA observer.') }
    }
    if ($null -ne $Server) {
        try { Track-ServerProcesses } catch { $CleanupErrors.Add('Could not refresh the owned service process list.') }
        foreach ($Owned in @($Tracked.Values | Sort-Object depth -Descending)) {
            $Process = Get-Process -Id $Owned.id -ErrorAction SilentlyContinue
            if ($null -eq $Process) { continue }
            try {
                if ($Process.StartTime.ToUniversalTime().Ticks -ne $Owned.startTicks) { continue }
                $Process.Kill() # Individual owned node/shell only, never a browser or /T tree kill.
                if (-not $Process.WaitForExit(5000)) { throw 'Owned process did not exit.' }
                $Stopped.Add($Owned.id)
            } catch { $CleanupErrors.Add("Could not stop owned service PID $($Owned.id).") }
        }
    }
    if ($CacheChanged) { $env:npm_config_cache = $OldCache }
    $Result.cleanup = @{ forceful = ($null -ne $Server); isCtrlCEvidence = $false; stoppedServicePids = $Stopped.ToArray(); errors = $CleanupErrors.ToArray(); browserProcessesTerminated = $false }
    if ($CleanupErrors.Count -gt 0 -and $Result.result -in @('PASS', 'PASS_MANUAL')) {
        $Result.result = 'FAIL'; $Result.failure = @{ phase = 'cleanup'; message = 'Browser acceptance succeeded, but owned service cleanup failed.' }
    }
    $Result.finishedAt = [DateTime]::UtcNow.ToString('o')
    $Json = $Result | ConvertTo-Json -Depth 8
    Write-Utf8 (Join-Path $TestRoot 'result.json') $Json
    Write-Host "Acceptance evidence: $TestRoot"
    Write-Output $Json
}
if ($Result.result -in @('PASS', 'PASS_MANUAL')) { exit 0 }
if ($Result.result -eq 'BLOCKED') { exit 2 }
exit 1

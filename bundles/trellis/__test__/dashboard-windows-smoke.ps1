# Requires native Windows and PowerShell 7.3+. This is a real-package/API smoke test.
# It uses taskkill for cleanup; Ctrl+C/browser UI acceptance remains a separate manual gate.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$RepoRoot,
    [ValidateRange(1024, 65515)][int]$Port = 3780,
    [ValidateRange(30, 600)][int]$StartupSeconds = 120
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (-not $IsWindows -or $PSVersionTable.PSVersion -lt [version]'7.3') {
    throw 'Run in native Windows PowerShell 7.3+, not WSL or Git Bash.'
}
$RepoRoot = (Resolve-Path -LiteralPath $RepoRoot).Path
$Node = (Get-Command node.exe -ErrorAction Stop).Source
Get-Command npm.cmd -ErrorAction Stop | Out-Null
$Installer = Join-Path $RepoRoot 'bundles/trellis/skills/init-project/scripts/install-extension.mjs'
$Asset = Join-Path $RepoRoot 'bundles/trellis/skills/init-project/assets/project-extension/runtime/airules-dashboard.mjs'
if (-not (Test-Path -LiteralPath $Asset -PathType Leaf)) { throw 'Synchronize PR #19 first; launcher asset is absent.' }
if (-not ([IO.File]::ReadAllText($Asset).Contains('@terranc/trellis-dashboard@0.1.5'))) { throw 'Review the changed package pin before using this acceptance fixture.' }
$TestRoot = Join-Path ([IO.Path]::GetTempPath()) ('AIRules 中文 dashboard ' + [guid]::NewGuid().ToString('N'))
$Fixture = Join-Path $TestRoot 'project with spaces 中文'
$Utf8 = [Text.UTF8Encoding]::new($false)
$Processes = [Collections.Generic.List[System.Diagnostics.Process]]::new()
$OldCache = $env:npm_config_cache
$OldIgnoreScripts = $env:npm_config_ignore_scripts
$Started = $false
$Passed = $false
function Write-Utf8([string]$Path, [string]$Text) {
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($Path)) | Out-Null
    [IO.File]::WriteAllText($Path, $Text, $Utf8)
}
function Read-SharedLog([string]$Path) {
    # Start-Process keeps the redirected log open for writing on Windows.
    $Stream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
    try {
        $Reader = [IO.StreamReader]::new($Stream, $Utf8, $true)
        try { return $Reader.ReadToEnd() }
        finally { $Reader.Dispose() }
    }
    finally { $Stream.Dispose() }
}
function Assert-That([bool]$Condition, [string]$Message) { if (-not $Condition) { throw $Message } }
function Listening-Ports {
    , @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in @($Port, ($Port + 1)) })
}
function Tree-Hashes {
    @(Get-ChildItem -LiteralPath $Fixture -File -Recurse -Force |
        Sort-Object FullName | ForEach-Object { $_.FullName + ':' + (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash }) -join "`n"
}
function Start-Dashboard([string]$Name) {
    $Out = Join-Path $TestRoot "$Name.stdout.log"
    $Err = Join-Path $TestRoot "$Name.stderr.log"
    $Launcher = Join-Path $Fixture '.trellis/scripts/airules-dashboard.mjs'
    # Windows paths cannot contain a double quote. The path is quoted, not shell-evaluated.
    $Arguments = '"{0}" --port {1} --no-open' -f $Launcher, $Port
    $Process = Start-Process -FilePath $Node -ArgumentList $Arguments -WorkingDirectory $Fixture `
        -RedirectStandardOutput $Out -RedirectStandardError $Err -PassThru -WindowStyle Hidden
    $Processes.Add($Process)
    $Deadline = [DateTime]::UtcNow.AddSeconds($StartupSeconds)
    while ([DateTime]::UtcNow -lt $Deadline) {
        $Process.Refresh()
        if ($Process.HasExited) { throw "Launcher exited early: $($Process.ExitCode). Logs: $Out ; $Err" }
        if (Test-Path -LiteralPath $Out) {
            $Log = Read-SharedLog $Out
            $Match = [regex]::Match($Log, 'Trellis Dashboard: .* -> http://localhost:(\d+)')
            if ($Match.Success) { return [int]$Match.Groups[1].Value }
        }
        Start-Sleep -Milliseconds 250
    }
    throw "Startup did not complete within $StartupSeconds seconds. Logs: $Out ; $Err"
}
try {
    Assert-That ((Listening-Ports).Count -eq 0) "Ports $Port and $($Port + 1) must be unused before acceptance."
    Write-Utf8 (Join-Path $Fixture '.trellis/config.yaml') "project_name: AIRules-Windows-native-acceptance`n"
    Write-Utf8 (Join-Path $Fixture '.trellis/tasks/acceptance/task.json') '{"title":"Windows 中文 task","description":"native fixture","status":"planning","priority":"P1"}'
    Write-Utf8 (Join-Path $Fixture '.trellis/tasks/acceptance/prd.md') "# Acceptance PRD`nPRD_MARKER_20261128`n"
    Write-Utf8 (Join-Path $Fixture '.trellis/spec/frontend/acceptance.md') "# Acceptance spec`nSPEC_MARKER_20261128`n"
    Write-Utf8 (Join-Path $Fixture '.trellis/workspace/acceptance/journal-1.md') "## Session 1: Native acceptance`nJOURNAL_MARKER_20261128`n"
    $Projector = @'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { pathToFileURL } from 'node:url'
const [installer, project] = process.argv.slice(2)
const { installExtension } = await import(pathToFileURL(installer).href)
const first = installExtension({ project, platforms: ['codex'] })
assert.equal(first.conflicts.length, 0)
assert.ok(first.created.includes('.trellis/scripts/airules-dashboard.mjs'))
const second = installExtension({ project, platforms: ['codex'] })
assert.equal(second.created.length, 0)
assert.equal(second.updated.length, 0)
assert.equal(second.conflicts.length, 0)
const owned = path.join(path.dirname(project), 'project owned 中文')
const ownedLauncher = path.join(owned, '.trellis/scripts/airules-dashboard.mjs')
fs.mkdirSync(path.dirname(ownedLauncher), { recursive: true })
fs.writeFileSync(ownedLauncher, '// project-owned\n')
const conflict = installExtension({ project: owned, platforms: ['codex'] })
assert.ok(conflict.conflicts.includes('.trellis/scripts/airules-dashboard.mjs'))
assert.equal(fs.readFileSync(ownedLauncher, 'utf8'), '// project-owned\n')
console.log(JSON.stringify({ first, second, ownedConflict: conflict.conflicts }, null, 2))
'@
    $ProjectorPath = Join-Path $TestRoot 'project-fixture.mjs'
    Write-Utf8 $ProjectorPath $Projector
    & $Node $ProjectorPath $Installer $Fixture | Tee-Object -FilePath (Join-Path $TestRoot 'projection.json')
    if ($LASTEXITCODE -ne 0) { throw 'Managed asset projection or preservation failed.' }
    $Launcher = Join-Path $Fixture '.trellis/scripts/airules-dashboard.mjs'
    Assert-That ((Get-FileHash -LiteralPath $Asset).Hash -eq (Get-FileHash -LiteralPath $Launcher).Hash) 'Projected launcher differs from reviewed asset.'
    # A private npm cache makes this a real cold-install run and leaves the user cache unchanged.
    $env:npm_config_cache = Join-Path $TestRoot 'npm-cache'
    $env:npm_config_ignore_scripts = 'true'
    $Before = Tree-Hashes
    $Started = $true
    $FirstPort = Start-Dashboard 'first'
    Assert-That ($FirstPort -eq $Port) 'Unexpected first listening port.'
    $Base = "http://127.0.0.1:$FirstPort"
    $Page = Invoke-WebRequest "$Base/" -TimeoutSec 10
    Assert-That ($Page.StatusCode -eq 200 -and $Page.Content.Contains('<title>Trellis Dashboard</title>')) 'Dashboard HTML missing.'
    $Config = Invoke-RestMethod "$Base/api/config" -TimeoutSec 10
    Assert-That ($Config.project.root -eq $Fixture -and $Config.counts.tasks -eq 1 -and $Config.counts.specDocs -eq 1) 'Server loaded the wrong project or fixture counts.'
    $Tasks = (Invoke-RestMethod "$Base/api/tasks" -TimeoutSec 10).tasks
    Assert-That (@($Tasks).Count -eq 1 -and $Tasks[0].id -eq 'acceptance') 'Task list mismatch.'
    $Task = (Invoke-RestMethod "$Base/api/tasks/acceptance" -TimeoutSec 10).task
    Assert-That ($Task.title -eq 'Windows 中文 task' -and $Task.status -eq 'planning') 'Task data/UTF-8 mismatch.'
    Assert-That (@($Task.docs | Where-Object { $_.kind -eq 'prd' -and $_.markdown.Contains('PRD_MARKER_20261128') }).Count -eq 1) 'PRD content mismatch.'
    $Spec = (Invoke-RestMethod "$Base/api/specs/doc/frontend/acceptance.md" -TimeoutSec 10).doc
    Assert-That ($Spec.markdown.Contains('SPEC_MARKER_20261128')) 'Spec content mismatch.'
    $Workspace = Invoke-RestMethod "$Base/api/workspace/acceptance" -TimeoutSec 10
    Assert-That (@($Workspace.sessions | Where-Object { $_.markdown.Contains('JOURNAL_MARKER_20261128') }).Count -eq 1) 'Workspace journal mismatch.'
    Assert-That ((Tree-Hashes) -ceq $Before) 'Viewing the dashboard changed project files.'
    Write-Utf8 (Join-Path $Fixture '.trellis/tasks/acceptance/task.json') '{"title":"Windows 中文 task","description":"native fixture","status":"review","priority":"P1"}'
    $Updated = (Invoke-RestMethod "$Base/api/tasks/acceptance" -TimeoutSec 10).task
    Assert-That ($Updated.status -eq 'review') 'External task status change is not visible on the next read.'
    $SecondPort = Start-Dashboard 'fallback'
    Assert-That ($SecondPort -eq ($Port + 1)) 'Occupied-port fallback failed.'
    $SecondConfig = Invoke-RestMethod "http://127.0.0.1:$SecondPort/api/config" -TimeoutSec 10
    Assert-That ($SecondConfig.project.root -eq $Fixture) 'Fallback server loaded the wrong project.'
    $Listeners = Listening-Ports
    Assert-That (@($Listeners | Where-Object { $_.LocalAddress -ne '127.0.0.1' }).Count -eq 0) 'Dashboard listens beyond IPv4 loopback.'
    Assert-That (@($Listeners | Select-Object -ExpandProperty LocalPort -Unique).Count -eq 2) 'Expected both dashboard listeners.'
    $Listeners | Select-Object LocalAddress, LocalPort, OwningProcess | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $TestRoot 'listeners.json')
    $Passed = $true
}
catch {
    # Include actual child output in CI logs; preserve the original failure.
    $Failure = $_
    try {
        if (Test-Path -LiteralPath $TestRoot) {
            foreach ($LogFile in Get-ChildItem -LiteralPath $TestRoot -Filter '*.log' -File) {
                Write-Host "--- $($LogFile.Name) ---"
                Write-Host (Read-SharedLog $LogFile.FullName)
            }
        }
    }
    catch { Write-Host "Could not collect child logs: $($_.Exception.Message)" }
    throw $Failure
}
finally {
    # Test cleanup is deliberately forceful. It is not evidence for Ctrl+C behavior.
    foreach ($Process in $Processes) {
        $Process.Refresh()
        if (-not $Process.HasExited) { & taskkill.exe /PID $Process.Id /T /F | Out-Null }
    }
    $env:npm_config_cache = $OldCache
    $env:npm_config_ignore_scripts = $OldIgnoreScripts
    if ($Started) {
        $CleanupDeadline = [DateTime]::UtcNow.AddSeconds(10)
        while ((Listening-Ports).Count -gt 0 -and [DateTime]::UtcNow -lt $CleanupDeadline) { Start-Sleep -Milliseconds 200 }
        Assert-That ((Listening-Ports).Count -eq 0) 'A dashboard listener remained after test cleanup.'
    }
    Write-Host "Acceptance evidence and disposable fixture: $TestRoot"
}
if ($Passed) {
    $Result = [ordered]@{
        result = 'PASS'; platform = 'native Windows'; node = (& $Node --version)
        launcherSha256 = (Get-FileHash -LiteralPath $Launcher -Algorithm SHA256).Hash
        fixture = $Fixture; package = '@terranc/trellis-dashboard@0.1.5'; ports = @($Port, ($Port + 1))
        remainingManualGates = @('Browser rendering and navigation', 'Automatic browser launch', 'Ctrl+C exits every child and releases the port')
    } | ConvertTo-Json -Depth 3
    Write-Utf8 (Join-Path $TestRoot 'result.json') $Result
    Write-Output $Result
}

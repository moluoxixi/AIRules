#!/usr/bin/env node
// Real DOM/browser acceptance. This test does not attest default-browser opening
// or native Windows Ctrl+C; its process cleanup is deliberately a separate step.
import assert from 'node:assert/strict'
import { spawn, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import { createRequire } from 'node:module'
import net from 'node:net'
import os from 'node:os'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { installExtension } from '../skills/init-project/scripts/install-extension.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))
const repo = path.resolve(here, '../../..')
const packagePin = '@terranc/trellis-dashboard@0.1.5'
const { values } = parseArgs({
  options: {
    'output': { type: 'string' },
    'port': { type: 'string', default: '3784' },
    'startup-seconds': { type: 'string', default: '120' },
    'tools-directory': { type: 'string' },
    'browser-executable': { type: 'string' },
    'browser-arg': { type: 'string', multiple: true },
    'channel': { type: 'string' },
    'headed': { type: 'boolean', default: false },
    'help': { type: 'boolean' },
  },
})
if (values.help) {
  console.log('Usage: node dashboard-browser-acceptance.mjs --output <directory> [--tools-directory <installed-tools-directory>] [--port 3784] [--startup-seconds 120] [--channel msedge | --browser-executable <path>] [--browser-arg=<argument>] [--headed]')
  process.exit(0)
}
if (!values.output)
  throw new Error('--output is required; use a new directory for each acceptance run')
const output = path.resolve(values.output)
fs.mkdirSync(path.dirname(output), { recursive: true })
// Atomically reserve a completely new directory; never mix or overwrite evidence.
fs.mkdirSync(output)

const result = {
  schemaVersion: 1,
  gate: 'browser-rendering-and-navigation',
  result: 'FAIL',
  startedAt: new Date().toISOString(),
  platform: process.platform,
  nativeWindows: process.platform === 'win32',
  node: process.version,
  package: packagePin,
  testSha256: sha(fileURLToPath(import.meta.url)),
  sourceRevision: spawnSync('git', ['rev-parse', 'HEAD'], { cwd: repo, encoding: 'utf8' }).stdout?.trim() || null,
  checks: [],
  consoleErrors: [],
  pageErrors: [],
  failedRequests: [],
  httpErrors: [],
  mutations: [],
  screenshots: [],
  separateGates: ['Automatic default browser launch', 'Native Windows Ctrl+C child exit and port release'],
  cleanup: { purpose: 'Test cleanup only; not evidence for Ctrl+C', attempted: false },
}
let browser
let context
let page
let server
let stage = 'setup'
let stdout = ''
let stderr = ''
let spawnError
let fixture
const observers = []

function observe(event, listener) {
  page.on(event, listener)
  observers.push([event, listener])
}
function finishObservation(reason) {
  if (result.observationFinishedAt)
    return
  for (const [event, listener] of observers)
    page.off(event, listener)
  observers.length = 0
  result.observationFinishedAt = new Date().toISOString()
  result.observationBoundary = reason
}

function write(name, data) {
  fs.writeFileSync(path.join(output, name), typeof data === 'string' ? data : `${JSON.stringify(data, null, 2)}\n`)
}
function projectFile(relative, content) {
  const target = path.join(fixture, relative)
  fs.mkdirSync(path.dirname(target), { recursive: true })
  fs.writeFileSync(target, content)
  return target
}
function sha(file) {
  return createHash('sha256').update(fs.readFileSync(file)).digest('hex')
}
function treeHashes(root, relative = '') {
  return fs.readdirSync(path.join(root, relative), { withFileTypes: true })
    .sort((a, b) => a.name.localeCompare(b.name))
    .flatMap((entry) => {
      const child = path.join(relative, entry.name)
      assert(!entry.isSymbolicLink(), `Unexpected symlink in disposable fixture: ${child}`)
      return entry.isDirectory() ? treeHashes(root, child) : [{ path: child.split(path.sep).join('/'), sha256: sha(path.join(root, child)) }]
    })
}
const delay = ms => new Promise(resolve => setTimeout(resolve, ms))
async function check(name, body) {
  stage = name
  const started = Date.now()
  try {
    await body()
    result.checks.push({ name, result: 'PASS', durationMs: Date.now() - started })
  }
  catch (error) {
    result.checks.push({ name, result: 'FAIL', error: String(error), durationMs: Date.now() - started })
    throw error
  }
}
async function visible(locator) {
  await locator.waitFor({ state: 'visible', timeout: 15000 })
}
async function screenshot(name) {
  await page.screenshot({ path: path.join(output, name), fullPage: true })
  result.screenshots.push(name)
}
async function ensureFreePort(port) {
  await new Promise((resolve, reject) => {
    const probe = net.createServer()
    probe.once('error', reject)
    probe.listen(port, '127.0.0.1', () => probe.close(resolve))
  })
}
async function confirmCleanupPort() {
  const port = result.servedPort ?? result.requestedPort
  const deadline = Date.now() + 5000
  while (true) {
    try {
      await ensureFreePort(port)
      result.cleanup.portAvailable = true
      return
    }
    catch (error) {
      if (error.code !== 'EADDRINUSE' || Date.now() >= deadline) {
        result.cleanup.portAvailable = false
        throw new Error(`Port ${port} is still unavailable after cleanup; inspect remaining processes manually. ${error.message}`)
      }
      await delay(100)
    }
  }
}

async function cleanupServer() {
  if (!server?.pid)
    return
  result.cleanup.attempted = true
  result.cleanup.method = process.platform === 'win32' ? 'taskkill /T /F' : 'isolated process-group SIGTERM, then SIGKILL if needed'
  try {
    if (process.platform === 'win32') {
      // Let pending exit notifications settle before considering a PID-based
      // command. A root that has exited no longer proves ownership of its PID.
      await delay(0)
      const rootStillTracked = server.exitCode === null && server.signalCode === null
      result.cleanup.rootBeforeCleanup = { alive: rootStillTracked, exitCode: server.exitCode, signal: server.signalCode }
      if (rootStillTracked) {
        const cleanup = spawnSync('taskkill.exe', ['/PID', String(server.pid), '/T', '/F'], { encoding: 'utf8', timeout: 15000 })
        result.cleanup.commandStatus = cleanup.status
        result.cleanup.commandOutput = `${cleanup.stdout ?? ''}${cleanup.stderr ?? ''}`
        if (cleanup.error)
          throw cleanup.error
        assert.equal(cleanup.status, 0, 'Windows test cleanup failed; inspect launcher processes')
      }
      else {
        result.cleanup.method = 'Root already exited; do not kill its former PID'
        result.cleanup.lostRootTracking = true
      }
    }
    else {
      try {
        process.kill(-server.pid, 'SIGTERM')
      }
      catch (error) {
        if (error.code !== 'ESRCH')
          throw error
      }
      const deadline = Date.now() + 5000
      while (server.exitCode === null && server.signalCode === null && Date.now() < deadline)
        await delay(100)
      try {
        process.kill(-server.pid, 0)
        process.kill(-server.pid, 'SIGKILL')
        result.cleanup.escalated = true
      }
      catch (error) {
        if (error.code !== 'ESRCH')
          throw error
      }
    }
    await confirmCleanupPort()
  }
  catch (error) {
    result.cleanup.error = String(error)
    result.result = 'FAIL'
  }
}

async function main() {
  try {
    const port = Number(values.port)
    const startupSeconds = Number(values['startup-seconds'])
    assert(Number.isInteger(port) && port >= 1024 && port <= 65515, '--port must be 1024..65515')
    assert(Number.isFinite(startupSeconds) && startupSeconds >= 10 && startupSeconds <= 600, '--startup-seconds must be 10..600')
    assert(!(values.channel && values['browser-executable']), 'Choose --channel or --browser-executable, not both')
    await ensureFreePort(port)
    result.requestedPort = port
    fixture = fs.mkdtempSync(path.join(os.tmpdir(), 'AIRules browser 中文 '))
    fixture = path.join(fixture, 'project with spaces 中文')
    result.fixture = fixture
    const title = 'Windows 中文 task'
    const projectName = 'AIRules browser 中文 acceptance'
    const task = { title, description: 'Real browser acceptance fixture', status: 'planning', priority: 'P1' }
    projectFile('.trellis/config.yaml', `project_name: ${projectName}\n`)
    const taskPath = projectFile('.trellis/tasks/acceptance/task.json', `${JSON.stringify(task)}\n`)
    projectFile('.trellis/tasks/acceptance/prd.md', '# Acceptance PRD 中文\n\nPRD_MARKER_BROWSER\n\n- [x] Rendered checklist\n')
    projectFile('.trellis/spec/frontend/acceptance.md', '# Acceptance spec 中文\n\nSPEC_MARKER_BROWSER\n\n## Navigation heading\n\nRendered specification.\n')
    projectFile('.trellis/workspace/acceptance/journal-1.md', '## Session 1: Browser acceptance 中文\n\n**Date**: 2026-12-01\n\nJOURNAL_MARKER_BROWSER\n')
    const projection = installExtension({ project: fixture, platforms: ['codex'] })
    write('projection.json', projection)
    assert.equal(projection.conflicts.length, 0)
    const launcher = path.join(fixture, '.trellis/scripts/airules-dashboard.mjs')
    const asset = path.join(here, '../skills/init-project/assets/project-extension/runtime/airules-dashboard.mjs')
    assert(fs.readFileSync(asset, 'utf8').includes(packagePin), 'Review package/DOM changes before updating this pinned test')
    assert.equal(sha(launcher), sha(asset), 'Projected launcher must match reviewed asset')
    result.launcherSha256 = sha(launcher)
    const before = treeHashes(fixture)
    write('fixture-before.json', before)

    stage = 'browser-dependency'
    let playwright
    if (values['tools-directory']) {
      const toolsDirectory = path.resolve(values['tools-directory'])
      const manifest = path.join(toolsDirectory, 'package.json')
      assert(fs.statSync(manifest).isFile(), 'The tools directory must contain its package.json')
      const toolsRequire = createRequire(manifest)
      // An absolute module path prevents Node from silently using an ancestor
      // or global Playwright when this explicitly requested installation is absent.
      const modulePath = path.join(toolsDirectory, 'node_modules/playwright')
      playwright = toolsRequire(modulePath)
      result.playwright = toolsRequire(path.join(modulePath, 'package.json')).version
      result.toolsDirectory = toolsDirectory
    }
    else {
      const environmentRequire = createRequire(import.meta.url)
      playwright = environmentRequire('playwright')
      result.playwright = environmentRequire('playwright/package.json').version
    }
    stage = 'browser-launch'
    browser = await playwright.chromium.launch({
      headless: !values.headed,
      executablePath: values['browser-executable'],
      channel: values.channel,
      args: values['browser-arg'] ?? [],
    })
    result.browser = { name: 'Chromium', version: browser.version(), channel: values.channel ?? null, executable: values['browser-executable'] ?? null, headed: values.headed }
    context = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: 'en-US' })
    await context.tracing.start({ screenshots: true, snapshots: true, sources: true })
    page = await context.newPage()
    page.setDefaultTimeout(15000)

    await check('real-package-startup', async () => {
    // The package cache may be supplied by the caller. Nothing is installed in
    // the fixture, and the real launcher still chooses its pinned npm package.
      server = spawn(process.execPath, [launcher, '--port', String(port), '--no-open'], {
        cwd: fixture,
        env: { ...process.env, npm_config_ignore_scripts: 'true' },
        detached: process.platform !== 'win32',
        stdio: ['ignore', 'pipe', 'pipe'],
      })
      result.launcherPid = server.pid
      server.on('error', (error) => {
        spawnError = error
      })
      server.stdout.on('data', (data) => {
        stdout += data.toString()
        write('launcher.stdout.log', stdout)
      })
      server.stderr.on('data', (data) => {
        stderr += data.toString()
        write('launcher.stderr.log', stderr)
      })
      const deadline = Date.now() + startupSeconds * 1000
      let match
      while (Date.now() < deadline) {
        if (spawnError)
          throw spawnError
        assert(server.exitCode === null && server.signalCode === null, `Launcher exited before ready: ${server.exitCode}; ${stderr}`)
        match = stdout.match(/Trellis Dashboard: .* -> http:\/\/localhost:(\d+)/u)
        if (match)
          break
        await delay(100)
      }
      assert(match, `No ready message within ${startupSeconds}s; see launcher logs`)
      result.servedPort = Number(match[1])
      assert.equal(result.servedPort, port, 'An occupied-port race occurred; rerun in an unused port')
      result.url = `http://127.0.0.1:${result.servedPort}`
      const config = await fetch(`${result.url}/api/config`, { signal: AbortSignal.timeout(10000) }).then(response => response.json())
      assert.equal(config.project.root, fixture, 'Browser test must talk to its own disposable fixture')
      write('server-config.json', config)
    })

    observe('console', (message) => {
      if (message.type() === 'error')
        result.consoleErrors.push({ text: message.text(), location: message.location() })
    })
    observe('pageerror', error => result.pageErrors.push(String(error)))
    observe('requestfailed', (request) => {
      if (request.url().startsWith(`${result.url}/`))
        result.failedRequests.push({ url: request.url(), error: request.failure()?.errorText })
    })
    observe('response', (response) => {
      if (response.url().startsWith(`${result.url}/`) && response.status() >= 400)
        result.httpErrors.push({ url: response.url(), status: response.status() })
    })
    observe('request', (request) => {
      if (request.url().startsWith(`${result.url}/`) && !['GET', 'HEAD', 'OPTIONS'].includes(request.method()))
        result.mutations.push({ url: request.url(), method: request.method() })
    })

    const nav = () => page.getByRole('navigation', { name: 'Trellis Dashboard', exact: true })
    await check('rendered-page-and-spec', async () => {
      await page.goto(result.url, { waitUntil: 'networkidle' })
      assert.equal(await page.title(), 'Trellis Dashboard')
      await visible(page.getByRole('heading', { name: projectName, exact: true }))
      await visible(page.getByText('SPEC_MARKER_BROWSER', { exact: true }))
      assert(await page.evaluate(() => document.styleSheets.length > 0), 'No stylesheet was loaded')
      const box = await page.locator('.app-shell').boundingBox()
      assert(box && box.width > 600 && box.height > 300, 'Dashboard content is missing/collapsed')
      await screenshot('01-spec.png')
    })
    await check('task-click-and-prd-rendering', async () => {
      await nav().getByRole('button', { name: 'Tasks', exact: true }).click()
      await page.getByRole('button', { name: `Open task details: ${title}`, exact: true }).click()
      const dialog = page.getByRole('dialog', { name: 'Task details', exact: true })
      await visible(dialog)
      await visible(dialog.getByText('PRD_MARKER_BROWSER', { exact: true }))
      await visible(dialog.getByRole('heading', { name: 'Acceptance PRD 中文', exact: true }))
      assert.equal(new URL(page.url()).pathname, '/tasks/acceptance')
      await screenshot('02-task-prd.png')
      await dialog.getByRole('button', { name: 'Close task details', exact: true }).click()
      await dialog.waitFor({ state: 'hidden' })
    })
    await check('spec-navigation-and-search', async () => {
      await nav().getByRole('button', { name: 'Docs', exact: true }).click()
      await page.getByRole('navigation', { name: 'Spec documents', exact: true }).getByRole('button', { name: /Acceptance spec 中文/u }).click()
      await visible(page.getByText('SPEC_MARKER_BROWSER', { exact: true }))
      await page.getByPlaceholder('Search spec docs').fill('SPEC_MARKER_BROWSER')
      await page.locator('.search-results').getByRole('button', { name: /Acceptance spec 中文/u }).click()
      await visible(page.getByRole('heading', { name: 'Navigation heading', exact: true }))
      await screenshot('03-spec-search.png')
    })
    await check('workspace-navigation-and-history', async () => {
      await nav().getByRole('button', { name: 'Workspace', exact: true }).click()
      await page.locator('.workspace-developer-list').getByRole('button', { name: /^acceptance/u }).click()
      await page.locator('.workspace-session-list').getByRole('button', { name: /Browser acceptance 中文/u }).click()
      await visible(page.getByText('JOURNAL_MARKER_BROWSER', { exact: true }))
      const workspaceUrl = page.url()
      assert.equal(new URL(workspaceUrl).pathname, '/workspace/acceptance/1')
      await screenshot('04-workspace.png')
      await nav().getByRole('button', { name: 'Tasks', exact: true }).click()
      await visible(page.getByRole('button', { name: `Open task details: ${title}`, exact: true }))
      await page.goBack()
      await visible(page.getByText('JOURNAL_MARKER_BROWSER', { exact: true }))
      assert.equal(page.url(), workspaceUrl)
      await page.goForward()
      await visible(page.getByRole('button', { name: `Open task details: ${title}`, exact: true }))
    })
    await check('viewing-does-not-change-project-files', async () => {
      const after = treeHashes(fixture)
      write('fixture-after-navigation.json', after)
      assert.deepEqual(after, before, 'Browser navigation changed project files')
    })
    await check('external-status-update-and-deep-reload', async () => {
    // This is the test's sole deliberate fixture mutation; verify against a new
    // baseline so it cannot hide any writes performed by dashboard navigation.
      fs.writeFileSync(taskPath, `${JSON.stringify({ ...task, status: 'review' })}\n`)
      const expected = treeHashes(fixture)
      await page.reload({ waitUntil: 'networkidle' })
      const reviewGroup = page.locator('.task-group').filter({ has: page.getByRole('heading', { name: 'Review', exact: true }) })
      await visible(reviewGroup.getByRole('button', { name: `Open task details: ${title}`, exact: true }))
      await reviewGroup.getByRole('button', { name: `Open task details: ${title}`, exact: true }).click()
      await page.reload({ waitUntil: 'networkidle' })
      const dialog = page.getByRole('dialog', { name: 'Task details', exact: true })
      await visible(dialog.getByText('Review', { exact: true }))
      await visible(dialog.getByText('PRD_MARKER_BROWSER', { exact: true }))
      assert.equal(new URL(page.url()).pathname, '/tasks/acceptance')
      await screenshot('05-updated-task-deep-link.png')
      const after = treeHashes(fixture)
      write('fixture-after-update.json', after)
      assert.deepEqual(after, expected, 'Reload changed project files beyond the deliberate task update')
    })
    await check('no-browser-or-network-errors', async () => {
      // End the observation only after the final navigation has settled. Normal
      // browser teardown may abort requests; it is outside this business gate.
      await page.waitForLoadState('networkidle')
      finishObservation('Final navigation reached networkidle; collection ended before teardown')
      assert.deepEqual(result.pageErrors, [], 'Uncaught browser JavaScript errors')
      assert.deepEqual(result.consoleErrors, [], 'Browser console errors')
      assert.deepEqual(result.failedRequests, [], 'Failed same-origin network requests')
      assert.deepEqual(result.httpErrors, [], 'Same-origin HTTP errors')
      assert.deepEqual(result.mutations, [], 'The read-only flow issued a mutating HTTP request')
    })
    result.result = 'PASS'
  }
  catch (error) {
    result.result = ['browser-dependency', 'browser-launch'].includes(stage) ? 'BLOCKED' : 'FAIL'
    result.failedStage = stage
    result.error = error.stack ?? String(error)
    if (page) {
      try {
        await screenshot('failure.png')
      }
      catch { /* A crashed browser cannot provide a screenshot. */ }
    }
  }
  finally {
    finishObservation('Test stopped before the normal observation boundary')
    try {
      if (context)
        await context.tracing.stop({ path: path.join(output, 'trace.zip') })
    }
    catch (error) {
      result.traceError = String(error)
    }
    try {
      await browser?.close()
    }
    catch (error) {
      result.browserCloseError = String(error)
      result.result = 'FAIL'
    }
    await cleanupServer()
    result.finishedAt = new Date().toISOString()
    write('launcher.stdout.log', stdout)
    write('launcher.stderr.log', stderr)
    write('result.json', result)
    console.log(JSON.stringify({ result: result.result, platform: result.platform, checks: result.checks, output }, null, 2))
    process.exitCode = result.result === 'PASS' ? 0 : result.result === 'BLOCKED' ? 2 : 1
  }
}

main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})

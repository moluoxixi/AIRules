import { execFile, execFileSync, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { appendFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'
import { expect, it } from 'vitest'
import { parse, stringify } from 'yaml'
import { ensureGlobalSkillLink, ensureInstallRoot, getDefaultInstallPaths, projectHostById } from '../../../scripts/lib/install.js'
import { resolveRoleInheritance } from '../../../scripts/lib/roles.js'
import { resolveToolPaths } from '../../../scripts/lib/tool.js'
import { rebuildVendorAssets } from '../../../scripts/lib/vendor-staging.js'
import { loadVendorManifest } from '../../../scripts/lib/vendors.js'
import { verifyGlobalAgentSkills, verifyHost, verifyInstalledRole } from '../../../scripts/lib/verify.js'

const bundle = 'lite-workflow'
const flowSkill = 'requirement-flow'
const checks = ['backend-review', 'frontend-review', 'ui-review']
const skills = ['lite-workflow', flowSkill, 'requirement-task', ...checks].sort()
const tests = fileURLToPath(new URL('.', import.meta.url))
const bundleDirectory = path.resolve(tests, '..')
const repo = path.resolve(bundleDirectory, '../..')
const skill = path.join('.agents', 'skills', flowSkill)
const regressionRunner = String.raw`import os as _rf_os
import sys as _rf_sys
import threading as _rf_threading
import traceback as _rf_traceback


class _RFStackWatchdog:
    def __init__(self, interval, repeat=False):
        if interval <= 0:
            raise ValueError("watchdog interval must be positive")
        gil_enabled = getattr(_rf_sys, "_is_gil_enabled", None)
        if gil_enabled is not None and not gil_enabled():
            raise RuntimeError("This diagnostic candidate requires the GIL")
        self.interval = interval
        self.repeat = repeat
        self.stopped = _rf_threading.Event()
        self.failure = None
        self.output = _rf_sys.stderr
        self.thread = _rf_threading.Thread(
            target=self._run, name="rf-python-stack-watchdog", daemon=True)

    def start(self):
        self.thread.start()
        return self

    def _snapshot(self):
        # Retain real frame objects while copying immutable metadata. Never
        # touch f_locals, retain an exception, or clear another thread's frame.
        frames = None
        frame = code = None
        snapshots = []
        try:
            frames = _rf_sys._current_frames()
            identifiers = [key for key in sorted(frames)
                           if key != _rf_threading.get_ident()]
            for identifier in identifiers[:100]:
                frame = frames[identifier]
                stack = []
                while frame is not None and len(stack) < 100:
                    code = frame.f_code
                    stack.append((code.co_filename[:500], frame.f_lineno,
                                  code.co_name[:500], ""))
                    frame = frame.f_back
                snapshots.append((identifier, stack, frame is not None))
            return snapshots, max(0, len(identifiers) - 100)
        finally:
            # Drop *all* strong frame references before formatting or writing.
            # In particular, the dictionary also contains this function's frame.
            frame = code = None
            if frames is not None:
                frames.clear()
            frames = None

    def _dump(self):
        snapshots, omitted = self._snapshot()
        lines = ["RF_WATCHDOG_STACKS interval_seconds=" + str(self.interval)
                 + " threads=" + str(len(snapshots)) + "\n"]
        for identifier, stack, truncated in snapshots:
            lines.append("Thread 0x%x (most recent call last):\n" % identifier)
            # An explicit empty source line prevents linecache/file reads.
            summary = _rf_traceback.StackSummary.from_list(reversed(stack))
            lines.extend(summary.format())
            if truncated:
                lines.append("  [older frames omitted after 100 frames]\n")
        if omitted:
            lines.append("[" + str(omitted) + " additional threads omitted]\n")
        self.output.write("".join(lines))
        self.output.flush()

    def _run(self):
        try:
            while not self.stopped.wait(self.interval):
                self._dump()
                if not self.repeat:
                    return
        except BaseException as error:
            # Save strings only: saving the exception would retain its frames.
            self.failure = type(error).__name__ + ": " + str(error)
            self.stopped.set()
            try:
                _rf_os.write(2, ("RF_WATCHDOG_ERROR " + self.failure + "\n")
                             .encode("utf-8", errors="backslashreplace"))
            except OSError:
                pass  # close() still makes this diagnostic failure nonzero.

    def close(self):
        self.stopped.set()
        # This wait is inside the unchanged external 60-second deadline.
        self.thread.join(timeout=1.0)
        if self.thread.is_alive():
            raise RuntimeError("RF_WATCHDOG_ERROR watchdog did not stop within 1 second")
        if self.failure is not None:
            raise RuntimeError("RF_WATCHDOG_ERROR " + self.failure)

import sys, time, unittest

class _RFReaderTimedResult(unittest.TextTestResult):
    def startTest(self, test):
        self._rf_started = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        super().stopTest(test)
        print(f"RF_READER_TEST {test.id()} seconds={time.perf_counter() - self._rf_started:.6f}", flush=True)

_rf_watchdog = _RFStackWatchdog(30, repeat=True).start()
try:
    suite = unittest.defaultTestLoader.discover(sys.argv[1], pattern=sys.argv[2])
    runner = unittest.TextTestRunner(verbosity=2, resultclass=_RFReaderTimedResult if sys.argv[2] == "test_reader.py" else None)
    result = runner.run(suite)
finally:
    _rf_watchdog.close()
sys.exit(0 if result.wasSuccessful() else 1)`

const pythonIdentity = 'import json, sys; print(json.dumps([sys.executable, "%d.%d" % sys.version_info[:2]]))'

function python(binding = process.env) {
  const pinned = binding.RF_COMPAT_PYTHON
  const expected = binding.RF_COMPAT_PYTHON_VERSION
  if (pinned !== undefined || expected !== undefined) {
    if (!pinned || !path.isAbsolute(pinned) || !expected?.startsWith('3.'))
      throw new Error('The compatibility matrix requires an absolute Python path and a Python 3 version')
    const probe = spawnSync(pinned, ['-B', '-c', pythonIdentity], { encoding: 'utf8', timeout: 5000 })
    if (probe.status !== 0)
      throw new Error(`Cannot run matrix Python ${pinned}: ${probe.error?.message ?? probe.stderr}`)
    const [executable, version] = JSON.parse(probe.stdout)
    if (!path.isAbsolute(executable) || path.relative(pinned, executable) || version !== expected)
      throw new Error(`Expected matrix Python ${expected} at ${pinned}, got ${version} at ${executable}`)
    return { command: pinned, prefix: [] }
  }
  const candidates = process.platform === 'win32' ? [['py', '-3'], ['python'], ['python3']] : [['python3'], ['python']]
  for (const [command, ...prefix] of candidates) {
    if (spawnSync(command, [...prefix, '-c', 'import sys; sys.exit(sys.version_info.major != 3)']).status === 0)
      return { command, prefix }
  }
  throw new Error('Python 3 is required to test the optional requirement-flow evidence helper')
}

function snapshot(root: string): Record<string, string> {
  const files: Record<string, string> = {}
  function walk(directory: string) {
    for (const entry of readdirSync(directory, { withFileTypes: true })) {
      const target = path.join(directory, entry.name)
      if (entry.isDirectory())
        walk(target)
      else
        files[path.relative(root, target)] = readFileSync(target).toString('base64')
    }
  }
  walk(root)
  return files
}

it.concurrent('loads roles from the projected --home even when the default bundle has another version', async () => {
  const sandbox = realpathSync(mkdtempSync(path.join(os.tmpdir(), 'airules-lw-home-')))
  try {
    const userHome = path.join(sandbox, 'user')
    const { moluoHome: homeDir, manifestPath } = resolveToolPaths(repo, path.join(sandbox, '自定义 home'), userHome, bundle)
    const manifest = await loadVendorManifest(manifestPath)
    const checkout = path.join(homeDir, manifest.vendors['requirement-flow-role'].cloneDir, 'bundles', bundle)
    for (const name of ['role.yaml', 'skills', 'agents', 'commands'])
      cpSync(path.join(bundleDirectory, name), path.join(checkout, name), { recursive: true })
    await rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })
    const paths = { ...getDefaultInstallPaths(userHome), moluoHome: homeDir }
    ensureInstallRoot(paths)
    ensureGlobalSkillLink(paths)
    const py = python()
    // Exercise the pinned path even in standalone Vitest runs. A broken pin
    // must never select another Python via PATH or the Windows launcher.
    const [executable, version] = JSON.parse(execFileSync(py.command, [...py.prefix, '-B', '-c', pythonIdentity], { encoding: 'utf8' }))
    const binding = { RF_COMPAT_PYTHON: executable, RF_COMPAT_PYTHON_VERSION: version }
    expect(python(binding)).toEqual({ command: executable, prefix: [] })
    expect(() => python({ ...binding, RF_COMPAT_PYTHON: 'python3' })).toThrow(/absolute Python path/u)
    expect(() => python({ ...binding, RF_COMPAT_PYTHON: path.join(sandbox, 'missing.exe') })).toThrow(/Cannot run matrix Python/u)
    expect(() => python({ ...binding, RF_COMPAT_PYTHON_VERSION: '3.999' })).toThrow(/Expected matrix Python/u)
    const role = path.join(homeDir, 'roles', bundle, 'agents', 'lw-pm.toml')
    const entry = path.join(userHome, '.agents', 'skills', bundle, 'scripts', 'role.py')
    const resolve = () => spawnSync(py.command, [...py.prefix, '-B', entry, '--project', sandbox, '--request', 'R1', '--version', 'v1', 'lw-pm'], {
      encoding: 'utf8',
      env: { ...process.env, HOME: userHome, USERPROFILE: userHome, PYTHONUTF8: '1' },
    })
    const expected = { source: role, role_toml: readFileSync(role, 'utf8'), request: 'R1', version: 'v1' }
    const first = resolve()
    expect(first.status, first.stderr).toBe(0)
    expect(JSON.parse(first.stdout)).toMatchObject(expected)
    // A fresh checkout must be byte-identical across hosts. For a previous
    // Windows copy the instructions still use LF, but its digest binds the
    // actual installed bytes, not a normalized substitute.
    expect(expected.role_toml).not.toContain('\r')
    const windowsCopy = expected.role_toml.replaceAll('\n', '\r\n')
    writeFileSync(role, windowsCopy)
    const legacy = resolve()
    expect(legacy.status, legacy.stderr).toBe(0)
    expect(JSON.parse(legacy.stdout)).toMatchObject({
      ...expected,
      sha256: createHash('sha256').update(windowsCopy).digest('hex'),
    })
    writeFileSync(role, expected.role_toml)
    const other = path.join(userHome, '.moluoxixi', 'roles', bundle)
    cpSync(path.join(homeDir, 'roles', bundle), other, { recursive: true })
    const otherManifest = path.join(other, 'role.yaml')
    writeFileSync(otherManifest, stringify({ ...parse(readFileSync(otherManifest, 'utf8')), role_version: '0.17.0' }))
    writeFileSync(path.join(other, 'agents', 'lw-pm.toml'), expected.role_toml.replace('description = "', 'description = "older '))
    expect(JSON.parse(resolve().stdout)).toMatchObject(expected)
    appendFileSync(path.join(homeDir, 'roles', bundle, 'skills', bundle, 'SKILL.md'), '\nchanged\n')
    const mismatch = resolve()
    expect(mismatch.status).toBe(2)
    expect(mismatch.stderr).toContain('套装版本不一致')
  }
  finally {
    rmSync(sandbox, { recursive: true, force: true })
  }
}, 60_000)

it.concurrent('projects the LW entry and existing Codex skills without changing project documentation or instructions', async () => {
  const sandbox = mkdtempSync(path.join(os.tmpdir(), 'airules-flow-role-'))
  try {
    const userHome = path.join(sandbox, 'user')
    const homeDir = path.join(userHome, '.moluoxixi')
    mkdirSync(path.join(userHome, '.codex'), { recursive: true })
    const projects = ['first project', '第二项目'].map(name => path.join(sandbox, name))
    for (const project of projects) {
      mkdirSync(path.join(project, 'docs', 'business'), { recursive: true })
      mkdirSync(path.join(project, 'docs', 'changes'), { recursive: true })
      writeFileSync(path.join(project, 'AGENTS.md'), '# Existing project rules\n')
      writeFileSync(path.join(project, 'docs', 'business', 'index.md'), '# Current business\n')
      writeFileSync(path.join(project, 'docs', 'changes', 'check.md'), '# Proposed change\nVerification pending.\n')
    }
    const before = projects.map(snapshot)
    const roles = await resolveRoleInheritance(repo, bundle)
    expect(roles.map(item => item.role)).toEqual([bundle])
    const manifestPath = roles[0].manifestPath
    const manifest = await loadVendorManifest(manifestPath)
    expect(manifest.hosts).toEqual(['codex'])
    expect(manifest.packages).toEqual([])
    expect(Object.keys(manifest.vendors)).toEqual(['requirement-flow-role'])
    expect(Object.values(manifest.vendors).every(vendor => vendor.setup === undefined)).toBe(true)
    const vendor = manifest.vendors['requirement-flow-role']
    const checkout = path.join(homeDir, vendor.cloneDir, 'bundles', bundle)
    mkdirSync(path.dirname(checkout), { recursive: true })
    cpSync(bundleDirectory, checkout, { recursive: true })
    const installPaths = { ...getDefaultInstallPaths(userHome), moluoHome: homeDir }
    async function projectRole() {
      const inventory = await rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })
      expect(inventory.skills).toEqual(skills)
      expect(inventory.commands).toEqual(['lw-experience'])
      expect(manifest.optionalSetup?.codex).toBe('requirement-flow/scripts/ponytail.py')
      // LW supplies project-scoped definitions. Installing the bundle must not
      // register them as global Codex roles or drop them on refresh.
      const agents = path.join(homeDir, 'roles', bundle, 'agents')
      expect(snapshot(agents)).toEqual(snapshot(path.join(checkout, 'agents')))
      expect(readdirSync(agents).sort()).toEqual([
        'lw-bugfix.toml',
        'lw-code-reviewer.toml',
        'lw-developer.toml',
        'lw-pm-review.toml',
        'lw-pm.toml',
        'lw-test-designer.toml',
        'lw-tester.toml',
        'lw-ui.toml',
      ])
      ensureInstallRoot(installPaths)
      ensureGlobalSkillLink(installPaths)
      expect(await verifyGlobalAgentSkills(homeDir, userHome)).toBe(true)
      expect(projectHostById('codex', userHome, homeDir, bundle).success).toBe(true)
      expect(await verifyHost('codex', homeDir, userHome, bundle)).toBe(true)
      expect(existsSync(path.join(userHome, '.codex', 'agents'))).toBe(false)
    }
    await projectRole()
    expect(readdirSync(path.join(userHome, '.agents', 'skills')).sort()).toEqual(skills)
    for (const name of checks) {
      const metadata = path.join(userHome, '.agents', 'skills', name, 'agents', 'openai.yaml')
      expect(parse(readFileSync(metadata, 'utf8')).policy.allow_implicit_invocation).toBe(false)
    }
    const command = path.join(userHome, '.codex', 'skills', 'lw-experience')
    expect(parse(readFileSync(path.join(command, 'agents', 'openai.yaml'), 'utf8')).policy.allow_implicit_invocation).toBe(false)
    expect(readFileSync(path.join(command, 'SKILL.md'), 'utf8')).toContain('description:')
    const entry = path.join(userHome, '.agents', 'skills', bundle)
    const entrySource = path.join(checkout, 'skills', bundle)
    expect(snapshot(entry)).toEqual(snapshot(entrySource))
    const py = python()
    function resolveAgent(name: string, project = projects[0]) {
      return JSON.parse(execFileSync(py.command, [
        ...py.prefix,
        '-B',
        path.join(entry, 'scripts', 'role.py'),
        '--project',
        project,
        name,
      ], { encoding: 'utf8', env: { ...process.env, HOME: userHome, USERPROFILE: userHome, PYTHONUTF8: '1' } }))
    }
    // Use the actual installation layout for role lookup, including the host's
    // flattened skill copy. No user-level or project-level agent is required.
    const source = path.join(homeDir, 'roles', bundle)
    for (const filename of readdirSync(path.join(source, 'agents'))) {
      const name = filename.slice(0, -5)
      expect(resolveAgent(name)).toMatchObject({
        name,
        project_file_matches: false,
        role_toml: readFileSync(path.join(source, 'agents', filename), 'utf8'),
      })
    }
    const native = path.join(sandbox, 'trusted')
    const agents = path.join(native, '.codex', 'agents')
    cpSync(path.join(source, 'agents'), agents, { recursive: true })
    expect(resolveAgent('lw-pm', native)).toMatchObject({
      project_file_matches: true,
      role_toml: readFileSync(path.join(source, 'agents', 'lw-pm.toml'), 'utf8'),
    })
    writeFileSync(path.join(agents, 'lw-pm.toml'), 'name = "lw-pm"\n')
    expect(resolveAgent('lw-pm', native)).toMatchObject({
      project_file_matches: false,
      role_toml: readFileSync(path.join(source, 'agents', 'lw-pm.toml'), 'utf8'),
    })
    const taskSkill = path.join('skills', 'requirement-task')
    expect(snapshot(path.join(userHome, '.agents', taskSkill))).toEqual(snapshot(path.join(checkout, taskSkill)))
    const assets = [
      'SKILL.md',
      path.join('scripts', 'evidence.py'),
      ...['atlas.py', 'atlas_assertion.py', 'atlas_facts.py', 'atlas_sources.py', 'cli_output.py', 'codex_host.py', 'dispatch.py', 'lifecycle.py', 'ponytail_source.py', 'project.py', 'project_view.py', 'feature_scan.py', 'task_dispatch.py'].map(name => path.join('scripts', name)),
      path.join('scripts', 'panorama.py'),
      path.join('scripts', 'panorama.html'),
      path.join('scripts', 'ponytail.py'),
      path.join('scripts', 'reader.py'),
      path.join('scripts', 'workflow_conflicts.py'),
      path.join('reader', 'index.html'),
      path.join('reader', 'atlas.html'),
      path.join('reader', 'metadata.mjs'),
      ...['ink-landscape-light.jpg', 'ink-landscape-dark.jpg'].map(name => path.join('reader', 'assets', name)),
      ...['atlas.js', 'atlas.css', 'reader.js', 'reader.css', 'search.js', 'vendor/marked.umd.js', 'vendor/purify.min.js', 'vendor/mermaid.tiny.js', 'vendor/minisearch.umd.js', 'vendor/parse5.cjs'].map(name => path.join('reader', 'assets', name)),
      ...['atlas', 'ponytail', 'project', 'business', 'work', 'verification', 'reader', 'workflow-conflicts'].map(name => path.join('references', `${name}.md`)),
    ]
    for (const relative of assets) {
      expect(readFileSync(path.join(userHome, skill, relative))).toEqual(readFileSync(path.join(checkout, 'skills', flowSkill, relative)))
    }
    const runtimeFiles = assets.filter(name => name !== 'SKILL.md').map(name => name.split(path.sep).join('/'))
    expect(new Set(manifest.requiredSkillFiles?.[flowSkill])).toEqual(new Set(runtimeFiles))

    const upstreamManifest = path.join(checkout, 'role.yaml')
    const originalManifest = readFileSync(upstreamManifest)
    const upstream = parse(originalManifest.toString())
    // An older source cannot drop requirements declared by the locally installed bootstrap.
    delete upstream.installation.distribution.required_skill_files
    writeFileSync(upstreamManifest, stringify(upstream))
    for (const name of ['scripts/project.py', 'scripts/cli_output.py', 'scripts/panorama.html', 'reader/assets/vendor/parse5.cjs']) {
      const entry = path.join(checkout, 'skills', flowSkill, name)
      const original = readFileSync(entry)
      rmSync(entry)
      await expect(rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })).rejects.toThrow(name)
      expect(() => verifyInstalledRole(manifest, homeDir, userHome, bundle)).toThrow(name)
      expect(readFileSync(path.join(userHome, skill, name))).toEqual(original)
      writeFileSync(entry, original)
    }
    // A newer source may introduce a required runtime asset before the local bootstrap lists it.
    upstream.installation.distribution.required_skill_files = { [flowSkill]: ['scripts/future.py'] }
    writeFileSync(upstreamManifest, stringify(upstream))
    await expect(rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })).rejects.toThrow('scripts/future.py')
    expect(() => verifyInstalledRole(manifest, homeDir, userHome, bundle)).toThrow('scripts/future.py')
    writeFileSync(upstreamManifest, originalManifest)

    for (const name of skills) {
      const entry = path.join(checkout, 'skills', name, 'SKILL.md')
      const original = readFileSync(entry)
      rmSync(entry)
      await expect(rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })).rejects.toThrow(/SKILL.md/u)
      expect(() => verifyInstalledRole(manifest, homeDir, userHome, bundle)).toThrow(/SKILL.md/u)
      writeFileSync(entry, original)
    }

    const changed = path.join(checkout, 'skills', flowSkill, 'SKILL.md')
    appendFileSync(changed, '\nUpdated guidance for the projection test.\n')
    appendFileSync(path.join(entrySource, 'SKILL.md'), '\nUpdated LW entry.\n')
    await projectRole()
    await projectRole()
    expect(readFileSync(path.join(userHome, skill, 'SKILL.md'))).toEqual(readFileSync(changed))
    expect(snapshot(entry)).toEqual(snapshot(entrySource))
    for (const [index, project] of projects.entries()) {
      expect(snapshot(project)).toEqual(before[index])
      expect(readdirSync(project).sort()).toEqual(['AGENTS.md', 'docs'])
    }
    expect(existsSync(path.join(userHome, '.requirements'))).toBe(false)
  }
  finally {
    rmSync(sandbox, { recursive: true, force: true })
  }
}, 60_000)

const runPython = promisify(execFile)
const regressionName = 'runs the role regressions in %s'
const regressionTimeout = process.platform === 'win32' ? 95_000 : 65_000

async function runRegression(name: string) {
  expect(existsSync(path.join(tests, name))).toBe(true)
  const py = python()
  // The 651-task reader fixture's Windows temporary-tree cleanup can exceed
  // 60 seconds on hosted runners. Keep the test bounded and retain the
  // 30-second stack watchdog rather than weakening or skipping its assertions.
  const timeout = process.platform === 'win32' && name === 'test_reader.py' ? 90_000 : 60_000
  try {
    const { stdout: output } = await runPython(py.command, [...py.prefix, '-c', regressionRunner, tests, name], {
      cwd: repo,
      env: { ...process.env, PYTHONUTF8: '1', PYTHONDONTWRITEBYTECODE: '1' },
      encoding: 'utf8',
      timeout,
    })
    if (name === 'test_reader.py') {
      for (const line of output.split(/\r?\n/)) {
        if (line.startsWith('RF_READER_'))
          process.stdout.write(`${line}\n`)
      }
    }
  }
  catch (error) {
    const output = error as { stdout?: string | Uint8Array, stderr?: string | Uint8Array }
    if (output.stdout?.length)
      process.stdout.write(output.stdout)
    if (output.stderr?.length)
      process.stderr.write(output.stderr)
    throw error
  }
}

// The two projections above have distinct homes. Run the small, independent
// subprocesses alongside them, and let all that work finish before the two
// readers. Keep lifecycle's durable writes in a separate wave.
it.concurrent.each(['test_codex_host.py', 'test_evidence.py', 'test_panorama.py', 'test_ponytail.py', 'test_lw_connect.py'])(regressionName, runRegression, regressionTimeout)
it.sequential.each(['test_second_projects.py'])(regressionName, runRegression, regressionTimeout)
it.concurrent.each(['test_atlas.py', 'test_reader.py'])(regressionName, runRegression, regressionTimeout)
it.sequential.each(['test_lifecycle.py'])(regressionName, runRegression, regressionTimeout)
it.concurrent.each(['test_project.py', 'test_feature_scan.py', 'test_recovery.py'])(regressionName, runRegression, regressionTimeout)
it.sequential.each(['test_workflow_conflicts.py', 'test_lw_dispatch.py'])(regressionName, runRegression, regressionTimeout)

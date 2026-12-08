import { execFileSync, spawnSync } from 'node:child_process'
import { appendFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, it } from 'vitest'
import { parse, stringify } from 'yaml'
import { ensureGlobalSkillLink, ensureInstallRoot, getDefaultInstallPaths, projectHostById } from '../../../scripts/lib/install.js'
import { resolveRoleInheritance } from '../../../scripts/lib/roles.js'
import { rebuildVendorAssets } from '../../../scripts/lib/vendor-staging.js'
import { loadVendorManifest } from '../../../scripts/lib/vendors.js'
import { verifyGlobalAgentSkills, verifyHost, verifyInstalledRole } from '../../../scripts/lib/verify.js'

const bundle = 'lite-workflow'
const flowSkill = 'requirement-flow'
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

function python() {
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

it('projects both Codex skills and updates them without changing project documentation or instructions', async () => {
  const sandbox = mkdtempSync(path.join(os.tmpdir(), 'airules-flow-role-'))
  try {
    const homeDir = path.join(sandbox, 'distribution')
    const userHome = path.join(sandbox, 'user')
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
      expect(inventory.skills).toEqual([flowSkill, 'requirement-task'])
      ensureInstallRoot(installPaths)
      ensureGlobalSkillLink(installPaths)
      expect(await verifyGlobalAgentSkills(homeDir, userHome)).toBe(true)
      expect(projectHostById('codex', userHome, homeDir, bundle).success).toBe(true)
      expect(await verifyHost('codex', homeDir, userHome, bundle)).toBe(true)
    }
    await projectRole()
    expect(readdirSync(path.join(userHome, '.agents', 'skills')).sort()).toEqual([flowSkill, 'requirement-task'])
    const taskSkill = path.join('skills', 'requirement-task')
    expect(snapshot(path.join(userHome, '.agents', taskSkill))).toEqual(snapshot(path.join(checkout, taskSkill)))
    const assets = [
      'SKILL.md',
      path.join('scripts', 'evidence.py'),
      ...['cli_output.py', 'project.py', 'project_view.py', 'feature_scan.py'].map(name => path.join('scripts', name)),
      path.join('scripts', 'panorama.py'),
      path.join('scripts', 'panorama.html'),
      path.join('scripts', 'ponytail.py'),
      path.join('scripts', 'reader.py'),
      path.join('scripts', 'workflow_conflicts.py'),
      path.join('reader', 'index.html'),
      path.join('reader', 'metadata.mjs'),
      ...['ink-landscape-light.jpg', 'ink-landscape-dark.jpg'].map(name => path.join('reader', 'assets', name)),
      ...['reader.js', 'reader.css', 'search.js', 'vendor/marked.umd.js', 'vendor/purify.min.js', 'vendor/mermaid.tiny.js', 'vendor/minisearch.umd.js', 'vendor/parse5.cjs'].map(name => path.join('reader', 'assets', name)),
      ...['project', 'business', 'work', 'verification', 'reader', 'workflow-conflicts'].map(name => path.join('references', `${name}.md`)),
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

    for (const name of [flowSkill, 'requirement-task']) {
      const entry = path.join(checkout, 'skills', name, 'SKILL.md')
      const original = readFileSync(entry)
      rmSync(entry)
      await expect(rebuildVendorAssets({ homeDir, role: bundle, manifestPath, manifest })).rejects.toThrow(/SKILL.md/u)
      expect(() => verifyInstalledRole(manifest, homeDir, userHome, bundle)).toThrow(/SKILL.md/u)
      writeFileSync(entry, original)
    }

    const changed = path.join(checkout, 'skills', flowSkill, 'SKILL.md')
    appendFileSync(changed, '\nUpdated guidance for the projection test.\n')
    await projectRole()
    await projectRole()
    expect(readFileSync(path.join(userHome, skill, 'SKILL.md'))).toEqual(readFileSync(changed))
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

it.each(['test_project.py', 'test_feature_scan.py', 'test_evidence.py', 'test_panorama.py', 'test_second_projects.py', 'test_reader.py', 'test_ponytail.py', 'test_workflow_conflicts.py'])('runs the role regressions in %s', (name) => {
  expect(existsSync(path.join(tests, name))).toBe(true)
  const py = python()
  // The 651-task reader fixture's Windows temporary-tree cleanup can exceed
  // 60 seconds on hosted runners. Keep the test bounded and retain the
  // 30-second stack watchdog rather than weakening or skipping its assertions.
  const timeout = process.platform === 'win32' && name === 'test_reader.py' ? 90_000 : 60_000
  try {
    const output = execFileSync(py.command, [...py.prefix, '-c', regressionRunner, tests, name], {
      cwd: repo,
      env: { ...process.env, PYTHONUTF8: '1', PYTHONDONTWRITEBYTECODE: '1' },
      stdio: 'pipe',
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
}, process.platform === 'win32' ? 95_000 : 65_000)

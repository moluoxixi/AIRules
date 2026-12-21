import { execFile, spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'
import { expect, it } from 'vitest'

const tests = fileURLToPath(new URL('.', import.meta.url))
const repo = path.resolve(tests, '../../..')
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
    if len(sys.argv) == 4:
        sys.path.insert(0, sys.argv[1])
        from suite_workers import partition
        suite = partition(sys.argv[1], sys.argv[2], int(sys.argv[3]))
    else:
        suite = unittest.defaultTestLoader.discover(sys.argv[1], pattern=sys.argv[2])
    runner = unittest.TextTestRunner(verbosity=2, resultclass=_RFReaderTimedResult if sys.argv[2] == "test_reader.py" else None)
    result = runner.run(suite)
finally:
    _rf_watchdog.close()
sys.exit(0 if result.wasSuccessful() else 1)`

export const pythonIdentity = 'import json, sys; print(json.dumps([sys.executable, "%d.%d" % sys.version_info[:2]]))'

export function python(binding = process.env) {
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

const runPython = promisify(execFile)
export const regressionName = 'runs the role regressions in %s'
export const regressionTimeout = process.platform === 'win32' ? 95_000 : 65_000

// Windows workers spend most of these two suites in durable project writes.
// Keep the same cases and individual process deadlines as the direct runner.
export function registerProjectRegression(name: 'test_atlas.py' | 'test_lifecycle.py') {
  const parts = process.platform === 'win32' ? [0, 1] : [undefined]
  for (const part of parts) {
    const suffix = part === undefined ? '' : ` (part ${part + 1}/2)`
    it.sequential(regressionName.replace('%s', name) + suffix, () => executeRegression(name, part), regressionTimeout)
  }
}

export function runRegression(name: string) {
  return executeRegression(name)
}

async function executeRegression(name: string, part?: number) {
  expect(existsSync(path.join(tests, name))).toBe(true)
  const py = python()
  // The 651-task reader fixture's Windows temporary-tree cleanup can exceed
  // 60 seconds on hosted runners. Keep the test bounded and retain the
  // 30-second stack watchdog rather than weakening or skipping its assertions.
  const timeout = process.platform === 'win32' && name === 'test_reader.py' ? 90_000 : 60_000
  try {
    const args = [...py.prefix, '-c', regressionRunner, tests, name]
    if (part !== undefined)
      args.push(String(part))
    const { stdout: output } = await runPython(py.command, args, {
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

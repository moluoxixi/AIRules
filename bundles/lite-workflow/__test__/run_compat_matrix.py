#!/usr/bin/env python3
"""Run the additive requirement-flow compatibility gate and retain evidence.

This runner never installs dependencies, retries tests, or edits source files.
Existing suites keep the platform-specific deadlines in role-regressions.ts.
Prepare pnpm/Playwright online first.
RF_COMPAT_REPO_ROOT allows a review overlay to test an unchanged source checkout.
Exit zero covers applicable checks only. A missing or off-baseline Codex CLI
leaves the native connection check pending_verification in summary.json.
"""
import argparse
import ast
from datetime import datetime, timezone
import errno
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import traceback


HERE = Path(__file__).resolve().parent
REPO = Path(os.environ.get("RF_COMPAT_REPO_ROOT", Path(__file__).resolve().parents[3])).resolve()
REVIEWED_BASE = "3ec69092fb4b25b11a9c49db07e74b25d0f22fd6"
ORIGINAL = REPO / "bundles/lite-workflow/__test__"
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
READER_FILES = [
    "role.test.ts", "reader-search.test.ts", "reader-metadata.test.ts",
    "reader-links.test.ts", "reader-anchors.test.ts", "reader-records.test.ts",
]
WORKFLOW_FILES = ["role-workflow.test.ts", "orchestration.test.mjs", "lite-workflow-install.test.mjs"]
VITEST_FILES = READER_FILES + WORKFLOW_FILES
READER_SUITES = [
    ("test_evidence.py", 30), ("test_panorama.py", 17), ("test_second_projects.py", 6),
    ("test_reader.py", 101), ("test_ponytail.py", 43),
    ("test_workflow_conflicts.py", 33), ("test_atlas.py", 124), ("test_codex_host.py", 72),
    ("test_lw_connect.py", 37),
]
WORKFLOW_SUITES = [
    ("test_lifecycle.py", 150), ("test_archive.py", 20), ("test_lw_dispatch.py", 14),
    ("test_solutions.py", 20),
    ("test_feature_scan.py", 21), ("test_project.py", 26), ("test_recovery.py", 44),
]
PYTHON_SUITES = READER_SUITES + WORKFLOW_SUITES
GROUPS = {
    "full": (VITEST_FILES, 345, PYTHON_SUITES),
    "reader": (READER_FILES, 321, READER_SUITES),
    "workflow": (WORKFLOW_FILES, 24, WORKFLOW_SUITES),
}
WINDOWS_PARTITIONS = ("test_lifecycle.py", "test_atlas.py")
BROWSER_ATLAS_MINIMUM = 42
CODEX_BASELINE = "0.177.3"
WINDOWS_PATHS = "test_evidence.EvidenceTest.test_partly_anchored_windows_paths_are_rejected_before_execution"
POSIX_DIRECTORY = "test_lw_connect.ConnectTests.test_directory_swap_cannot_redirect_writes_or_cleanup_into_another_root"
POSIX_RENAME = "test_lw_connect.ConnectTests.test_first_write_stops_if_exclusive_rename_is_unavailable"
MACOS_BUSY = (
    "test_lw_connect.ConnectTests.test_open_editor_can_save_after_displaced_read_or_after_blocked_return",
    "test_lw_connect.ConnectTests.test_busy_check_requires_kernel_support_and_never_adopts_an_existing_probe",
    "test_lw_connect.ConnectTests.test_interrupt_during_either_private_probe_keeps_official_name_single_linked",
)
NATIVE_CONNECT = "test_lw_connect.ConnectTests.test_native_project_layer_in_isolated_home_only_decision_and_thread_are_simulated"

# Preserve role.test.ts's Reader deadline for each platform. Emit the same
# 30-second stack dumps, plus per-test timings, to diagnose native-runner stalls.
READER_DIAGNOSTIC_RUNNER = r'''import os as _rf_os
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


import json, sys, time, unittest
class TimedResult(unittest.TextTestResult):
    def startTest(self, test):
        self.started = time.monotonic()
        self.stream.writeln('RF_TEST_START ' + json.dumps(test.id()))
        super().startTest(test)
    def stopTest(self, test):
        self.stream.writeln('RF_TEST_TIMING ' + json.dumps({
            'id': test.id(), 'seconds': round(time.monotonic() - self.started, 6)}))
        super().stopTest(test)
_rf_watchdog = _RFStackWatchdog(30, repeat=True).start()
try:
    suite = unittest.defaultTestLoader.discover(sys.argv[1], pattern=sys.argv[2])
    result = unittest.TextTestRunner(verbosity=2, resultclass=TimedResult).run(suite)
finally:
    _rf_watchdog.close()
sys.exit(0 if result.wasSuccessful() else 1)
'''


def now():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_inputs():
    """Fingerprint shipped assets, existing tests, harness and dependency inputs."""
    result = {}
    for directory in (REPO / "bundles/lite-workflow/skills",
                      REPO / "bundles/lite-workflow/agents",
                      REPO / "bundles/lite-workflow/commands",
                      ORIGINAL, REPO / "scripts/lib"):
        for path in sorted(directory.rglob("*")):
            if path.is_file() and not {"__pycache__", "node_modules", ".git"}.intersection(path.parts):
                result[path.relative_to(REPO).as_posix()] = sha256(path)
    for name in ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml",
                 "vitest.config.ts", "tsconfig.json", "hosts/hosts.yaml",
                 ".gitattributes", ".github/workflows/ci.yml",
                 ".github/workflows/requirement-flow-compat.yml",
                 "bundles/lite-workflow/role.yaml",
                 "bundles/lite-workflow/.gitattributes"):
        path = REPO / name
        if path.is_file():
            result[name] = sha256(path)
    workflow = HERE.parents[2] / ".github/workflows/requirement-flow-compat.yml"
    if workflow.is_file():
        result["compat-harness/requirement-flow-compat.yml"] = sha256(workflow)
    for pattern in ("*.py", "*.cjs"):
        for path in sorted(HERE.glob(pattern)):
            result["compat-harness/" + path.name] = sha256(path)
    return result


def command_output(command, timeout=5):
    return subprocess.check_output(
        list(map(str, command)), cwd=REPO, text=True, encoding="utf-8",
        errors="replace", stderr=subprocess.STDOUT, timeout=timeout,
    ).strip()


def descendant_pids(parent):
    """Snapshot descendants, including servers which create their own session."""
    listing = subprocess.check_output(
        ["ps", "-eo", "pid=,ppid="], text=True, timeout=5,
    )
    pairs = [tuple(map(int, line.split())) for line in listing.splitlines() if line.strip()]
    selected = {parent}
    while True:
        added = {pid for pid, ppid in pairs if ppid in selected} - selected
        if not added:
            return sorted(selected - {parent}, reverse=True)
        selected.update(added)


def clean_process_tree(process, windows_job=None, privileged=False):
    """Terminate detached descendants as well as the stage's process group."""
    notes = []
    if os.name == "nt":
        if process.poll() is None:
            completed = subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                capture_output=True, text=True, timeout=10,
            )
            notes.append({"taskkill_exit": completed.returncode,
                          "output": completed.stdout + completed.stderr})
        if windows_job is not None:
            windows_job.close()  # Also reaps descendants after their parent exits.
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        return notes

    children = descendant_pids(process.pid)
    targets = children + [process.pid]

    def send(sig):
        denied = []
        for pid in targets:
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                pass
            except PermissionError:
                denied.append(pid)
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            pass
        except PermissionError:
            # sudo may own processes in the isolated namespace.
            pass
        if denied:
            if not privileged:
                raise PermissionError("Cannot reap stage descendants: " + repr(denied))
            subprocess.run(
                ["sudo", "-n", "kill", "-" + str(int(sig)), "--", *map(str, denied)],
                check=True, capture_output=True, timeout=5,
            )

    send(signal.SIGTERM)
    try:
        process.wait(timeout=1)
    except subprocess.TimeoutExpired:
        pass
    send(signal.SIGKILL)
    process.wait(timeout=5)
    notes.append({"descendants_seen": children, "process_group": process.pid})
    return notes


def counts_from_log(text, kind):
    clean = ANSI.sub("", text)
    if kind == "unittest":
        matches = list(re.finditer(r"^Ran (\d+) tests? in [^\r\n]+", clean, re.MULTILINE))
        if not matches:
            raise ValueError("Missing unittest test-count summary")
        tail = clean[matches[-1].end():]

        def amount(label):
            match = re.search(r"(?:^|[(,])\s*" + re.escape(label) + r"=(\d+)", tail)
            return int(match.group(1)) if match else 0

        skipped_details, passed_ids = [], []
        for match in re.finditer(
                r"^(test\w+) \(([\w.]+)\) \.\.\. (?:ok|skipped ([^\r\n]+))\r?$",
                clean[:matches[-1].start()], re.MULTILINE):
            method, identity, raw_reason = match.groups()
            if not identity.endswith("." + method):
                identity += "." + method  # Python 3.9 prints only module.class here.
            if raw_reason is None:
                passed_ids.append(identity)
                continue
            reason = ast.literal_eval(raw_reason)
            if not isinstance(reason, str) or repr(reason) != raw_reason:
                raise ValueError("Malformed unittest skip reason")
            skipped_details.append({"id": identity, "reason": reason})
        total = int(matches[-1].group(1))
        skipped = amount("skipped")
        expected_failures = amount("expected failures")
        unexpected_successes = amount("unexpected successes")
        failures, errors = amount("failures"), amount("errors")
        # Ran counts methods, whereas failures/errors count individual subtests.
        # On failure only report methods with an explicit verbose success.
        passed = max(0, total - skipped - expected_failures - unexpected_successes)
        if failures or errors:
            passed = min(passed, len(set(passed_ids)))
        return {
            "total": total, "skipped": skipped, "skip_details": skipped_details,
            "passed_ids": passed_ids,
            "expected_failures": expected_failures,
            "unexpected_successes": unexpected_successes,
            "failures": failures, "errors": errors,
            "passed": passed,
            "successful_summary": not (failures or errors) and bool(re.search(r"^OK(?:\s|$)", tail, re.MULTILINE)),
        }
    if kind == "vitest":
        tests = re.search(r"^\s*Tests\s+([^\r\n]+)\((\d+)\)\s*$", clean, re.MULTILINE)
        files = re.search(r"^\s*Test Files\s+([^\r\n]+)\((\d+)\)\s*$", clean, re.MULTILINE)
        if not tests or not files:
            raise ValueError("Missing Vitest test/file-count summary")
        result = {"total": int(tests.group(2)), "files": int(files.group(2))}
        for prefix, match in (("", tests), ("files_", files)):
            for label in ("passed", "failed", "skipped", "todo", "pending"):
                amount = re.search(r"(\d+) " + label, match.group(1))
                result[prefix + label] = int(amount.group(1)) if amount else 0
        result["successful_summary"] = (
            result["passed"] == result["total"] and result["files_passed"] == result["files"]
            and not any(result[prefix + label] for prefix in ("", "files_")
                        for label in ("failed", "skipped", "todo", "pending"))
        )
        return result
    return None


def expected_skips(suite, counts, environment):
    """Require independent evidence for each exception to the no-skip rule."""
    expected = {}
    host = (os.name, sys.platform)
    if host not in (("posix", "darwin"), ("posix", "linux"), ("nt", "win32")):
        return expected
    if suite == "test_evidence" and os.name == "posix":
        expected[WINDOWS_PATHS] = ("Windows path syntax", "not_applicable")
    if suite == "test_lw_connect":
        if sys.platform != "darwin":
            for name in MACOS_BUSY:
                expected[name] = ("macOS AT_NODELETEBUSY", "not_applicable")
        if os.name == "nt":
            expected[POSIX_DIRECTORY] = ("目录句柄为 POSIX 专有", "not_applicable")
            expected[POSIX_RENAME] = ("POSIX 独占重命名接口", "not_applicable")
        executable = shutil.which("codex", path=environment["PATH"])
        probe = counts["codex_probe"] = {"executable": executable, "required_version": CODEX_BASELINE}
        if executable is None:
            expected[NATIVE_CONNECT] = ("Codex CLI 未安装，保留原生层待核验", "pending_verification")
        else:
            # Resolve using the stage PATH. A failed or ambiguous probe is a
            # gate failure, never evidence of a different version.
            result = subprocess.run(
                [executable, "--version"], cwd=REPO, env=environment, capture_output=True,
                text=True, encoding="utf-8", timeout=5,
            )
            probe["exit_code"] = result.returncode
            result.check_returncode()
            version = result.stdout.strip().removeprefix("codex-cli ")
            if not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][\w.-]+)?", version):
                raise ValueError("Cannot verify Codex CLI version")
            probe["observed_version"] = version
            if version != CODEX_BASELINE:
                expected[NATIVE_CONNECT] = (f"此实测以 Codex CLI {CODEX_BASELINE} 为基线", "pending_verification")
    return expected


def declared_cases(suite):
    source = ast.parse((ORIGINAL / (suite + ".py")).read_bytes())
    return {f"{suite}.{cls.name}.{method.name}" for cls in source.body
            if isinstance(cls, ast.ClassDef) for method in cls.body
            if isinstance(method, ast.FunctionDef) and method.name.startswith("test_")}


def quality_problems(counts, kind, minimum, minimum_files=0, *, suite=None, environment=None):
    """A framework's zero exit status is insufficient evidence of real passes."""
    problems = []
    allowed = 0
    if kind == "unittest":
        details = counts["skip_details"]
        if counts["skipped"] != len(details):
            problems.append("Unittest skipped summary does not match verbose skip identities/reasons")
        expected = expected_skips(suite, counts, environment)
        if suite in ("test_evidence", "test_lw_connect"):
            # The two suites with exceptions must account for every declared
            # method exactly once, including the applicable native test.
            declared = declared_cases(suite)
            required = {WINDOWS_PATHS} if suite == "test_evidence" else {
                POSIX_DIRECTORY, POSIX_RENAME, *MACOS_BUSY, NATIVE_CONNECT,
            }
            seen = counts["passed_ids"] + [detail["id"] for detail in details]
            if (not required <= declared or set(seen) != declared
                    or len(seen) != len(declared) or len(seen) != counts["total"]):
                problems.append("Unittest identities do not match the complete suite")
        partition = re.fullmatch(r"(test_lifecycle|test_atlas)_part([12])", suite or "")
        if partition:
            index = int(partition[2]) - 1
            required = sorted(declared_cases(partition[1]))[index::2]
            if sorted(counts["passed_ids"]) != required or counts["total"] != len(required):
                problems.append("Unittest identities do not match the assigned partition")
        if (counts["skipped"] != len(expected) or len(details) != len(expected)
                or {item["id"]: item["reason"] for item in details}
                != {key: value[0] for key, value in expected.items()}):
            problems.append("Unverified skips are forbidden; check the suite, platform, CLI and reason")
        else:
            allowed = len(expected)
            for item in details:
                status = expected[item["id"]][1]
                counts.setdefault(status, []).append(dict(item, platform=sys.platform, os_name=os.name))
        counts["minimum_passed"] = minimum - allowed
        if counts["expected_failures"] or counts["unexpected_successes"]:
            problems.append("Expected failures and unexpected successes do not count as compatibility passes")
    if counts["total"] < minimum or counts["passed"] < minimum - allowed:
        problems.append("Actual passed test count is below the preserved baseline")
    if kind == "vitest" and counts["files_passed"] < minimum_files:
        problems.append("Passed Vitest file count is below the preserved baseline")
    if not counts["successful_summary"]:
        problems.append("Test framework did not report an entirely successful suite")
    return problems


def hosted_git(selected, program_files):
    """Use the same Git for Windows build without its extra launcher process."""
    if not selected or not program_files:
        return selected
    root = Path(program_files) / "Git"
    native = root / "mingw64/bin/git.exe"
    if Path(selected) not in (root / "cmd/git.exe", root / "bin/git.exe") or not native.is_file():
        return selected
    # Never substitute a custom wrapper. Confirm the native binary uses the
    # same installation, version and config sources as the runner's launcher.
    for args in (("version", "--build-options"), ("--exec-path",),
                 ("config", "--null", "--name-only", "--show-origin", "--list")):
        a, b = (subprocess.run([exe, *args], capture_output=True, timeout=5)
                for exe in (selected, str(native)))
        if a.returncode or b.returncode or a.stdout != b.stdout:
            return selected
    return str(native)


class Run:
    def __init__(self, args):
        self.args = args
        self.directory = Path(args.report_dir).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.summary = {
            "format": 1, "status": "running", "started_at": now(),
            "scope": ("python-runtime" if args.python_only else
                      "offline-netns" if args.offline_netns else
                      "offline-netns-child" if args.netns_child else getattr(args, "group", "full")),
            "reviewed_base": REVIEWED_BASE, "source_root": str(REPO),
            "harness_root": str(HERE), "platform": platform.platform(),
            "python": platform.python_version(), "python_executable": sys.executable,
            "expected_python": args.expected_python,
            "expected_node": args.expected_node, "node": None,
            "node_executable": None, "playwright": None,
            "source_commit": None, "source_status": None,
            "stages": [], "errors": [],
        }
        self.save()
        # Use the same absolute path for direct and Vitest runs. Resolving
        # symlinks here could silently move a virtualenv to its base Python.
        self.python = os.path.abspath(sys.executable)
        self.environment = dict(os.environ, RF_COMPAT_REPO_ROOT=str(REPO),
                                RF_COMPAT_PYTHON=self.python, RF_COMPAT_PYTHON_VERSION=args.expected_python,
                                PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1",
                                PYTHONIOENCODING="utf-8", NO_COLOR="1")
        self.environment.pop("FORCE_COLOR", None)
        if os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true":
            # The checkout fixtures spawn Git thousands of times. Keep the
            # runner's chosen binaries first on its long search path. Restrict
            # this to child processes and preserve any configured Git wrapper.
            git = shutil.which("git.exe")
            if os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted":
                git = hosted_git(git, os.environ.get("ProgramFiles"))
            self.summary["git_executable"] = git
            executables = [git, shutil.which("node.exe")]
            folders = [str(Path(exe).parent) for exe in executables if exe and os.path.isabs(exe)]
            self.environment["PATH"] = os.pathsep.join([*folders, self.environment["PATH"]])
        self.node = None

    def save(self):
        temporary = self.directory / "summary.json.tmp"
        temporary.write_text(
            json.dumps(self.summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        temporary.replace(self.directory / "summary.json")

    def prepare(self):
        self.summary["source_commit"] = command_output(["git", "rev-parse", "HEAD"])
        self.summary["source_status"] = command_output(["git", "status", "--porcelain"])
        self.summary["inputs_before"] = source_inputs()
        self.node = shutil.which("node")
        if not self.node:
            raise RuntimeError("Required Node runtime is missing from PATH")
        self.node = str(Path(self.node).resolve())
        self.summary["node_executable"] = self.node
        # Runtime warnings belong to stderr, not the version value. Keep both
        # streams as evidence without suppressing diagnostics or weakening the
        # exact-version assertion (Node 22 may emit UNDICI-EHPA at startup).
        probe_command = [self.node, "-p", "process.versions.node"]
        probe = subprocess.run(
            probe_command, cwd=REPO, env=self.environment, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=5,
        )
        self.summary["node_version_probe"] = {
            "command": probe_command, "exit_code": probe.returncode,
            "stdout": probe.stdout, "stderr": probe.stderr,
        }
        self.summary["node"] = probe.stdout.strip()
        self.save()
        probe.check_returncode()
        if os.name == "nt" and shutil.which("py"):
            # Retain the Windows launcher compatibility check for standalone
            # role.test.ts. Matrix wrappers always use RF_COMPAT_PYTHON.
            selector = ".".join(map(str, sys.version_info[:2]))
            self.environment["PY_PYTHON3"] = selector
            command = [shutil.which("py"), "-3", "-c",
                       "import json,sys; print(json.dumps({'executable':sys.executable,'version':sys.version})); sys.exit(sys.version_info.major != 3)"]
            selected = subprocess.run(
                command, cwd=REPO, env=self.environment, capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=5,
            )
            self.summary["selected_wrapper_python_probe"] = {
                "command": command, "selector": {"PY_PYTHON3": selector},
                "exit_code": selected.returncode,
                "stdout": selected.stdout, "stderr": selected.stderr,
            }
            self.save()
            selected.check_returncode()
            selected_python = json.loads(selected.stdout)["executable"]
            if (os.path.normcase(str(Path(selected_python).resolve()))
                    != os.path.normcase(str(Path(self.python).resolve()))):
                raise AssertionError("Windows wrapper would use a different Python interpreter")
        try:
            self.summary["playwright"] = importlib.metadata.version("playwright")
        except importlib.metadata.PackageNotFoundError:
            self.summary["playwright"] = None
        self.environment["PATH"] = str(Path(self.node).parent) + os.pathsep + self.environment.get("PATH", "")
        self.save()
        if self.summary["node"] != self.args.expected_node:
            raise AssertionError("Wrong Node version: " + self.summary["node"])
        if ".".join(map(str, sys.version_info[:2])) != self.args.expected_python:
            raise AssertionError("Wrong Python version: " + platform.python_version())

    def stage(self, name, command, timeout, *, kind=None, minimum=0,
              minimum_files=0, privileged=False):
        command = list(map(str, command))
        record = {
            "name": name, "command": command, "cwd": str(REPO), "started_at": now(),
            "timeout_seconds": timeout, "minimum_tests": minimum,
            "status": "running", "exit_code": None, "problems": [],
        }
        self.summary["stages"].append(record)
        self.save()
        path = self.directory / (name + ".log")
        record["log"] = path.name
        started = time.monotonic()
        process = None
        windows_job = None
        try:
            with path.open("wb") as output:
                output.write((json.dumps({"command": command, "started_at": record["started_at"]}) + "\n").encode())
                output.flush()
                options = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
                           if os.name == "nt" else {"start_new_session": True})
                process = subprocess.Popen(
                    command, cwd=REPO, env=self.environment, stdout=output,
                    stderr=subprocess.STDOUT, **options,
                )
                if os.name == "nt":
                    from reader_compat_support import _WindowsProcessJob
                    windows_job = _WindowsProcessJob(process)
                try:
                    record["exit_code"] = process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    record["status"] = "timed_out"
                    record["problems"].append("Exceeded unchanged stage deadline: " + str(timeout))
                finally:
                    record["cleanup"] = clean_process_tree(
                        process, windows_job, privileged=privileged,
                    )
                    record["exit_code"] = process.returncode
            if record["exit_code"] != 0:
                record["problems"].append("Command exited with " + str(record["exit_code"]))
        except Exception:
            record["problems"].append(traceback.format_exc())
            if process is not None:
                try:
                    record["cleanup_after_error"] = clean_process_tree(
                        process, windows_job, privileged=privileged,
                    )
                except Exception:
                    record["problems"].append("Cleanup failed:\n" + traceback.format_exc())
            with path.open("ab") as output:
                output.write(("\nRUNNER ERROR\n" + record["problems"][-1]).encode("utf-8"))
        if kind:
            try:
                counts = counts_from_log(path.read_text(encoding="utf-8", errors="replace"), kind)
                record["tests"] = counts
                record["problems"].extend(quality_problems(
                    counts, kind, minimum, minimum_files, suite=name, environment=self.environment,
                ))
            except Exception as error:
                record["problems"].append(str(error))
        record["finished_at"] = now()
        record["duration_seconds"] = round(time.monotonic() - started, 3)
        record["log_sha256"] = sha256(path)
        if record["status"] != "timed_out":
            record["status"] = "failed" if record["problems"] else "passed"
            if not record["problems"] and record.get("tests", {}).get("pending_verification"):
                record["status"] = "pending_verification"
        self.save()
        print(name + ": " + record["status"], flush=True)
        return record

    def python_suite(self, directory, name, minimum, *, existing=False, timeout=None):
        if timeout is None:
            # Match the existing platform-specific deadline in role.test.ts.
            timeout = 90 if existing and name == "test_reader.py" and os.name == "nt" else 60
        if existing and os.name == "nt" and name in WINDOWS_PARTITIONS:
            for index in (0, 1):
                self.stage(f"{name[:-3]}_part{index + 1}",
                           [self.python, "-B", directory / "suite_workers.py", name, str(index)],
                           timeout, kind="unittest", minimum=(minimum + 1 - index) // 2)
            return
        command = [self.python, "-B", "-m", "unittest", "discover", "-s", directory,
                   "-p", name, "-v"]
        if existing and name == "test_reader.py":
            command = [self.python, "-B", "-c", READER_DIAGNOSTIC_RUNNER, directory, name]
        return self.stage(
            name.removesuffix(".py"),  # Python 3.9 is the declared lower bound.
            command,
            timeout, kind="unittest", minimum=minimum,
        )

    def runtime_additions(self, browser=True):
        self.python_suite(HERE, "test_reader_compat.py", 8)
        if browser:
            self.stage("browser_compat", [self.python, "-B", HERE / "browser_compat.py", "-v"],
                       90, kind="unittest", minimum=7)
            self.stage("browser_atlas", [self.python, "-B", HERE / "browser_atlas.py", "-v"],
                       90, kind="unittest", minimum=BROWSER_ATLAS_MINIMUM)

    def run_profile(self):
        if self.args.offline_netns:
            self.run_namespace()
            return
        if self.args.netns_child:
            self.runtime_additions()
            return
        # Windows and macOS check both groups independently. Neither group
        # can make up for a missing test, skip or timeout in the other.
        group = getattr(self.args, "group", "full")
        files, minimum, suites = GROUPS[group]
        if not self.args.python_only:
            batches = [("existing_vitest", files, minimum)]
            if os.name == "nt":
                # The two large Python suites each register one additional Vitest case.
                # Keep role regressions separate from the JS install/build work on Windows.
                batches = []
                if group != "workflow":
                    batches.append(("existing_vitest", READER_FILES, GROUPS["reader"][1] + 1))
                if group != "reader":
                    title = "existing_vitest" if group == "workflow" else "workflow_vitest"
                    batches.append((title, ["role-workflow.test.ts"], len(WORKFLOW_SUITES) + 1))
                    batches.append(("assets_vitest", [f for f in WORKFLOW_FILES if f != "role-workflow.test.ts"],
                                    GROUPS["workflow"][1] - len(WORKFLOW_SUITES)))
            for label, paths, required in batches:
                self.stage(
                    label,
                    [self.node, REPO / "node_modules/vitest/vitest.mjs", "run",
                     "--configLoader", "runner", "--maxWorkers=1",
                     *[str(ORIGINAL / name) for name in paths]],
                    180, kind="vitest", minimum=required, minimum_files=len(paths),
                )
        # Successful Vitest wrappers suppress Python stderr. Execute their Python
        # suites directly to retain exact skip identities and enforce the same
        # strict compatibility gate and platform deadlines from role.test.ts.
        for name, minimum in suites:
            self.python_suite(ORIGINAL, name, minimum, existing=True)
        if group == "workflow":
            return
        self.python_suite(HERE, "test_compat_runner.py", 26)
        self.python_suite(HERE, "test_reader_compat.py", 8)
        self.python_suite(HERE, "test_core_without_node.py", 9)
        if not self.args.python_only:
            self.stage("browser_compat", [self.python, "-B", HERE / "browser_compat.py", "-v"],
                       90, kind="unittest", minimum=7)
            self.stage("browser_atlas", [self.python, "-B", HERE / "browser_atlas.py", "-v"],
                       90, kind="unittest", minimum=BROWSER_ATLAS_MINIMUM)

    def run_namespace(self):
        if sys.platform != "linux":
            raise RuntimeError("--offline-netns requires Linux; isolation is never skipped")
        sudo, unshare, env = (shutil.which(name) for name in ("sudo", "unshare", "env"))
        if not all((sudo, unshare, env)):
            raise RuntimeError("sudo, unshare and env are required for mandatory OS isolation")
        namespace = os.readlink("/proc/self/ns/net")
        child_directory = self.directory / "isolated"
        child_directory.mkdir(parents=True, exist_ok=True)
        keep = {
            key: value for key, value in self.environment.items()
            if key in {
                "PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "TMP", "TEMP",
                "XDG_CACHE_HOME", "PLAYWRIGHT_BROWSERS_PATH", "RF_COMPAT_CHROMIUM",
                "RF_COMPAT_REPO_ROOT", "PYTHONPATH", "PYTHONHOME", "LD_LIBRARY_PATH",
                "PYTHONUTF8", "PYTHONDONTWRITEBYTECODE", "PYTHONIOENCODING", "NO_COLOR",
            }
        }
        keep["RF_COMPAT_PARENT_NETNS"] = namespace
        keep["RF_COMPAT_PARENT_UID"] = str(os.getuid())
        keep["RF_COMPAT_PARENT_GID"] = str(os.getgid())
        command = [
            sudo, "-n", unshare, "--net", "--", env,
            *[key + "=" + value for key, value in sorted(keep.items())],
            self.python, "-B", HERE / "run_compat_matrix.py",
            "--netns-child", "--report-dir", child_directory,
            "--expected-node", self.args.expected_node,
            "--expected-python", self.args.expected_python,
        ]
        stage = self.stage("os_network_namespace", command, 180, privileged=True)
        child_summary = child_directory / "summary.json"
        if child_summary.is_file():
            child = json.loads(child_summary.read_text(encoding="utf-8"))
            self.summary["isolated_run"] = child
            self.summary["isolation"] = child.get("isolation")
            if child.get("status") != "passed" or not child.get("isolation", {}).get("verified"):
                stage["status"] = "failed"
                stage["problems"].append("Namespace child did not prove isolation and pass every check")
        else:
            stage["status"] = "failed"
            stage["problems"].append("Missing namespace child manifest")
        self.save()

    def verify_namespace(self):
        if sys.platform != "linux":
            raise RuntimeError("Namespace proof is only supported on Linux")
        current = os.readlink("/proc/self/ns/net")
        parent = os.environ.get("RF_COMPAT_PARENT_NETNS")
        proof = {"parent_namespace": parent, "child_namespace": current, "verified": False}
        self.summary["isolation"] = proof
        self.save()
        if not parent or parent == current:
            raise AssertionError("A distinct network namespace was not created")
        ip = shutil.which("ip")
        if not ip:
            raise RuntimeError("iproute2 is required to prove loopback-only isolation")
        command_output([ip, "link", "set", "dev", "lo", "up"])
        links = json.loads(command_output([ip, "-j", "link", "show"]))
        routes = json.loads(command_output([ip, "-j", "route", "show", "table", "all"]))
        routes6 = json.loads(command_output([ip, "-j", "-6", "route", "show", "table", "all"]))
        proof.update(links=links, ipv4_routes=routes, ipv6_routes=routes6)
        if [link["ifname"] for link in links] != ["lo"] or "UP" not in links[0]["flags"]:
            raise AssertionError("Network namespace must have exactly one active loopback interface")
        if any(route.get("dev") != "lo" for route in routes + routes6):
            raise AssertionError("A non-loopback route exists")
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(1)
            try:
                probe.connect(("198.51.100.1", 9))
            except OSError as error:
                proof["outbound_probe"] = {"errno": error.errno, "message": str(error)}
                if error.errno not in (errno.ENETUNREACH, errno.EHOSTUNREACH):
                    raise AssertionError("No hard unreachable result for external network probe") from error
            else:
                raise AssertionError("External network was reachable inside isolated namespace")
        # Creating/configuring the namespace needs privilege; executing tests
        # does not. Return to the caller before Git and Chromium run, preserving
        # repository ownership checks and the caller's browser cache access.
        uid = int(os.environ["RF_COMPAT_PARENT_UID"])
        gid = int(os.environ["RF_COMPAT_PARENT_GID"])
        if os.geteuid() == 0 and uid != 0:
            os.setgroups([])
            os.setgid(gid)
            os.setuid(uid)
        if os.getuid() != uid or os.getgid() != gid:
            raise AssertionError("Namespace tests are not running as the original caller")
        proof["execution_uid"] = os.getuid()
        proof["execution_gid"] = os.getgid()
        proof["verified"] = True
        self.save()
        print("RF_NETNS_PROOF " + json.dumps(proof, sort_keys=True), flush=True)

    def finish(self):
        if "inputs_before" in self.summary:
            after = source_inputs()
            self.summary["inputs_after"] = after
            changed = sorted(key for key in set(after) | set(self.summary["inputs_before"])
                             if after.get(key) != self.summary["inputs_before"].get(key))
            self.summary["inputs_changed"] = changed
            if changed:
                self.summary["errors"].append("Source/harness inputs changed during verification")
        pending = []
        failed = bool(self.summary["errors"])
        for stage in self.summary["stages"]:
            gaps = stage.get("tests", {}).get("pending_verification", [])
            pending.extend(gaps)
            if stage["status"] == "passed" and not gaps:
                continue
            if (stage["status"] == "pending_verification" and stage.get("name") == "test_lw_connect"
                    and len(gaps) == 1 and gaps[0]["id"] == NATIVE_CONNECT
                    and stage["exit_code"] == 0 and not stage["problems"]):
                continue
            failed = True
        self.summary["pending_verification"] = pending
        if not self.summary["stages"]:
            failed = True
            self.summary["errors"].append("No verification stage completed")
        self.summary["status"] = "failed" if failed else "pending_verification" if pending else "passed"
        self.summary["finished_at"] = now()
        self.save()
        return 1 if failed else 0




def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-dir", required=True)
    parser.add_argument("--expected-node", required=True)
    parser.add_argument("--expected-python", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--group", choices=GROUPS, default="full",
                      help="Run all checks, or one of the two complementary Windows and macOS CI groups.")
    mode.add_argument("--python-only", action="store_true")
    mode.add_argument("--offline-netns", action="store_true")
    mode.add_argument("--netns-child", action="store_true", help=argparse.SUPPRESS)
    run = Run(parser.parse_args())
    try:
        if run.args.netns_child:
            run.verify_namespace()
        run.prepare()
        run.run_profile()
    except Exception:
        run.summary["errors"].append(traceback.format_exc())
        print(run.summary["errors"][-1], file=sys.stderr, flush=True)
    return run.finish()


if __name__ == "__main__":
    raise SystemExit(main())


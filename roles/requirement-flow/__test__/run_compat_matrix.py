#!/usr/bin/env python3
"""Run the additive requirement-flow compatibility gate and retain evidence.

This runner never installs dependencies, retries tests, edits source files, or
changes the existing per-test deadlines. Prepare pnpm/Playwright online first.
RF_COMPAT_REPO_ROOT allows a review overlay to test an unchanged source checkout.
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
ORIGINAL = REPO / "roles/requirement-flow/__test__"
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
VITEST_FILES = [
    "role.test.ts", "reader-search.test.ts", "reader-metadata.test.ts",
    "reader-links.test.ts", "reader-anchors.test.ts", "reader-records.test.ts",
]
PYTHON_SUITES = [
    ("test_evidence.py", 23), ("test_second_projects.py", 6),
    ("test_reader.py", 89), ("test_ponytail.py", 22),
]

# Keep the existing 60-second Reader deadline. Emit the same 30-second stack
# dumps as role.test.ts, plus per-test timings, to diagnose native-runner stalls.
READER_DIAGNOSTIC_RUNNER = r'''
import faulthandler, json, sys, time, unittest
class TimedResult(unittest.TextTestResult):
    def startTest(self, test):
        self.started = time.monotonic()
        self.stream.writeln('RF_TEST_START ' + json.dumps(test.id()))
        super().startTest(test)
    def stopTest(self, test):
        self.stream.writeln('RF_TEST_TIMING ' + json.dumps({
            'id': test.id(), 'seconds': round(time.monotonic() - self.started, 6)}))
        super().stopTest(test)
faulthandler.dump_traceback_later(30, repeat=True)
try:
    suite = unittest.defaultTestLoader.discover(sys.argv[1], pattern=sys.argv[2])
    result = unittest.TextTestRunner(verbosity=2, resultclass=TimedResult).run(suite)
finally:
    faulthandler.cancel_dump_traceback_later()
sys.exit(0 if result.wasSuccessful() else 1)
'''


def now():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_inputs():
    """Fingerprint shipped assets, existing tests, harness and dependency inputs."""
    result = {}
    for directory in (REPO / "roles/requirement-flow/skills/requirement-flow",
                      ORIGINAL, REPO / "scripts/lib"):
        for path in sorted(directory.rglob("*")):
            if path.is_file() and not {"__pycache__", "node_modules", ".git"}.intersection(path.parts):
                result[path.relative_to(REPO).as_posix()] = sha256(path)
    for name in ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml",
                 "vitest.config.ts", ".gitattributes", ".github/workflows/ci.yml",
                 ".github/workflows/requirement-flow-compat.yml",
                 "roles/requirement-flow/role.yaml",
                 "roles/requirement-flow/.gitattributes"):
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

        skipped_details = []
        for match in re.finditer(
                r"^\s*(test\S+) \(([^()\r\n]+)\)[^\r\n]*? \.\.\. skipped ([^\r\n]+)$",
                clean[:matches[-1].start()], re.MULTILINE):
            method, identity, reason = match.groups()
            if not identity.endswith("." + method):
                identity += "." + method  # Python 3.9 prints only module.class here.
            reason = ast.literal_eval(reason)
            if not isinstance(reason, str):
                raise ValueError("Unittest skip reason is not a string")
            skipped_details.append({"id": identity, "reason": reason})
        total = int(matches[-1].group(1))
        skipped = amount("skipped")
        expected_failures = amount("expected failures")
        unexpected_successes = amount("unexpected successes")
        failures, errors = amount("failures"), amount("errors")
        return {
            "total": total, "skipped": skipped, "skip_details": skipped_details,
            "expected_failures": expected_failures,
            "unexpected_successes": unexpected_successes,
            "failures": failures, "errors": errors,
            "passed": max(0, total - skipped - expected_failures - unexpected_successes - failures - errors),
            "successful_summary": bool(re.search(r"^OK(?:\s|$)", tail, re.MULTILINE)),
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


def quality_problems(counts, kind, minimum, minimum_files=0, platform_skip=False):
    """A framework's zero exit status is insufficient evidence of real passes."""
    problems = []
    allowed = 0
    if kind == "unittest":
        details = counts["skip_details"]
        if counts["skipped"] != len(details):
            problems.append("Unittest skipped summary does not match verbose skip identities/reasons")
        expected = {
            "id": "test_evidence.EvidenceTest.test_partly_anchored_windows_paths_are_rejected_before_execution",
            "reason": "Windows path syntax",
        }
        if platform_skip and sys.platform != "win32" and details == [expected]:
            allowed = 1
        if counts["skipped"] > allowed:
            problems.append("Unverified skips are forbidden; only the exact non-Windows syntax case is exempt")
        if counts["expected_failures"] or counts["unexpected_successes"]:
            problems.append("Expected failures and unexpected successes do not count as compatibility passes")
    if counts["total"] < minimum or counts["passed"] < minimum - allowed:
        problems.append("Actual passed test count is below the preserved baseline")
    if kind == "vitest" and counts["files_passed"] < minimum_files:
        problems.append("Passed Vitest file count is below the preserved baseline")
    if not counts["successful_summary"]:
        problems.append("Test framework did not report an entirely successful suite")
    return problems


class Run:
    def __init__(self, args):
        self.args = args
        self.directory = Path(args.report_dir).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.summary = {
            "format": 1, "status": "running", "started_at": now(),
            "scope": ("python-runtime" if args.python_only else
                      "offline-netns" if args.offline_netns else
                      "offline-netns-child" if args.netns_child else "full"),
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
        self.environment = dict(os.environ, RF_COMPAT_REPO_ROOT=str(REPO),
                                PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1",
                                PYTHONIOENCODING="utf-8", NO_COLOR="1")
        self.environment.pop("FORCE_COLOR", None)
        self.python = os.path.abspath(sys.executable)
        self.node = None

    def save(self):
        temporary = self.directory / "summary.json.tmp"
        temporary.write_text(
            json.dumps(self.summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        temporary.replace(self.directory / "summary.json")

    def prepare(self):
        if self.args.candidate_provenance:
            self.summary["source_origin"] = verify_candidate_provenance(self.args.candidate_provenance)
            self.summary["source_commit"] = None
            self.summary["source_status"] = "DIAGNOSTIC SOURCE COPY (uncommitted)"
        else:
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
            # The unchanged role.test.ts tries `py -3` before `python` on
            # Windows. Record its actual interpreter separately from this
            # runner's exact setup-python interpreter; never assume equality.
            command = [shutil.which("py"), "-3", "-c",
                       "import json,sys; print(json.dumps({'executable':sys.executable,'version':sys.version})); sys.exit(sys.version_info.major != 3)"]
            launcher = subprocess.run(
                command, cwd=REPO, env=self.environment, capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=5,
            )
            self.summary["legacy_wrapper_python_probe"] = {
                "command": command, "exit_code": launcher.returncode,
                "stdout": launcher.stdout, "stderr": launcher.stderr,
            }
            self.save()
            # The Windows launcher can otherwise choose an unrelated newer
            # installation despite setup-python and PATH. Constrain only this
            # run's descendants, then prove the unchanged wrapper will use
            # exactly the same executable as the direct Python regressions.
            selector = ".".join(map(str, sys.version_info[:2]))
            self.environment["PY_PYTHON3"] = selector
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
              platform_skip=False, minimum_files=0, privileged=False):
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
                    counts, kind, minimum, minimum_files, platform_skip,
                ))
            except Exception as error:
                record["problems"].append(str(error))
        record["finished_at"] = now()
        record["duration_seconds"] = round(time.monotonic() - started, 3)
        record["log_sha256"] = sha256(path)
        if record["status"] != "timed_out":
            record["status"] = "failed" if record["problems"] else "passed"
        self.save()
        print(name + ": " + record["status"], flush=True)
        return record

    def python_suite(self, directory, name, minimum, *, existing=False, timeout=60):
        command = [self.python, "-B", "-m", "unittest", "discover", "-s", directory,
                   "-p", name, "-v"]
        if existing and name == "test_reader.py":
            command = [self.python, "-B", "-c", READER_DIAGNOSTIC_RUNNER, directory, name]
        return self.stage(
            name.removesuffix(".py"),  # Python 3.9 is the declared lower bound.
            command,
            timeout, kind="unittest", minimum=minimum,
            platform_skip=existing and name == "test_evidence.py",
        )

    def runtime_additions(self, browser=True):
        self.python_suite(HERE, "test_reader_compat.py", 8)
        if browser:
            self.stage("browser_compat", [self.python, "-B", HERE / "browser_compat.py", "-v"],
                       90, kind="unittest", minimum=3)

    def run_profile(self):
        if self.args.diagnose_watchdog:
            run_watchdog_diagnosis(self)
            return
        if self.args.offline_netns:
            self.run_namespace()
            return
        if self.args.netns_child:
            self.runtime_additions()
            return
        if not self.args.python_only:
            self.stage(
                "existing_vitest",
                [self.node, REPO / "node_modules/vitest/vitest.mjs", "run",
                 "--configLoader", "runner",
                 *[str(ORIGINAL / name) for name in VITEST_FILES]],
                180, kind="vitest", minimum=309, minimum_files=6,
            )
        # Successful Vitest wrappers suppress Python stderr. Execute all four
        # suites directly to retain exact skip identities and enforce the same
        # strict compatibility gate on every platform. Each stays within 60 s.
        for name, minimum in PYTHON_SUITES:
            self.python_suite(ORIGINAL, name, minimum, existing=True)
        self.python_suite(HERE, "test_reader_compat.py", 8)
        self.python_suite(HERE, "test_core_without_node.py", 9)
        if not self.args.python_only:
            self.stage("browser_compat", [self.python, "-B", HERE / "browser_compat.py", "-v"],
                       90, kind="unittest", minimum=3)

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
        failed = self.summary["errors"] or any(
            stage["status"] != "passed" for stage in self.summary["stages"]
        )
        if not self.summary["stages"]:
            failed = True
            self.summary["errors"].append("No verification stage completed")
        self.summary["status"] = "failed" if failed else "passed"
        self.summary["finished_at"] = now()
        self.save()
        return 1 if failed else 0


"""Isolated diagnostic-only candidate; never apply to an actual checkout.

``apply_candidate(copy_root)`` patches three known diagnostic literals in a
disposable tracked-file copy. It refuses a directory containing ``.git`` and
plans every replacement before writing any file. It returns byte SHA-256s and
the complete unified diff; it does not run tests, extend deadlines, or retry.

The candidate is intentionally ordinary, GIL-enabled CPython code: its frame
references are owned Python objects and released before stack formatting/I/O.
It cannot diagnose a C call that holds the GIL forever. The unchanged external
60-second process deadline still rejects that run.
"""
import ast
import difflib
import hashlib
import json
from pathlib import Path


WATCHDOG_SOURCE = r'''import os as _rf_os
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
'''


ORIGINAL_REGRESSION_RUNNER = "\n".join([
    "import faulthandler, sys, unittest",
    "faulthandler.dump_traceback_later(30, repeat=True)",
    "try:",
    "    suite = unittest.defaultTestLoader.discover(sys.argv[1], pattern=sys.argv[2])",
    "    result = unittest.TextTestRunner(verbosity=2).run(suite)",
    "finally:",
    "    faulthandler.cancel_dump_traceback_later()",
    "sys.exit(0 if result.wasSuccessful() else 1)",
])

ORIGINAL_READER_RUNNER = '''import faulthandler, runpy, sys
faulthandler.dump_traceback_later(5)
script = sys.argv.pop(1)
runpy.run_path(script, run_name="__main__")
'''

ORIGINAL_DIAGNOSTIC_RUNNER = '''
import faulthandler, json, sys, time, unittest
class TimedResult(unittest.TextTestResult):
    def startTest(self, test):
        self.started = time.monotonic()
        self.stream.writeln('RF_TEST_START ' + json.dumps(test.id()))
        super().startTest(test)
    def stopTest(self, test):
        self.stream.writeln('RF_TEST_TIMING ' + json.dumps({
            'id': test.id(), 'seconds': round(time.monotonic() - self.started, 6)}))
        super().stopTest(test)
faulthandler.dump_traceback_later(30, repeat=True)
try:
    suite = unittest.defaultTestLoader.discover(sys.argv[1], pattern=sys.argv[2])
    result = unittest.TextTestRunner(verbosity=2, resultclass=TimedResult).run(suite)
finally:
    faulthandler.cancel_dump_traceback_later()
sys.exit(0 if result.wasSuccessful() else 1)
'''


def regression_runner():
    """Return the old Vitest wrapper with only its watchdog replaced."""
    source = ORIGINAL_REGRESSION_RUNNER.replace(
        "import faulthandler, sys, unittest", "import sys, unittest")
    source = source.replace("faulthandler.dump_traceback_later(30, repeat=True)",
                            "_rf_watchdog = _RFStackWatchdog(30, repeat=True).start()")
    source = source.replace("faulthandler.cancel_dump_traceback_later()",
                            "_rf_watchdog.close()")
    return WATCHDOG_SOURCE + "\n" + source


def diagnostic_runner():
    """Preserve every test-start/timing line and the original unittest status."""
    source = ORIGINAL_DIAGNOSTIC_RUNNER.replace(
        "import faulthandler, json, sys, time, unittest", "import json, sys, time, unittest")
    source = source.replace("faulthandler.dump_traceback_later(30, repeat=True)",
                            "_rf_watchdog = _RFStackWatchdog(30, repeat=True).start()")
    source = source.replace("faulthandler.cancel_dump_traceback_later()",
                            "_rf_watchdog.close()")
    return WATCHDOG_SOURCE + "\n" + source


def reader_runner():
    """Preserve one 5-second diagnostic and the existing runpy invocation."""
    return WATCHDOG_SOURCE + '''
import runpy, sys
_rf_watchdog = _RFStackWatchdog(5).start()
try:
    script = sys.argv.pop(1)
    runpy.run_path(script, run_name="__main__")
finally:
    _rf_watchdog.close()
'''


def _ts_literal(source):
    # JSON string literals are valid JS/TS and escape newlines/backslashes once.
    return "const regressionRunner = " + json.dumps(source, ensure_ascii=True)


def _python_assignment(source, name, original, replacement):
    """Replace exactly the known string assignment; reject drift before writing."""
    matches = [node for node in ast.parse(source).body if isinstance(node, ast.Assign)
               and any(isinstance(target, ast.Name) and target.id == name
                       for target in node.targets)]
    if len(matches) != 1 or ast.literal_eval(matches[0].value) != original:
        raise ValueError("Unexpected or duplicate diagnostic assignment: " + name)
    node = matches[0]
    lines = source.splitlines(keepends=True)
    start, end = sum(map(len, lines[:node.lineno - 1])), sum(map(len, lines[:node.end_lineno]))
    # Only these constants are replaced; surrounding imports, assertions and
    # process/timeouts are retained byte-for-byte after newline normalization.
    return source[:start] + name + " = " + repr(replacement) + "\n" + source[end:]


def _newline_style(raw, relative):
    if b"\r" in raw.replace(b"\r\n", b""):
        raise ValueError("Bare CR in " + relative)
    if b"\r\n" in raw and b"\n" in raw.replace(b"\r\n", b""):
        raise ValueError("Mixed newlines in " + relative)
    return b"\r\n" if b"\r\n" in raw else b"\n"


def candidate_changes(copy_root, include_child_watchdog=True):
    """Plan all bytes, hashes and diff without mutating anything."""
    root = Path(copy_root).resolve()
    prefix = "roles/requirement-flow/__test__/"
    paths = [prefix + "role.test.ts", prefix + "run_compat_matrix.py"]
    if include_child_watchdog:
        paths.append(prefix + "test_reader.py")
    changes = []
    for relative in paths:
        raw = (root / relative).read_bytes()
        newline = _newline_style(raw, relative)
        source = raw.replace(b"\r\n", b"\n").decode("utf-8")
        if relative.endswith("role.test.ts"):
            start = source.index("const regressionRunner = [\n")
            end = source.index("\n].join('\\n')", start) + len("\n].join('\\n')")
            old = source[start:end]
            expected = "const regressionRunner = [\n" + "\n".join(
                "  '" + line + "'," for line in ORIGINAL_REGRESSION_RUNNER.splitlines()) + "\n].join('\\n')"
            if old != expected or source.count("const regressionRunner = ") != 1:
                raise ValueError("Unexpected Vitest regressionRunner; refusing drift")
            changed = source[:start] + _ts_literal(regression_runner()) + source[end:]
        elif relative.endswith("test_reader.py"):
            changed = _python_assignment(source, "READER_RUNNER", ORIGINAL_READER_RUNNER, reader_runner())
        else:
            changed = _python_assignment(source, "READER_DIAGNOSTIC_RUNNER",
                                         ORIGINAL_DIAGNOSTIC_RUNNER, diagnostic_runner())
        after = changed.encode("utf-8").replace(b"\n", newline)
        changes.append({
            "path": relative,
            "before_sha256": hashlib.sha256(raw).hexdigest(),
            "after_sha256": hashlib.sha256(after).hexdigest(),
            "newline": "CRLF" if newline == b"\r\n" else "LF",
            "before_bytes": raw, "after_bytes": after,
            "diff": "".join(difflib.unified_diff(source.splitlines(keepends=True),
                changed.splitlines(keepends=True), fromfile="a/" + relative, tofile="b/" + relative)),
        })
    return changes


def apply_candidate(copy_root, include_child_watchdog=True, artifacts_dir=None):
    """Apply only to a disposable file copy, then return a serializable manifest.

    If ``artifacts_dir`` is supplied, also write candidate-patch.json and
    candidate.patch there. Defaults preserve the 5-second child diagnostic too;
    pass False for a controlled two-outer-watchdog comparison.
    """
    root = Path(copy_root).resolve()
    if (root / ".git").exists():
        raise ValueError("Refusing an actual checkout; use a disposable tracked-file copy")
    changes = candidate_changes(root, include_child_watchdog=include_child_watchdog)
    # Check *all* current bytes once more before the first write.
    for change in changes:
        if (root / change["path"]).read_bytes() != change["before_bytes"]:
            raise RuntimeError("Input changed while planning: " + change["path"])
    for change in changes:
        (root / change["path"]).write_bytes(change["after_bytes"])
    manifest = {
        "kind": "diagnostic-only-python-watchdog-candidate",
        "include_child_watchdog": include_child_watchdog,
        "external_deadlines_changed": False,
        "assertions_or_test_selection_changed": False,
        "files": [{key: value for key, value in change.items()
                   if key not in {"before_bytes", "after_bytes", "diff"}} for change in changes],
        "diff": "".join(change["diff"] for change in changes),
    }
    if artifacts_dir is not None:
        directory = Path(artifacts_dir)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "candidate-patch.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (directory / "candidate.patch").write_text(manifest["diff"], encoding="utf-8")
    return manifest


# Embedded into the additive compatibility runner; no existing source is edited.
def verify_candidate_provenance(path):
    path = Path(path).resolve()
    proof = json.loads(path.read_text(encoding='utf-8'))
    if proof.get('kind') != 'diagnostic-only-source-copy':
        raise AssertionError('Unrecognized candidate provenance')
    if Path(proof['source_root']).resolve() != REPO:
        raise AssertionError('Candidate provenance points to a different source directory')
    if not re.fullmatch(r'[0-9a-f]{40}', proof['base_commit']):
        raise AssertionError('Invalid candidate base commit')
    if sha256(Path(proof['patch_path'])) != proof['patch_sha256']:
        raise AssertionError('Candidate patch bytes no longer match the manifest')
    required = {name for name in source_inputs() if not name.startswith('compat-harness/')}
    if not proof['candidate_file_hashes'] or not required.issubset(proof['candidate_file_hashes']):
        raise AssertionError('Candidate manifest must cover every declared source input')
    for name, expected in proof['candidate_file_hashes'].items():
        target = REPO / name
        if not target.resolve().is_relative_to(REPO):
            raise AssertionError('Candidate input escapes the copy')
        if sha256(target) != expected:
            raise AssertionError('Candidate source does not match the manifest: ' + name)
    return {
        'kind': proof['kind'], 'base_commit': proof['base_commit'],
        'patch_sha256': proof['patch_sha256'], 'manifest_sha256': sha256(path),
        'verified_file_count': len(proof['candidate_file_hashes']),
        'note': 'Uncommitted patched copy; source_commit is deliberately null.'}


def run_watchdog_diagnosis(run):
    import difflib
    import tempfile

    run.summary['scope'] = 'watchdog-diagnosis'
    run.summary['interpretation'] = (
        'Candidate-only investigation; original compatibility gates remain separate. '
        'A passing candidate does not replace a failed baseline or apply this patch.')
    run.save()
    if os.name != 'nt':
        run.summary['local_diagnostic_only'] = True

    run.summary['standalone_crash_probe'] = {
        'status': 'not_run',
        'reason': 'Automatic safety review blocked the additional deliberate interpreter-crash probe. This investigation instead uses the existing real regression suite.'}
    run.save()

    candidate = Path(tempfile.mkdtemp(prefix='watchdog-candidate-', dir=run.directory))
    dependency_link = candidate / 'node_modules'
    archive_files = {}
    try:
        listing = subprocess.check_output(['git', 'ls-files', '-z'], cwd=REPO)
        names = set(listing.decode('utf-8').split('\0')) - {''}
        # A local review overlay may hold the same seven additive files outside Git.
        names.update(k for k in source_inputs() if not k.startswith('compat-harness/'))
        for name in sorted(names):
            src = REPO / name
            if not src.is_file():
                raise AssertionError('Missing tracked source: ' + name)
            if src.is_symlink():
                raise AssertionError('Unexpected tracked symlink in diagnostic copy: ' + name)
            dest = candidate / name
            if not dest.resolve().is_relative_to(candidate.resolve()):
                raise AssertionError('Source path escapes the diagnostic copy')
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            assert sha256(src) == sha256(dest), name
            archive_files[name] = sha256(src)
        # Run local overlays using exactly the files uploaded to the test branch.
        for name in ('run_compat_matrix.py', 'reader_compat_support.py',
                     'reader_compat_node_guard.cjs', 'test_reader_compat.py',
                     'test_core_without_node.py', 'browser_compat.py'):
            src = HERE / name
            dest = candidate / 'roles/requirement-flow/__test__' / name
            shutil.copy2(src, dest)
            archive_files[dest.relative_to(candidate).as_posix()] = sha256(src)

        changes = candidate_changes(candidate, include_child_watchdog=True)
        apply_candidate(candidate, include_child_watchdog=True, artifacts_dir=run.directory)
        modified = sorted(change['path'] for change in changes)
        allowed = sorted([
            'roles/requirement-flow/__test__/role.test.ts',
            'roles/requirement-flow/__test__/run_compat_matrix.py',
            'roles/requirement-flow/__test__/test_reader.py',
        ])
        if modified != allowed:
            raise AssertionError('Candidate must only replace the three diagnostic snippets')
        patch_parts = []
        candidate_hashes = dict(archive_files)
        for change in changes:
            name = change['path']
            before = change['before_bytes']
            after = change['after_bytes']
            if hashlib.sha256(before).hexdigest() != archive_files[name]:
                raise AssertionError('Candidate before-bytes mismatch: ' + name)
            patch_parts.extend(difflib.unified_diff(
                before.decode('utf-8').splitlines(keepends=True),
                after.decode('utf-8').splitlines(keepends=True),
                fromfile='a/' + name, tofile='b/' + name))
            candidate_hashes[name] = hashlib.sha256(after).hexdigest()
        for name, expected in candidate_hashes.items():
            if sha256(candidate / name) != expected:
                raise AssertionError('Unexpected copied-source change: ' + name)
        patch = run.directory / 'watchdog-candidate.patch'
        patch.write_text(''.join(patch_parts), encoding='utf-8', newline='')
        run.summary['candidate'] = {
            'base_commit': run.summary['source_commit'],
            'patch': patch.name, 'patch_sha256': sha256(patch),
            'modified_files': modified, 'copied_file_hashes': archive_files,
            'candidate_file_hashes': candidate_hashes,
            'note': 'Copies preserve actual checkout bytes, including Windows CRLF; only diagnostics are patched.'}
        provenance = run.directory / 'candidate-provenance.json'
        provenance.write_text(json.dumps({
            'kind': 'diagnostic-only-source-copy',
            'source_root': str(candidate), 'base_commit': run.summary['source_commit'],
            'patch_path': str(patch), 'patch_sha256': sha256(patch),
            'candidate_file_hashes': candidate_hashes,
        }, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        run.summary['candidate']['provenance_sha256'] = sha256(provenance)
        run.save()

        # A dependency directory link avoids reinstalling or changing the lockfile.
        # Windows directory junctions do not require symlink privileges.
        if os.name == 'nt':
            result = subprocess.run(
                ['cmd', '/d', '/c', 'mklink', '/J', str(dependency_link), str(REPO / 'node_modules')],
                capture_output=True, text=True, timeout=10)
            if result.returncode:
                raise RuntimeError('Cannot create candidate dependency junction: ' + result.stderr)
        else:
            dependency_link.symlink_to(REPO / 'node_modules', target_is_directory=True)
        if not (dependency_link / 'vitest/vitest.mjs').is_file():
            raise AssertionError('Candidate Vitest dependency is missing')

        old_root = run.environment['RF_COMPAT_REPO_ROOT']
        run.environment['RF_COMPAT_REPO_ROOT'] = str(candidate)
        report = run.directory / 'candidate-results'
        try:
            stage = run.stage('candidate_full_compatibility', [
                run.python, '-B', candidate / 'roles/requirement-flow/__test__/run_compat_matrix.py',
                '--report-dir', report, '--expected-node', run.args.expected_node,
                '--expected-python', run.args.expected_python,
                '--candidate-provenance', provenance,
            ], 660)
        finally:
            run.environment['RF_COMPAT_REPO_ROOT'] = old_root
        # The outer envelope covers all eight sequential stages; the original
        # Reader limit remains 60s in the child, and all original counts apply.
        child = json.loads((report / 'summary.json').read_text(encoding='utf-8'))
        if child['source_commit'] is not None or child['source_origin']['manifest_sha256'] != sha256(provenance):
            raise AssertionError('Candidate must not claim to be an unmodified Git commit')
        run.summary['candidate']['result'] = child['status']
        if len(child['stages']) != 8:
            raise AssertionError('Candidate did not execute all eight stages')
        reader = [s for s in child['stages'] if s['name'] == 'test_reader']
        if len(reader) != 1 or reader[0]['timeout_seconds'] != 60 or reader[0]['minimum_tests'] != 89:
            raise AssertionError('Candidate changed the Reader deadline or test-count gate')
        if child['inputs_changed']:
            raise AssertionError('Candidate inputs changed during tests')
        for name, expected in candidate_hashes.items():
            if sha256(candidate / name) != expected:
                raise AssertionError('Candidate execution changed source: ' + name)
        run.summary['candidate']['source_bytes_unchanged_after_run'] = True
        if child['status'] != 'passed' and stage['status'] == 'passed':
            raise AssertionError('Candidate exit status hid a failed stage')
        run.save()
    finally:
        if dependency_link.exists() or dependency_link.is_symlink():
            if os.name == 'nt':
                os.rmdir(dependency_link)
            else:
                dependency_link.unlink()
        shutil.rmtree(candidate)



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-dir", required=True)
    parser.add_argument("--expected-node", required=True)
    parser.add_argument("--expected-python", required=True)
    parser.add_argument("--candidate-provenance",
                        help="Validated manifest for a disposable patched copy, never a Git commit")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--diagnose-watchdog", action="store_true",
                      help="Run an isolated diagnostic-only candidate; preserve baseline results")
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


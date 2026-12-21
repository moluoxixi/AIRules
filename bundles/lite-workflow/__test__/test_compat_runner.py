"""Regression tests for the compatibility runner, not reader acceptance tests.

Simulate the Windows launcher boundary so the probe order can be checked on
all hosts, including the Python 3.9 minimum-runtime job.
"""
import ast
from io import StringIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import run_compat_matrix as matrix
from suite_workers import ProjectSuite, cases, partition


class GitLauncherTest(unittest.TestCase):
    def test_hosted_windows_uses_only_the_matching_installation(self):
        with tempfile.TemporaryDirectory() as base, mock.patch.object(subprocess, "run") as run:
            root = Path(base) / "Git"
            default = str(root / "cmd/git.exe")
            native = root / "mingw64/bin/git.exe"
            self.assertEqual(matrix.hosted_git(default, base), default)
            native.parent.mkdir(parents=True)
            native.touch()
            custom = str(root / "custom/git.exe")
            self.assertEqual(matrix.hosted_git(custom, base), custom)
            run.assert_not_called()
            ok = subprocess.CompletedProcess([], 0, b"same")
            run.return_value = ok
            self.assertEqual(matrix.hosted_git(default, base), str(native))
            self.assertEqual([c.args[0][0] for c in run.call_args_list], [default, str(native)] * 3)
            launcher = str(root / "bin/git.exe")
            self.assertEqual(matrix.hosted_git(launcher, base), str(native))
            for mismatch in (subprocess.CompletedProcess([], 1, b"same"),
                             subprocess.CompletedProcess([], 0, b"different")):
                for selected in (default, launcher):
                    run.side_effect = [ok, ok, ok, ok, ok, mismatch]
                    self.assertEqual(matrix.hosted_git(selected, base), selected)


class WindowsLauncherProbeTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        self.selector = ".".join(map(str, sys.version_info[:2]))
        with mock.patch.dict(os.environ, RF_COMPAT_PYTHON="other-python", RF_COMPAT_PYTHON_VERSION="3.99"):
            self.run = matrix.Run(SimpleNamespace(
                report_dir=self.base / "report", expected_node="20.19.0",
                expected_python=self.selector, python_only=False,
                offline_netns=False, netns_child=False,
            ))
            self.assertEqual(os.environ["RF_COMPAT_PYTHON"], "other-python")
            self.assertEqual(os.environ["RF_COMPAT_PYTHON_VERSION"], "3.99")
        self.run.environment.pop("PY_PYTHON3", None)
        self.node = str(self.base / "node.exe")
        self.launcher = str(self.base / "py.exe")
        self.calls = []
        self.launcher_available = True
        self.selected_timeout = False
        self.exit_code = 0
        self.selected_python = self.run.python
        self.fake_os = SimpleNamespace(name="nt", path=os.path, pathsep=os.pathsep)
        for patcher in (
            mock.patch.object(matrix, "os", self.fake_os),
            mock.patch.object(matrix, "command_output", side_effect=["commit", ""]),
            mock.patch.object(matrix, "source_inputs", return_value={}),
            mock.patch.object(matrix, "shutil", SimpleNamespace(which=self.which)),
            mock.patch.object(matrix, "subprocess", SimpleNamespace(run=self.probe)),
            mock.patch.object(matrix.importlib.metadata, "version", return_value="1.62.0"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def which(self, name):
        return {"node": self.node,
                "py": self.launcher if self.launcher_available else None}[name]

    def probe(self, command, **kwargs):
        self.assertEqual(kwargs["timeout"], 5)
        self.assertIs(kwargs["env"], self.run.environment)
        if command[0] == self.node:
            self.assertEqual(command, [self.node, "-p", "process.versions.node"])
            return subprocess.CompletedProcess(command, 0, "20.19.0\n", "node warning")
        self.assertEqual(command[:3], [self.launcher, "-3", "-c"])
        selector = kwargs["env"].get("PY_PYTHON3")
        self.calls.append(selector)  # Snapshot at launch, before the dict can change.
        if selector != self.selector or self.selected_timeout:
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return subprocess.CompletedProcess(command, self.exit_code, json.dumps({
            "executable": self.selected_python, "version": sys.version,
        }), "launcher diagnostic")

    def assert_single_selected_probe(self):
        self.assertEqual(self.calls, [self.selector])
        self.assertEqual(self.run.environment["PY_PYTHON3"], self.selector)
        self.assert_pinned_wrapper()

    def assert_pinned_wrapper(self):
        self.assertEqual(self.run.python, os.path.abspath(sys.executable))
        self.assertEqual(self.run.environment["RF_COMPAT_PYTHON"], self.run.python)
        self.assertEqual(self.run.environment["RF_COMPAT_PYTHON_VERSION"], self.selector)

    def test_pins_before_first_launcher_process(self):
        self.run.prepare()
        self.assert_single_selected_probe()
        probe = self.run.summary["selected_wrapper_python_probe"]
        self.assertEqual(probe["selector"], {"PY_PYTHON3": self.selector})
        self.assertEqual(probe["exit_code"], 0)
        self.assertEqual(json.loads(probe["stdout"])["executable"], self.run.python)
        self.assertEqual(probe["stderr"], "launcher diagnostic")
        self.assertEqual(self.run.summary["node_version_probe"]["stderr"], "node warning")
        saved = json.loads((self.run.directory / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["selected_wrapper_python_probe"], probe)
        self.assertNotIn("legacy_wrapper_python_probe", saved)

    def test_overrides_inherited_selector_without_mutating_parent(self):
        with mock.patch.dict(os.environ, {"PY_PYTHON3": "3.99"}):
            self.run.environment["PY_PYTHON3"] = os.environ["PY_PYTHON3"]
            self.run.prepare()
            self.assert_single_selected_probe()
            self.assertEqual(os.environ["PY_PYTHON3"], "3.99")

    def test_different_interpreter_still_fails(self):
        self.selected_python = str(self.base / "different-python.exe")
        with self.assertRaisesRegex(AssertionError, "different Python interpreter"):
            self.run.prepare()
        self.assert_single_selected_probe()

    def test_launcher_nonzero_still_fails(self):
        self.exit_code = 1
        with self.assertRaises(subprocess.CalledProcessError) as error:
            self.run.prepare()
        self.assertEqual(error.exception.returncode, 1)
        self.assert_single_selected_probe()
        self.assertEqual(self.run.summary["selected_wrapper_python_probe"]["exit_code"], 1)

    def test_selected_timeout_is_not_retried_or_relaxed(self):
        self.selected_timeout = True
        with self.assertRaises(subprocess.TimeoutExpired) as error:
            self.run.prepare()
        self.assertEqual(error.exception.timeout, 5)
        self.assert_single_selected_probe()

    def test_no_launcher_preserves_existing_fallback(self):
        self.launcher_available = False
        self.run.prepare()
        self.assert_pinned_wrapper()
        self.assertEqual(self.calls, [])
        self.assertNotIn("selected_wrapper_python_probe", self.run.summary)

    def test_non_windows_does_not_probe_launcher(self):
        self.fake_os.name = "posix"
        self.run.prepare()
        self.assert_pinned_wrapper()
        self.assertEqual(self.calls, [])
        self.assertNotIn("selected_wrapper_python_probe", self.run.summary)


class EvidenceGateTest(unittest.TestCase):
    def test_failing_subtests_do_not_count_as_separate_methods_or_pass_the_gate(self):
        log = ("test_ok (mod.Tests.test_ok) ... ok\n"
               "test_many (mod.Tests.test_many) ... \n"
               "  test_many (mod.Tests.test_many) (i=1) ... FAIL\n"
               "  test_many (mod.Tests.test_many) (i=2) ... FAIL\n"
               "  test_many (mod.Tests.test_many) (i=3) ... ERROR\n"
               "Ran 2 tests in 0.012s\n\nFAILED (failures=2, errors=1)\n")
        for summary in ("FAILED", "OK"):
            with self.subTest(summary=summary):
                counts = matrix.counts_from_log(log.replace("FAILED", summary), "unittest")
                self.assertEqual((counts["total"], counts["passed"]), (2, 1))
                self.assertEqual((counts["failures"], counts["errors"]), (2, 1))
                self.assertFalse(counts["successful_summary"])
                self.assertTrue(matrix.quality_problems(counts, "unittest", 1))

    def test_windows_cannot_pass_by_skipping_collector_interruption(self):
        counts = matrix.counts_from_log(
            "test_collector_interruption_preserves_partial_output_and_checks_as_incomplete "
            "(test_evidence.EvidenceTest) ... skipped 'POSIX signal delivery'\n"
            "Ran 25 tests in 1s\n\nOK (skipped=1)\n", "unittest",
        )
        minimum = dict(matrix.PYTHON_SUITES)["test_evidence.py"]
        with mock.patch.object(sys, "platform", "win32"):
            problems = matrix.quality_problems(counts, "unittest", minimum, suite="test_evidence")
        self.assertTrue(any("skips are forbidden" in problem for problem in problems))
        self.assertTrue(any("passed test count" in problem for problem in problems))


class WorkerProbe(unittest.TestCase):
    """Selected explicitly by the two worker tests, never by discovery."""

    def success(self):
        self.assertTrue(True)

    def failure(self):
        with self.subTest(sample=1):
            self.fail("expected fixture failure")

    def error(self):
        raise ValueError("expected fixture error")

    def skipped(self):
        self.skipTest("fixture skip")


class ProjectSuiteTest(unittest.TestCase):
    def test_windows_partitions_preserve_each_original_id_and_reject_substitutions(self):
        for filename in matrix.WINDOWS_PARTITIONS:
            name = filename[:-3]
            declared = matrix.declared_cases(name)
            seen = []
            for index in (0, 1):
                suite = partition(str(matrix.ORIGINAL), filename, index)
                self.assertTrue(any(isinstance(child, ProjectSuite) for child in suite))
                ids = [case.id() for case in cases(suite)]
                seen.extend(ids)
                label = f"{name}_part{index + 1}"
                counts = matrix.counts_from_log(
                    "".join(f"{key.split('.')[-1]} ({key}) ... ok\n" for key in ids)
                    + f"Ran {len(ids)} tests in 1s\n\nOK\n", "unittest")
                self.assertFalse(matrix.quality_problems(counts, "unittest", len(ids), suite=label))
                counts["passed_ids"][0] = ids[-1]
                self.assertTrue(matrix.quality_problems(counts, "unittest", len(ids), suite=label))
            self.assertCountEqual(seen, declared)
        with self.assertRaises(ValueError):
            partition(str(matrix.ORIGINAL), "test_atlas.py", 2)

    def test_workers_retain_errors_failures_skips_and_original_case_ids(self):
        cases = [WorkerProbe(name) for name in ("success", "failure", "error", "skipped")]
        log = StringIO()
        result = unittest.TextTestRunner(stream=log, verbosity=2).run(ProjectSuite(cases, 2))
        self.assertFalse(result.wasSuccessful())
        self.assertEqual(result.testsRun, 4)
        self.assertEqual([len(result.errors), len(result.failures), len(result.skipped)], [1, 1, 1])
        self.assertIn("expected fixture failure", log.getvalue())
        self.assertIn("expected fixture error", log.getvalue())
        self.assertEqual(result.skipped, [(cases[-1], "fixture skip")])

    def test_workers_reject_duplicate_case_ids(self):
        suite = ProjectSuite([WorkerProbe("success"), WorkerProbe("success")], 2)
        with self.assertRaisesRegex(ValueError, "Duplicate test identities"):
            unittest.TextTestRunner(stream=StringIO()).run(suite)


class ApplicabilityTest(unittest.TestCase):
    connect_count = 37
    missing = "Codex CLI 未安装，保留原生层待核验"
    mismatch = "此实测以 Codex CLI 0.177.3 为基线"
    directory = "目录句柄为 POSIX 专有"
    rename = "POSIX 独占重命名接口"
    busy = "macOS AT_NODELETEBUSY"

    def platform_skips(self, platform):
        skips = {} if platform == "darwin" else {name: self.busy for name in matrix.MACOS_BUSY}
        if platform == "win32":
            skips[matrix.POSIX_DIRECTORY] = self.directory
            skips[matrix.POSIX_RENAME] = self.rename
        return skips

    def log(self, skips, suite="test_lw_connect", *, legacy=False):
        # Synthesize Python 3.9 and 3.12 verbose output without importing or
        # executing the suite and without consulting the machine's real CLI.
        source = (matrix.ORIGINAL / (suite + ".py")).read_text(encoding="utf-8")
        cls = re.search(r"^class (\w+)\(unittest.TestCase\):", source, re.M)[1]
        methods = re.findall(r"^    def (test_\w+)\(", source, re.M)
        lines = []
        for method in methods:
            name = f"{suite}.{cls}.{method}"
            identity = f"{suite}.{cls}" if legacy else name
            status = f"skipped {skips[name]!r}" if name in skips else "ok"
            lines.append(f"{method} ({identity}) ... {status}")
        lines.append(f"Ran {len(methods)} tests in 0.012s\n\nOK" + (f" (skipped={len(skips)})" if skips else ""))
        return "\n".join(lines) + "\n"

    def evaluate(self, log, *, platform="linux", version="0.177.3", suite="test_lw_connect", returncode=0):
        env = {"PATH": "stage-path"}
        host = "nt" if platform == "win32" else "posix"
        executable = None if version is None else "isolated/codex"
        probe = subprocess.CompletedProcess([], returncode, f"codex-cli {version}\n", "")
        counts = matrix.counts_from_log(log, "unittest")
        with mock.patch.object(matrix, "os", SimpleNamespace(name=host)), \
                mock.patch.object(matrix, "sys", SimpleNamespace(platform=platform)), \
                mock.patch.object(matrix.shutil, "which", return_value=executable) as which, \
                mock.patch.object(matrix.subprocess, "run", return_value=probe) as run:
            problems = matrix.quality_problems(
                counts, "unittest", dict(matrix.PYTHON_SUITES)[suite + ".py"], suite=suite, environment=env,
            )
            if suite == "test_lw_connect":
                which.assert_called_once_with("codex", path=env["PATH"])
                if version is not None:
                    self.assertEqual(run.call_args.args[0], [executable, "--version"])
                    self.assertIs(run.call_args.kwargs["env"], env)
                else:
                    run.assert_not_called()
            else:
                which.assert_not_called()
        return counts, problems

    def test_applicable_counts_and_pending_distinguish_all_cli_and_platform_combinations(self):
        for platform in ("win32", "linux", "darwin"):
            for version, reason in (("0.177.3", None), ("0.178.0", self.mismatch), (None, self.missing)):
                with self.subTest(platform=platform, version=version):
                    skips = self.platform_skips(platform)
                    self.assertEqual(len(skips), {"win32": 5, "linux": 3, "darwin": 0}[platform])
                    if reason:
                        skips[matrix.NATIVE_CONNECT] = reason
                    log = self.log(skips, legacy=platform == "linux")
                    counts, problems = self.evaluate(log, platform=platform, version=version)
                    self.assertEqual(problems, [])
                    self.assertEqual(counts["total"], self.connect_count)
                    self.assertEqual(counts["passed"], self.connect_count - len(skips))
                    self.assertEqual(counts["minimum_passed"], counts["passed"])
                    self.assertEqual(counts["skipped"], len(skips))
                    self.assertEqual(counts["codex_probe"].get("observed_version"), version)
                    self.assertEqual(bool(counts.get("pending_verification")), bool(reason))
                    self.assertEqual(
                        {item["id"]: item["reason"] for item in counts.get("not_applicable", [])},
                        self.platform_skips(platform),
                    )
                    for item in counts.get("not_applicable", []) + counts.get("pending_verification", []):
                        self.assertEqual(item["platform"], platform)
                        self.assertEqual(item["os_name"], "nt" if platform == "win32" else "posix")
                        self.assertNotIn(item["id"], counts["passed_ids"])
                    if reason:
                        self.assertEqual(len(counts["pending_verification"]), 1)
                        self.assertEqual(counts["pending_verification"][0]["reason"], reason)
                        self.assertEqual(counts["pending_verification"][0]["id"], matrix.NATIVE_CONNECT)
                        self.assertNotIn(matrix.NATIVE_CONNECT, counts["passed_ids"])

    def test_windows_syntax_case_is_exempt_only_on_posix_and_only_for_its_exact_reason(self):
        suite = "test_evidence"
        for platform, reason, valid in (("linux", "Windows path syntax", True),
                                        ("darwin", "any text", False),
                                        ("win32", "Windows path syntax", False), ("win32", None, True)):
            with self.subTest(platform=platform, reason=reason):
                log = self.log({matrix.WINDOWS_PATHS: reason} if reason else {}, suite)
                counts, problems = self.evaluate(log, platform=platform, suite=suite)
                self.assertEqual(not problems, valid)
                if valid:
                    total = dict(matrix.PYTHON_SUITES)["test_evidence.py"]
                    self.assertEqual(counts["passed"], total - int(bool(reason)))
                    self.assertNotIn("pending_verification", counts)

    def test_wrong_platform_or_reason_or_unrelated_skip_cannot_be_exempted(self):
        other = "test_lw_connect.ConnectTests.test_rejects_links_in_root_config_and_file"
        for platform in ("win32", "linux", "darwin"):
            valid = self.platform_skips(platform)
            for name, reason in self.platform_skips("win32").items():
                # Change just one detail in an otherwise complete skip ledger.
                if name in valid:
                    missing = valid.copy()
                    del missing[name]
                    invalid = (missing, {**valid, name: reason + " "}, {**missing, other: reason})
                else:
                    invalid = ({**valid, name: reason},)
                for skips in invalid:
                    with self.subTest(platform=platform, skips=skips):
                        counts, problems = self.evaluate(self.log(skips), platform=platform)
                        self.assertTrue(any("skips are forbidden" in item for item in problems))
                        self.assertNotIn("not_applicable", counts)
        for platform, skips in (
            ("linux", {matrix.POSIX_DIRECTORY: self.directory}),
            ("win32", {matrix.POSIX_DIRECTORY: "unsupported here"}),
            ("win32", {other: self.directory}),
            ("win32", {matrix.POSIX_DIRECTORY: self.directory, other: "symlinks unavailable"}),
            ("linux", {matrix.NATIVE_CONNECT: "Codex CLI unavailable"}),
        ):
            with self.subTest(platform=platform, skips=skips):
                _, problems = self.evaluate(self.log({**self.platform_skips(platform), **skips}), platform=platform)
                self.assertTrue(any("skips are forbidden" in item for item in problems))
        _, problems = self.evaluate(self.log({matrix.POSIX_DIRECTORY: self.directory}),
                                    platform="win32", suite="test_evidence")
        self.assertTrue(problems)

    def test_cli_exceptions_require_consistent_probe_and_exact_baseline(self):
        for platform in ("win32", "linux", "darwin"):
            for version, reason in (("0.177.3", self.missing), ("0.177.3", self.mismatch),
                                    ("0.178.0", self.missing), ("0.178.0", self.mismatch.replace("3 ", "4 ")),
                                    ("0.178.0", None), (None, self.mismatch), (None, None)):
                with self.subTest(platform=platform, version=version, reason=reason):
                    skips = self.platform_skips(platform)
                    if reason:
                        skips[matrix.NATIVE_CONNECT] = reason
                    counts, problems = self.evaluate(self.log(skips), platform=platform, version=version)
                    self.assertTrue(any("skips are forbidden" in item for item in problems))
                    self.assertNotIn("pending_verification", counts)
        with self.assertRaisesRegex(ValueError, "Cannot verify Codex"):
            self.evaluate(self.log({matrix.NATIVE_CONNECT: self.mismatch}), version="unknown")
        with self.assertRaises(subprocess.CalledProcessError):
            self.evaluate(self.log({matrix.NATIVE_CONNECT: self.mismatch}), version="0.178.0", returncode=2)

    def test_missing_repeated_and_inconsistent_results_fail_even_with_eligible_skip(self):
        for platform in ("win32", "linux", "darwin"):
            with self.subTest(platform=platform):
                skips = {**self.platform_skips(platform), matrix.NATIVE_CONNECT: self.missing}
                log = self.log(skips, legacy=platform == "linux")
                first, second = [line for line in log.splitlines(keepends=True) if "... ok" in line][:2]
                for changed in (log.replace(first, ""), log.replace(first, second),
                                log.replace(f"Ran {self.connect_count}", f"Ran {self.connect_count - 1}"),
                                log.replace(f"skipped={len(skips)}", f"skipped={len(skips) + 1}"),
                                log.replace("... ok", "... skipped 'other'", 1),
                                log.replace("... ok", "... FAILED", 1)):
                    self.assertNotEqual(changed, log)
                    _, problems = self.evaluate(changed, platform=platform, version=None)
                    self.assertTrue(problems)

    def simulate_missing_cli_stage(self, exit_code=0):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        runner = matrix.Run(SimpleNamespace(
            report_dir=temp.name, expected_python="3.12", expected_node="20.19.0",
            python_only=True, offline_netns=False, netns_child=False,
        ))
        skips = {**self.platform_skips(sys.platform), matrix.NATIVE_CONNECT: self.missing}
        log = self.log(skips)

        def process(command, **kwargs):
            kwargs["stdout"].write(log.encode("utf-8"))
            return mock.Mock(returncode=exit_code, wait=mock.Mock(return_value=exit_code))

        with mock.patch.object(matrix.shutil, "which", return_value=None), \
                mock.patch.object(matrix.subprocess, "Popen", side_effect=process), \
                mock.patch.object(matrix, "clean_process_tree", return_value=[]), \
                mock.patch("reader_compat_support._WindowsProcessJob"), mock.patch("builtins.print"):
            minimum = dict(matrix.PYTHON_SUITES)["test_lw_connect.py"]
            record = runner.python_suite(matrix.ORIGINAL, "test_lw_connect.py", minimum, existing=True)
        return runner, record

    def test_ci_can_complete_with_explicit_native_gap_without_reporting_a_pass(self):
        runner, record = self.simulate_missing_cli_stage()
        self.assertEqual(record["status"], "pending_verification")
        self.assertEqual(record["minimum_tests"], self.connect_count)
        self.assertEqual(runner.finish(), 0)
        saved = json.loads((runner.directory / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["status"], "pending_verification")
        self.assertEqual(saved["pending_verification"][0]["reason"], self.missing)
        self.assertEqual(saved["pending_verification"][0]["platform"], sys.platform)

    def test_eligible_gap_never_cancels_nonzero_exit_or_another_failure(self):
        for exit_code, other in ((2, None), (0, "timed_out"), (0, "pending_verification")):
            runner, record = self.simulate_missing_cli_stage(exit_code)
            if exit_code:
                self.assertEqual(record["status"], "failed")
            else:
                runner.summary["stages"].append({"name": "test_reader", "status": other})
            self.assertEqual(runner.finish(), 1)
            self.assertEqual(runner.summary["status"], "failed")

    def test_source_manifest_detects_host_mapping_changes(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.object(matrix, "REPO", Path(root)), \
                mock.patch.object(matrix, "ORIGINAL", Path(root) / "tests"):
            path = Path(root) / "hosts/hosts.yaml"
            path.parent.mkdir()
            path.write_bytes(b"before")
            before = matrix.source_inputs()
            self.assertEqual(before["hosts/hosts.yaml"], matrix.sha256(path))
            path.write_bytes(b"after")
            self.assertNotEqual(before, matrix.source_inputs())


class PythonSuiteDeadlineTest(unittest.TestCase):
    def setUp(self):
        # Only dispatch is under test; stage is mocked before any suite runs.
        self.runner = matrix.Run.__new__(matrix.Run)
        self.runner.python = sys.executable
        self.runner.args = SimpleNamespace(
            offline_netns=False, netns_child=False, python_only=True,
        )

    def test_full_profile_minima_cover_the_declared_methods_and_all_vitest_files(self):
        self.runner.args.python_only = False
        self.runner.node = "node"
        with mock.patch.object(matrix, "os", SimpleNamespace(name="posix")), \
                mock.patch.object(self.runner, "stage") as stage:
            self.runner.run_profile()
        calls = {call.args[0]: call for call in stage.call_args_list}
        self.assertEqual(len(matrix.PYTHON_SUITES), 16)
        counts = dict(matrix.PYTHON_SUITES)
        self.assertEqual(counts["test_lifecycle.py"] + counts["test_archive.py"], 170)
        self.assertEqual(len(calls), len(matrix.PYTHON_SUITES) + 6)
        vitest = calls.pop("existing_vitest")
        self.assertEqual(vitest.args[2], 180)
        files = [p.name for p in matrix.ORIGINAL.glob("*.test.*") if p.is_file()]
        self.assertCountEqual(matrix.VITEST_FILES, files)
        self.assertEqual(vitest.kwargs, {"kind": "vitest", "minimum": 345, "minimum_files": len(files)})
        self.assertEqual([Path(name).name for name in vitest.args[1][-len(files):]], matrix.VITEST_FILES)
        declared_total = 0
        for name, call in calls.items():
            with self.subTest(suite=name):
                self.assertEqual(call.args[1][0], self.runner.python)
                directory = matrix.ORIGINAL if name + ".py" in dict(matrix.PYTHON_SUITES) else matrix.HERE
                source = ast.parse((directory / (name + ".py")).read_bytes())
                declared = sum(1 for node in ast.walk(source)
                               if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"))
                declared_total += declared
                self.assertEqual(call.kwargs["minimum"], declared)
        self.assertEqual(declared_total, 850)

    def test_groups_partition_every_file_and_keep_every_deadline(self):
        self.runner.args.python_only = False
        self.runner.node = "node"

        def commands(group):
            self.runner.args.group = group
            with mock.patch.object(matrix, "os", SimpleNamespace(name="posix")), \
                    mock.patch.object(self.runner, "stage") as stage:
                self.runner.run_profile()
            vitest, *python = stage.call_args_list
            self.assertEqual(vitest.args[0], "existing_vitest")
            self.assertEqual(vitest.args[2], 180)
            files = [Path(arg).name for arg in vitest.args[1] if ".test." in Path(arg).name]
            self.assertEqual(len(files), vitest.kwargs["minimum_files"])
            return files, vitest.kwargs["minimum"], python

        files, minimum, direct = commands("full")
        a, left, first = commands("reader")
        b, right, second = commands("workflow")
        self.assertFalse(set(a).intersection(b))
        self.assertCountEqual(a + b, files)
        self.assertEqual(left + right, minimum)
        self.assertCountEqual(first + second, direct)
        # The typed wrappers must name each direct suite exactly once.
        for paths, suites in ((a, matrix.READER_SUITES), (b, matrix.WORKFLOW_SUITES)):
            registered = [name for path in paths
                          for name in re.findall(r"'(test_[a-z_]+\.py)'",
                                                 (matrix.ORIGINAL / path).read_text(encoding="utf8"))]
            self.assertCountEqual(registered, [name for name, _ in suites])

        for group in ("reader", "workflow", "full"):
            self.runner.args.group = group
            with mock.patch.object(matrix, "os", SimpleNamespace(name="nt")), \
                    mock.patch.object(self.runner, "stage") as stage:
                self.runner.run_profile()
            batches = [c for c in stage.call_args_list if c.kwargs["kind"] == "vitest"]
            selected, expected, suites = matrix.GROUPS[group]
            paths = []
            for batch in batches:
                self.assertEqual(batch.args[2], 180)
                batch_paths = [Path(p).name for p in batch.args[1] if ".test." in Path(p).name]
                self.assertEqual(len(batch_paths), batch.kwargs["minimum_files"])
                paths.extend(batch_paths)
            self.assertCountEqual(paths, selected)
            extra = sum(name in matrix.WINDOWS_PARTITIONS for name, _ in suites)
            self.assertEqual(sum(c.kwargs["minimum"] for c in batches), expected + extra)

    def test_offline_child_keeps_both_browser_suites_and_runtime_check(self):
        self.runner.args.python_only = False
        self.runner.args.netns_child = True
        with mock.patch.object(self.runner, "stage") as stage:
            self.runner.run_profile()
        self.assertEqual([(c.args[0], c.kwargs["minimum"], c.args[2]) for c in stage.call_args_list],
                         [("test_reader_compat", 8, 60), ("browser_compat", 7, 90), ("browser_atlas", 42, 90)])

    def test_existing_suite_deadlines_match_each_platform_wrapper(self):
        for os_name, reader_timeout in (("nt", 90), ("posix", 60)):
            with self.subTest(platform=os_name), \
                    mock.patch.object(matrix, "os", SimpleNamespace(name=os_name)), \
                    mock.patch.object(self.runner, "stage") as stage:
                self.runner.run_profile()
                calls = {call.args[0]: call for call in stage.call_args_list}
                extra = len(matrix.WINDOWS_PARTITIONS) if os_name == "nt" else 0
                self.assertEqual(len(stage.call_args_list), len(matrix.PYTHON_SUITES) + 3 + extra)
                for name, minimum in matrix.PYTHON_SUITES:
                    with self.subTest(suite=name):
                        if os_name == "nt" and name in matrix.WINDOWS_PARTITIONS:
                            parts = [calls[f"{name[:-3]}_part{i + 1}"] for i in (0, 1)]
                            self.assertEqual(sum(c.kwargs["minimum"] for c in parts), minimum)
                            for index, part in enumerate(parts):
                                self.assertEqual(part.args[1], [self.runner.python, "-B",
                                                 matrix.ORIGINAL / "suite_workers.py", name, str(index)])
                                self.assertEqual(part.args[2], 60)
                            continue
                        call = calls[name.removesuffix(".py")]
                        self.assertEqual(call.args[2], reader_timeout if name == "test_reader.py" else 60)
                        self.assertEqual(call.kwargs, {
                            "kind": "unittest", "minimum": minimum,
                        })
                self.assertEqual(calls["test_reader"].args[1], [
                    self.runner.python, "-B", "-c", matrix.READER_DIAGNOSTIC_RUNNER,
                    matrix.ORIGINAL, "test_reader.py",
                ])
                for name, minimum in (("test_compat_runner", 26),
                                      ("test_reader_compat", 8), ("test_core_without_node", 9)):
                    self.assertEqual(calls[name].args[2], 60)
                    self.assertEqual(calls[name].kwargs, {
                        "kind": "unittest", "minimum": minimum,
                    })

    def test_new_suites_and_explicit_deadlines_keep_their_limits(self):
        for os_name in ("nt", "posix"):
            with self.subTest(platform=os_name), \
                    mock.patch.object(matrix, "os", SimpleNamespace(name=os_name)), \
                    mock.patch.object(self.runner, "stage") as stage:
                for name in ("test_reader.py", "test_reader_compat.py", "test_new_suite.py"):
                    with self.subTest(suite=name, existing=False):
                        stage.reset_mock()
                        self.runner.python_suite(matrix.HERE, name, 1)
                        stage.assert_called_once()
                        self.assertEqual(stage.call_args.args[2], 60)
                for existing in (False, True):
                    for name in ("test_reader.py", "test_new_suite.py"):
                        for timeout in (0, 17, 60):
                            with self.subTest(suite=name, existing=existing, timeout=timeout):
                                stage.reset_mock()
                                self.runner.python_suite(
                                    matrix.HERE, name, 1, existing=existing, timeout=timeout,
                                )
                                stage.assert_called_once()
                                self.assertEqual(stage.call_args.args[2], timeout)


if __name__ == "__main__":
    # Spawn workers must import the probe by its stable module name.
    unittest.main(module="test_compat_runner")

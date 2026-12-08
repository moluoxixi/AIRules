"""Regression tests for the compatibility runner, not reader acceptance tests.

Simulate the Windows launcher boundary so the probe order can be checked on
all hosts, including the Python 3.9 minimum-runtime job.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import run_compat_matrix as matrix


class WindowsLauncherProbeTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        self.selector = ".".join(map(str, sys.version_info[:2]))
        self.run = matrix.Run(SimpleNamespace(
            report_dir=self.base / "report", expected_node="20.19.0",
            expected_python=self.selector, python_only=False,
            offline_netns=False, netns_child=False,
        ))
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
        self.assertEqual(self.calls, [])
        self.assertNotIn("selected_wrapper_python_probe", self.run.summary)

    def test_non_windows_does_not_probe_launcher(self):
        self.fake_os.name = "posix"
        self.run.prepare()
        self.assertEqual(self.calls, [])
        self.assertNotIn("selected_wrapper_python_probe", self.run.summary)


class EvidenceGateTest(unittest.TestCase):
    def test_windows_cannot_pass_by_skipping_collector_interruption(self):
        counts = matrix.counts_from_log(
            "test_collector_interruption_preserves_partial_output_and_checks_as_incomplete "
            "(test_evidence.EvidenceTest) ... skipped 'POSIX signal delivery'\n"
            "Ran 25 tests in 1s\n\nOK (skipped=1)\n", "unittest",
        )
        minimum = dict(matrix.PYTHON_SUITES)["test_evidence.py"]
        with mock.patch.object(sys, "platform", "win32"):
            problems = matrix.quality_problems(counts, "unittest", minimum, platform_skip=True)
        self.assertTrue(any("skips are forbidden" in problem for problem in problems))
        self.assertTrue(any("passed test count" in problem for problem in problems))


class PythonSuiteDeadlineTest(unittest.TestCase):
    def setUp(self):
        # Only dispatch is under test; stage is mocked before any suite runs.
        self.runner = matrix.Run.__new__(matrix.Run)
        self.runner.python = sys.executable
        self.runner.args = SimpleNamespace(
            offline_netns=False, netns_child=False, python_only=True,
        )

    def test_existing_suite_deadlines_match_each_platform_wrapper(self):
        for os_name, reader_timeout in (("nt", 90), ("posix", 60)):
            with self.subTest(platform=os_name), \
                    mock.patch.object(matrix, "os", SimpleNamespace(name=os_name)), \
                    mock.patch.object(self.runner, "stage") as stage:
                self.runner.run_profile()
                calls = {call.args[0]: call for call in stage.call_args_list}
                self.assertEqual(len(stage.call_args_list), len(matrix.PYTHON_SUITES) + 3)
                for name, minimum in matrix.PYTHON_SUITES:
                    with self.subTest(suite=name):
                        call = calls[name.removesuffix(".py")]
                        self.assertEqual(call.args[2], reader_timeout if name == "test_reader.py" else 60)
                        self.assertEqual(call.kwargs, {
                            "kind": "unittest", "minimum": minimum,
                            "platform_skip": name == "test_evidence.py",
                        })
                self.assertEqual(calls["test_reader"].args[1], [
                    self.runner.python, "-B", "-c", matrix.READER_DIAGNOSTIC_RUNNER,
                    matrix.ORIGINAL, "test_reader.py",
                ])
                for name, minimum in (("test_compat_runner", 10),
                                      ("test_reader_compat", 8), ("test_core_without_node", 9)):
                    self.assertEqual(calls[name].args[2], 60)
                    self.assertEqual(calls[name].kwargs, {
                        "kind": "unittest", "minimum": minimum, "platform_skip": False,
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
    unittest.main()

"""Black-box execution receipts: facts and freshness, never business acceptance."""
import json
import os
from pathlib import Path
from runpy import run_path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "skills/requirement-flow/scripts/evidence.py"


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="requirement-flow-evidence-test-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / "真实项目"
        self.project.mkdir()
        self.source = self.project / "src"
        self.source.mkdir()
        (self.source / "main.py").write_text("value = 1\n", encoding="utf-8")
        self.output = self.project / ".requirements/evidence/run.json"

    def test_legacy_console_encoding_keeps_receipt_status_and_raw_child_bytes(self):
        for code, encoding in ((0, "cp1252"), (7, "utf-16")):
            # Latin-only text is representable on CP1252, yet its raw bytes are not UTF-8.
            output = f"Café-{code}.json"
            env = {**os.environ, "PYTHONIOENCODING": encoding + ":strict"}
            command = [sys.executable, "-B", str(SCRIPT)]
            child = f"import os;os.write(1,b'out\\xff');os.write(2,b'err\\x80');raise SystemExit({code})"
            run = subprocess.run([*command, "run", "--project", str(self.project), "--input", "src",
                                  "--output", output, "--", sys.executable, "-c", child], capture_output=True, env=env)
            self.assertEqual(run.returncode, int(code != 0), run.stderr)
            report = json.loads(run.stdout.decode("utf-8"))
            self.assertEqual(report["receipt"], output)
            self.assertEqual(report["execution"], "failed" if code else "succeeded")
            receipt = json.loads((self.project / output).read_text(encoding="utf8"))
            self.assertEqual(receipt["exit_code"], code)
            self.assertEqual((self.project / receipt["log"]["path"]).read_bytes(), b"out\xfferr\x80")
            check = subprocess.run([*command, "check", "--project", str(self.project), output],
                                   capture_output=True, env=env)
            self.assertEqual(check.returncode, run.returncode, check.stderr)
            self.assertEqual(json.loads(check.stdout.decode("utf-8")), report)
        failed = subprocess.run([*command, "check", "--project", str(self.project), "尚未生成.json"],
                                capture_output=True, env=env)
        self.assertEqual(failed.returncode, 2)
        self.assertTrue(json.loads(failed.stderr.decode("utf-8"))["error"])

    def cli(self, *arguments, windows_console=False):
        launcher = [sys.executable]
        if windows_console:
            # The CI stage starts in a process group that ignores Ctrl+C by default.
            launcher += ["-c", """import ctypes, runpy, signal, sys
if not ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False):
    raise ctypes.WinError()
signal.signal(signal.SIGINT, signal.default_int_handler)
sys.argv.pop(0)
runpy.run_path(sys.argv[0], run_name='__main__')
"""]
        return subprocess.run(
            [*launcher, str(SCRIPT), *map(str, arguments)],
            cwd=self.root, capture_output=True, text=True, timeout=20,
            creationflags=subprocess.CREATE_NEW_CONSOLE if windows_console else 0,
        )

    def run_command(self, code="print('ok')", *, inputs=("src",), output=None, extra=(), windows_console=False):
        arguments = ["run", "--project", self.project, "--output", output or self.output]
        for entry in inputs:
            arguments.extend(("--input", entry))
        return self.cli(*arguments, "--", sys.executable, "-c", code, *extra, windows_console=windows_console)

    def check(self, receipt=None, *, project=None):
        return self.cli("check", "--project", project or self.project, receipt or self.output)

    def report(self, result):
        self.assertTrue(result.stdout.strip(), result.stderr)
        return json.loads(result.stdout)

    def assert_current_success(self, result):
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        report = self.report(result)
        self.assertEqual(report["execution"], "succeeded")
        self.assertEqual(report["freshness"], "current")
        return report

    def assert_stale(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(self.report(result)["freshness"], ("stale", "changed_during_run"))

    def assert_no_acceptance_verdict(self, value):
        if isinstance(value, dict):
            self.assertTrue(set(value).isdisjoint({"passed", "business_pass", "ready_to_deliver"}), value)
            for child in value.values():
                self.assert_no_acceptance_verdict(child)
        elif isinstance(value, list):
            for child in value:
                self.assert_no_acceptance_verdict(child)

    def test_real_execution_preserves_arguments_cwd_and_both_output_streams(self):
        literal = "one argument; echo MUST_REMAIN_LITERAL"
        code = (
            "import os,sys; print(os.path.basename(os.getcwd()),sys.argv[1]); "
            "print('stderr captured',file=sys.stderr)"
        )
        self.assert_current_success(self.run_command(code, extra=(literal,)))
        receipt = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(receipt["command"][-1], literal)
        self.assertEqual(receipt["exit_code"], 0)
        log = (self.project / receipt["log"]["path"]).read_text(encoding="utf-8")
        self.assertIn("真实项目 " + literal, log)
        self.assertIn("stderr captured", log)
        self.assert_current_success(self.check())

    def test_receipt_and_output_survive_a_normal_git_handoff(self):
        (self.project / ".gitignore").write_text("*.log\n", encoding="utf-8")
        receipt = Path("docs/changes/evidence/run.json")
        self.assert_current_success(self.run_command(output=receipt))
        git = ["git", "-c", "core.autocrlf=false", "-c", f"core.hooksPath={self.root / 'no-hooks'}"]
        subprocess.run([*git, "init", "-q"], cwd=self.project, check=True)
        subprocess.run([*git, "add", "."], cwd=self.project, check=True)
        subprocess.run([*git, "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                        "-c", "commit.gpgsign=false", "commit", "-qm", "handoff"], cwd=self.project, check=True)
        checkout = self.root / "fresh checkout"
        subprocess.run([*git, "clone", "-q", str(self.project), str(checkout)], check=True)
        self.assert_current_success(self.check(receipt, project=checkout))

    def test_print_ok_and_empty_output_only_prove_command_execution(self):
        for index, code in enumerate(("print('ok')", "pass")):
            with self.subTest(code=code):
                output = self.project / f"receipts/{index}.json"
                result = self.run_command(code, output=output)
                self.assert_current_success(result)
                receipt = json.loads(output.read_text(encoding="utf-8"))
                self.assert_no_acceptance_verdict(self.report(result))
                self.assert_no_acceptance_verdict(receipt)
                self.assert_no_acceptance_verdict(self.report(self.check(output)))

    def test_nonzero_exit_remains_a_recorded_execution_failure(self):
        for code in (7, 130, 143):
            with self.subTest(exit_code=code):
                output = self.project / f"receipts/literal-{code}.json"
                result = self.run_command(f"print('expected failure'); raise SystemExit({code})", output=output)
                self.assertNotEqual(result.returncode, 0)
                report = self.report(result)
                self.assertEqual(report["execution"], "failed")
                self.assertEqual(report["freshness"], "current")
                receipt = json.loads(output.read_text(encoding="utf-8"))
                self.assertEqual(receipt["exit_code"], code)
                self.assertNotIn("interruption", receipt)
                checked = self.check(output)
                self.assertNotEqual(checked.returncode, 0)
                self.assertEqual(self.report(checked)["execution"], "failed")

    def test_collector_interruption_preserves_partial_output_and_checks_as_incomplete(self):
        windows = sys.platform == "win32"
        for name in (("SIGINT",) if windows else ("SIGINT", "SIGTERM")):
            with self.subTest(signal=name):
                output = self.project / f"receipts/{name}.json"
                if windows:
                    # The collector and its command share a console isolated from the CI runner.
                    code = """import ctypes, signal, sys, time
def interrupted(*_):
    print('final observation', flush=True)
    time.sleep(0.5)
    sys.exit(0)
signal.signal(signal.SIGINT, interrupted)
print('first observation', flush=True)
if not ctypes.windll.kernel32.GenerateConsoleCtrlEvent(0, 0):
    raise ctypes.WinError()
while True:
    time.sleep(0.02)
"""
                    recorded = self.run_command(code, output=output, windows_console=True)
                else:
                    code = ("import os,signal,sys,time; print('first observation', flush=True); "
                            f"signal.signal(signal.{name}, lambda *_: sys.exit('final observation')); "
                            f"os.kill(os.getppid(), signal.{name}); time.sleep(30)")
                    recorded = self.run_command(code, output=output)
                self.assertEqual(recorded.returncode, 1, recorded.stderr)
                self.assertEqual(self.report(recorded)["execution"], "interrupted")
                receipt = json.loads(output.read_text(encoding="utf-8"))
                self.assertEqual(receipt["interruption"], name)
                self.assertIsNone(receipt["exit_code"])
                log = self.project / receipt["log"]["path"]
                self.assertEqual(log.read_text(encoding="utf-8").splitlines(), ["first observation", "final observation"])
                checked = self.check(output)
                self.assertEqual(checked.returncode, 1, checked.stderr)
                self.assertEqual(self.report(checked)["execution"], "interrupted")
                self.assertEqual(self.report(checked)["freshness"], "current")
                log.write_text("edited", encoding="utf-8")
                self.assert_stale(self.check(output))

    def test_interrupt_at_child_launch_reaps_process_and_preserves_receipt(self):
        from types import SimpleNamespace

        run = run_path(str(SCRIPT))["run"]
        original = subprocess.Popen
        for sig in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=sig):
                prior = signal.getsignal(sig)
                children = []

                def launch(*args, **kwargs):
                    child = original(*args, **kwargs)
                    children.append(child)
                    signal.getsignal(sig)(sig, None)
                    return child

                receipt = self.project / f"launch-{sig.name}.json"
                args = SimpleNamespace(project=str(self.project), input=["src"], output=receipt.name,
                                       command=[sys.executable, "-c", "import time; time.sleep(10)"])
                try:
                    with patch.object(subprocess, "Popen", launch):
                        run(args, self.project)
                    self.assertIsNotNone(children[0].poll())
                finally:
                    for child in children:
                        if child.poll() is None:
                            child.kill()
                        child.wait(timeout=5)
                self.assertIs(signal.getsignal(sig), prior)
                record = json.loads(receipt.read_text(encoding="utf-8"))
                self.assertEqual((record["execution"], record["interruption"]), ("interrupted", sig.name))
                self.assertEqual(self.check(receipt).returncode, 1)

    def test_child_interrupted_without_a_signal_to_the_collector(self):
        windows = sys.platform == "win32"
        cases = (("SIGINT", (0xC000013A, -1073741510)),) if windows else (("SIGTERM", (-15,)), ("SIGKILL", (-9,)))
        for name, codes in cases:
            with self.subTest(signal=name):
                output = self.project / f"receipts/child-{name}.json"
                if windows:
                    result = self.run_command("print('partial result', flush=True); "
                                              "import ctypes; ctypes.windll.kernel32.ExitProcess(0xC000013A)", output=output)
                else:
                    # The grandchild holds the log open after terminating only its parent.
                    writer = ("import os, signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                              f"print('partial result', flush=True); os.kill(os.getppid(), signal.{name}); "
                              "time.sleep(0.5); print('late output', flush=True)")
                    result = self.run_command("import subprocess,sys,time; subprocess.Popen([sys.executable, '-c', sys.argv[1]]); "
                                              "time.sleep(10)", extra=(writer,), output=output)
                    time.sleep(0.6)
                self.assertEqual(result.returncode, 1, result.stderr)
                receipt = json.loads(output.read_text(encoding="utf-8"))
                self.assertIn(receipt["exit_code"], codes)
                log = self.project / receipt["log"]["path"]
                self.assertEqual(log.read_text(encoding="utf-8").splitlines(), ["partial result"])
                self.assertEqual(receipt["interruption"], name)
                self.assertEqual(self.report(result)["execution"], "interrupted")
                checked = self.report(self.check(output))
                self.assertEqual((checked["execution"], checked["freshness"]), ("interrupted", "current"))
                output.write_text(json.dumps({**receipt, "exit_code": 0}), encoding="utf-8")
                self.assertEqual(self.check(output).returncode, 2)
                # Previous collectors recorded a signalled child as failed.
                del receipt["interruption"]
                receipt["execution"] = "failed"
                output.write_text(json.dumps(receipt), encoding="utf-8")
                self.assertEqual(self.report(self.check(output))["execution"], "failed")

    def test_missing_executable_is_recorded_as_failure(self):
        result = self.cli(
            "run", "--project", self.project, "--output", self.output,
            "--input", "src", "--", self.project / "missing-executable",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.report(result)["execution"], "failed")
        self.assertTrue(self.output.is_file())
        checked = self.check()
        self.assertNotEqual(checked.returncode, 0)
        self.assertEqual(self.report(checked)["execution"], "failed")

    def test_shell_exit_preserves_exit_code_and_log_snapshot(self):
        for code, name in ((0, None), (7, None), (130, "SIGINT"), (137, "SIGKILL"), (143, "SIGTERM")):
            with self.subTest(exit_code=code):
                output = self.project / f"receipts/{code}.json"
                if sys.platform == "win32":
                    recorded = self.cli("run", "--project", self.project, "--output", output, "--input", "src",
                                        "--", "cmd.exe", "/d", "/c", f"echo partial result & exit /b {code}")
                else:
                    ready = f"ready-{code}"
                    writer = ("import sys,time,signal; from pathlib import Path; "
                              "signal.signal(signal.SIGINT, signal.SIG_IGN); signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                              f"print('partial result', flush=True); Path('{ready}').touch(); "
                              "time.sleep(0.5); print('late output', flush=True)")
                    foreground = ("import os,signal,time; from pathlib import Path\n"
                                  f"while not Path('{ready}').exists(): time.sleep(0.01)\n")
                    if name == "SIGINT":
                        foreground += "signal.signal(signal.SIGINT, signal.SIG_DFL)\n"
                    foreground += f"os.kill(os.getpid(), signal.{name})" if name else f"raise SystemExit({code})"
                    recorded = self.cli("run", "--project", self.project, "--output", output, "--input", "src",
                                        "--", "/bin/sh", "-c", '"$1" -c "$2" & "$1" -c "$3"; exit "$?"',
                                        "wrapper", sys.executable, writer, foreground)
                    time.sleep(0.6)
                self.assertEqual(recorded.returncode, int(code != 0), recorded.stderr)
                receipt = json.loads(output.read_text(encoding="utf-8"))
                self.assertEqual((receipt["execution"], receipt["exit_code"]), ("failed" if code else "succeeded", code))
                self.assertNotIn("interruption", receipt)
                log = (self.project / receipt["log"]["path"]).read_text(encoding="utf-8")
                self.assertIn("partial result", log)
                self.assertNotIn("late output", log)
                checked = self.check(output)
                self.assertEqual(checked.returncode, recorded.returncode)
                self.assertEqual(self.report(checked)["freshness"], "current")

    def test_check_only_inspects_saved_facts_without_reexecuting_the_command(self):
        code = (
            "from pathlib import Path; p=Path('execution-count'); "
            "p.write_text(str(int(p.read_text())+1) if p.exists() else '1')"
        )
        self.assert_current_success(self.run_command(code))
        self.assert_current_success(self.check())
        self.assertEqual((self.project / "execution-count").read_text(), "1")

    def test_completed_command_publishes_a_bounded_snapshot_and_leaves_background_service_running(self):
        size = 2 * 1024 * 1024 + 17
        writer = f"""from pathlib import Path
import sys, time
sys.stdout.buffer.write(b'x' * {size})
sys.stdout.buffer.flush()
Path('ready').touch()
for _ in range(500):
    if Path('continue').exists():
        print('late output', flush=True)
        Path('finished').touch()
        break
    time.sleep(0.02)
"""
        command = """from pathlib import Path
import subprocess, sys, time
subprocess.Popen([sys.executable, '-c', sys.argv[1]], stdout=sys.stdout, stderr=sys.stderr)
while not Path('ready').exists(): time.sleep(0.02)
"""
        output = self.source / "run.json"
        environment = {name: str(self.source) for name in ("TMPDIR", "TEMP", "TMP")}
        with patch.dict(os.environ, environment):
            try:
                recorded = self.run_command(command, output=output, extra=(writer,))
                while_running = self.check(output)
            finally:
                (self.project / "continue").touch()
        for _ in range(250):
            if (self.project / "finished").exists():
                break
            time.sleep(0.02)
        self.assertTrue((self.project / "finished").is_file(), "The background service should finish its own work")
        self.assert_current_success(recorded)
        self.assert_current_success(while_running)
        self.assert_current_success(self.check(output))
        receipt = json.loads(output.read_text(encoding="utf-8"))
        log = self.project / receipt["log"]["path"]
        self.assertEqual(log.stat().st_size, size)
        self.assertEqual(log.read_bytes(), b'x' * size)

    def test_uncommitted_content_changes_invalidate_the_receipt(self):
        self.assert_current_success(self.run_command())
        (self.source / "main.py").write_text("value = 2\n", encoding="utf-8")
        self.assert_stale(self.check())

    def test_new_directory_member_invalidates_the_receipt(self):
        self.assert_current_success(self.run_command())
        (self.source / "new.py").write_text("new = True\n", encoding="utf-8")
        self.assert_stale(self.check())

    def test_deleted_directory_member_invalidates_the_receipt(self):
        self.assert_current_success(self.run_command())
        (self.source / "main.py").unlink()
        self.assert_stale(self.check())

    def test_multiple_explicit_inputs_are_all_bound(self):
        configuration = self.project / "settings.json"
        configuration.write_text('{"enabled": true}\n', encoding="utf-8")
        self.assert_current_success(self.run_command(inputs=("src", "settings.json")))
        configuration.write_text('{"enabled": false}\n', encoding="utf-8")
        self.assert_stale(self.check())

    def test_changed_log_invalidates_the_receipt(self):
        self.assert_current_success(self.run_command())
        receipt = json.loads(self.output.read_text(encoding="utf-8"))
        (self.project / receipt["log"]["path"]).write_text("different output\n", encoding="utf-8")
        self.assert_stale(self.check())

    def test_missing_log_invalidates_the_receipt(self):
        self.assert_current_success(self.run_command())
        receipt = json.loads(self.output.read_text(encoding="utf-8"))
        (self.project / receipt["log"]["path"]).unlink()
        self.assert_stale(self.check())

    def test_new_symlink_cannot_reuse_an_old_receipt(self):
        self.assert_current_success(self.run_command())
        original = self.source / "main.py"
        contents = original.read_bytes()
        outside = self.root / "replacement.py"
        outside.write_bytes(contents)
        original.unlink()
        try:
            original.symlink_to(outside)
        except OSError as error:
            self.skipTest(f"Symlinks unavailable: {error}")
        self.assert_stale(self.check())

    def test_command_modifying_its_own_input_cannot_produce_current_evidence(self):
        code = "from pathlib import Path; Path('src/main.py').write_text('value = 3\\n'); print('ok')"
        result = self.run_command(code)
        self.assertNotEqual(result.returncode, 0)
        report = self.report(result)
        self.assertEqual(report["execution"], "succeeded")
        self.assertEqual(report["freshness"], "changed_during_run")
        self.assert_stale(self.check())

    def test_input_changed_then_restored_during_execution_still_requires_rerun(self):
        code = (
            "from pathlib import Path; p=Path('src/main.py'); original=p.read_bytes(); "
            "p.write_bytes(b'temporary content'); p.write_bytes(original); print('ok')"
        )
        result = self.run_command(code)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.report(result)["freshness"], "changed_during_run")
        self.assertEqual((self.source / "main.py").read_text(encoding="utf-8"), "value = 1\n")
        self.assert_stale(self.check())

    def test_declared_inputs_are_required_before_command_execution(self):
        code = "from pathlib import Path; Path('must-not-run').write_text('ran')"
        empty = self.project / "empty"
        empty.mkdir()
        for inputs in ((), ("missing",), ("empty",)):
            with self.subTest(inputs=inputs):
                result = self.run_command(code, inputs=inputs)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.project / "must-not-run").exists())
                self.assertFalse(self.output.exists())

    def test_paths_outside_project_are_rejected_before_execution(self):
        outside = self.root / "outside.txt"
        outside.write_text("outside\n", encoding="utf-8")
        code = "from pathlib import Path; Path('must-not-run').write_text('ran')"
        for inputs, output in (((outside,), self.output), (("src",), self.root / "receipt.json")):
            with self.subTest(inputs=inputs, output=output):
                result = self.run_command(code, inputs=inputs, output=output)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.project / "must-not-run").exists())
                self.assertFalse(output.exists())
        self.assertEqual(outside.read_text(encoding="utf-8"), "outside\n")

    @unittest.skipUnless(sys.platform == "win32", "Windows path syntax")
    def test_partly_anchored_windows_paths_are_rejected_before_execution(self):
        code = "from pathlib import Path; Path('must-not-run').touch()"
        for name in (r"\outside\run.json", "D:outside/run.json", "reports/D:outside/run.json"):
            with self.subTest(path=name):
                result = self.run_command(code, output=name)
                self.assertEqual(result.returncode, 2)
                self.assertIn("project-relative", json.loads(result.stderr)["error"])
                self.assertFalse((self.project / "must-not-run").exists())

    def test_symlink_input_and_output_parent_are_rejected(self):
        alias = self.project / "alias"
        output_alias = self.project / "linked-output"
        destination = self.root / "external-output"
        destination.mkdir()
        try:
            alias.symlink_to(self.source, target_is_directory=True)
            output_alias.symlink_to(destination, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"Symlinks unavailable: {error}")
        code = "from pathlib import Path; Path('must-not-run').write_text('ran')"
        for inputs, output in ((("alias",), self.output), (("src",), output_alias / "receipt.json")):
            with self.subTest(inputs=inputs, output=output):
                result = self.run_command(code, inputs=inputs, output=output)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.project / "must-not-run").exists())
                self.assertFalse(output.exists())

    def test_symlink_inside_a_directory_is_rejected(self):
        target = self.root / "outside.txt"
        target.write_text("outside\n", encoding="utf-8")
        try:
            (self.source / "link.txt").symlink_to(target)
        except OSError as error:
            self.skipTest(f"Symlinks unavailable: {error}")
        result = self.run_command()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.output.exists())

    def test_existing_receipt_or_companion_log_is_never_overwritten(self):
        code = "from pathlib import Path; Path('must-not-run').write_text('ran')"
        self.output.parent.mkdir(parents=True)
        self.output.write_bytes(b"user owned receipt")
        result = self.run_command(code)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.output.read_bytes(), b"user owned receipt")
        self.assertFalse((self.project / "must-not-run").exists())
        self.output.unlink()
        companion = self.output.with_name(self.output.name + ".output.txt")
        companion.write_bytes(b"user owned log")
        result = self.run_command(code)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(companion.read_bytes(), b"user owned log")
        self.assertFalse(self.output.exists())
        self.assertFalse((self.project / "must-not-run").exists())

    def test_receipt_and_log_are_excluded_when_project_root_is_an_input(self):
        self.assert_current_success(self.run_command(inputs=(".",)))
        self.assert_current_success(self.check())
        (self.source / "main.py").write_text("value = 4\n", encoding="utf-8")
        self.assert_stale(self.check())

    def test_temp_and_receipt_inside_inputs_do_not_mask_real_file_or_directory_changes(self):
        scratch = self.source / "temp"
        scratch.mkdir()
        environment = {name: str(scratch) for name in ("TMPDIR", "TEMP", "TMP")}
        with patch.dict(os.environ, environment):
            for name, code, changed in (
                    ("untouched", "print('ok')", False),
                    ("transient", "from pathlib import Path; p=Path('src/temp/user'); p.touch(); p.unlink()", True),
                    ("source", "from pathlib import Path; Path('src/main.py').write_text('new value')", True)):
                with self.subTest(name=name):
                    output = scratch / (name + ".json")
                    recorded = self.run_command(code, inputs=(".",), output=output)
                    if changed:
                        self.assertEqual(self.report(recorded)["freshness"], "changed_during_run")
                        self.assert_stale(self.check(output))
                    else:
                        self.assert_current_success(recorded)
                        self.assert_current_success(self.check(output))

    def test_check_rejects_a_receipt_outside_the_declared_project(self):
        self.assert_current_success(self.run_command())
        other = self.root / "different-project"
        other.mkdir()
        self.assertNotEqual(self.check(project=other).returncode, 0)


if __name__ == "__main__":
    unittest.main()

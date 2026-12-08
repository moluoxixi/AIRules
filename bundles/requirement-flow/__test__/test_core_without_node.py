"""RF's documented Python-only boundary, exercised with no runtime on PATH.

Run from the repository with:
    python -B -m unittest discover -s bundles/requirement-flow/__test__ \
        -p test_core_without_node.py -v

For a review-only overlay, set RF_COMPAT_REPO_ROOT to the unchanged checkout.
This does not claim Ponytail setup/doctor or its hooks work without Node: those
commands intentionally execute the official plugin's JavaScript configuration.
The supported boundary is RF material, Python evidence run/check, and side-effect
free imports. The existing evidence/Ponytail/reader suites remain mandatory.
"""

import hashlib
import inspect
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from reader_compat_support import audit_process_arguments


REPO = Path(os.environ.get("RF_COMPAT_REPO_ROOT", Path(__file__).resolve().parents[3])).resolve()
SKILL = REPO / "bundles/requirement-flow/skills/requirement-flow"
EVIDENCE = SKILL / "scripts/evidence.py"
PYTHON = str(Path(sys.executable).resolve())
TIMEOUT = 20  # Same per-command bound as the existing test_evidence.py suite.
RUNTIMES = ("node", "nodejs", "npm", "npx", "pnpm", "yarn", "corepack", "bun", "deno")

# This guard is injected into every ordinary Python child through PYTHONPATH.
# A denied attempt is logged before raising, so application code cannot turn a
# caught dependency failure into a false pass. It is a regression-test probe,
# not a security sandbox for adversarial native code.
GUARD = r'''
import json
import os
from pathlib import Path
import sys

_log = Path(os.environ["RF_CORE_AUDIT_LOG"])
_python = os.path.normcase(str(Path(os.environ["RF_CORE_PYTHON"]).resolve()))

def _record(kind, **values):
    with _log.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(dict(kind=kind, pid=os.getpid(), **values), ensure_ascii=False) + "\n")

def _deny(event, detail):
    _record("denied", event=event, detail=str(detail))
    raise PermissionError("RF core no-Node/no-network guard: " + event)

def _audit(event, args):
    if event == "subprocess.Popen":
        try:
            executable, argv = audit_process_arguments(args[0], args[1])
        except (OSError, TypeError, ValueError) as error:
            _deny(event, "invalid child command: " + str(error))
        _record("spawn", executable=executable, argv=argv)
        candidate = os.path.normcase(str(Path(executable).resolve()))
        if candidate != _python:
            _deny(event, executable)
    elif event in ("os.system", "os.exec", "os.posix_spawn", "os.spawn"):
        _deny(event, args)
    elif event in ("socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
                   "socket.gethostbyaddr", "socket.sendto"):
        _deny(event, args)

sys.addaudithook(_audit)
_record("guard_started", executable=sys.executable)
'''
# Embed the same self-contained normalizer. Child processes still load only a
# standard-library sitecustomize, even with an otherwise empty PATH/PYTHONPATH.
GUARD = inspect.getsource(audit_process_arguments) + "\n" + GUARD


class CoreWithoutNodeTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="rf-core-no-node-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / "旧项目 中文 #50%"
        self.project.mkdir()
        self.source = self.project / "src"
        self.source.mkdir()
        (self.source / "main.py").write_bytes(b"value = 1\r\n")
        self.legacy = self.project / ".requirements/rules/index.md"
        self.legacy.parent.mkdir(parents=True)
        self.legacy.write_bytes("\ufeff# 现行业务\r\n原材料保持原样。\r\n".encode("utf-8"))
        self.handoff = self.project / "docs/changes/旧交接.md"
        self.handoff.parent.mkdir(parents=True)
        self.handoff.write_text("# 接手记录\n已有证据不能自动代表当前输入。\n", encoding="utf-8")
        (self.project / "package.json").write_text('{"type":"module"}\n', encoding="utf-8")
        self.pristine = self._files(self.project)
        self.receipt = Path("docs/evidence/本轮.json")
        self.guard_dir = self.root / "guard"
        self.guard_dir.mkdir()
        (self.guard_dir / "sitecustomize.py").write_text(GUARD, encoding="utf-8")
        self.no_programs = self.root / "empty-path"
        self.no_programs.mkdir()
        self.audit_log = self.root / "audit.jsonl"
        self.environment = dict(os.environ)
        self.environment.update({
            "PATH": str(self.no_programs),
            "PYTHONPATH": str(self.guard_dir),
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
            "NoDefaultCurrentDirectoryInExePath": "1",
            "RF_CORE_AUDIT_LOG": str(self.audit_log),
            "RF_CORE_PYTHON": PYTHON,
        })
        self.assertTrue(EVIDENCE.is_file(), str(EVIDENCE))
        self.assertFalse((self.project / "node_modules").exists())
        probe = self._python(
            "import json,shutil; print(json.dumps({name:shutil.which(name) "
            "for name in " + repr(RUNTIMES) + "}))"
        )
        self.assertEqual(probe.returncode, 0, probe.stderr)
        self.assertEqual(json.loads(probe.stdout), dict.fromkeys(RUNTIMES))

    @staticmethod
    def _files(root):
        return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in root.rglob("*") if path.is_file()}

    def _audit(self):
        if not self.audit_log.exists():
            return []
        return [json.loads(line) for line in self.audit_log.read_text(encoding="utf-8").splitlines()]

    def _invoke(self, arguments, *, permit_denials=False):
        offset = len(self._audit())
        result = subprocess.run(
            [PYTHON, "-B", *map(str, arguments)], cwd=self.root,
            env=self.environment, capture_output=True, text=True,
            encoding="utf-8", timeout=TIMEOUT, check=False,
        )
        entries = self._audit()[offset:]
        self.assertTrue(any(row["kind"] == "guard_started" for row in entries),
                        "sitecustomize guard did not load: " + result.stderr)
        if not permit_denials:
            self.assertEqual([row for row in entries if row["kind"] == "denied"], [],
                             "A forbidden runtime/network attempt was caught by the program")
            self.assertEqual(
                sum(row["kind"] == "guard_started" for row in entries),
                1 + sum(row["kind"] == "spawn" for row in entries),
                "A Python child escaped the inherited audit guard",
            )
        return result

    def _python(self, code, *, permit_denials=False):
        return self._invoke(["-c", code], permit_denials=permit_denials)

    def _run(self, code="print('业务证据执行成功')", *, output=None, extra=()):
        return self._invoke([
            EVIDENCE, "run", "--project", self.project, "--output", output or self.receipt,
            "--input", "src", "--input", ".requirements/rules", "--input", self.handoff.relative_to(self.project),
            "--", PYTHON, "-B", "-c", code, *extra,
        ])

    def _check(self, *, output=None, project=None):
        return self._invoke([EVIDENCE, "check", "--project", project or self.project, output or self.receipt])

    def _report(self, result, *, execution="succeeded", freshness="current", code=0):
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["execution"], execution, report)
        self.assertEqual(report["freshness"], freshness, report)
        self._no_acceptance_claim(report)
        return report

    def _no_acceptance_claim(self, value):
        if isinstance(value, dict):
            self.assertTrue(set(value).isdisjoint({"passed", "business_pass", "ready_to_deliver"}), value)
            for child in value.values():
                self._no_acceptance_claim(child)
        elif isinstance(value, list):
            for child in value:
                self._no_acceptance_claim(child)

    def test_guard_records_caught_runtime_and_network_attempts(self):
        code = (
            "import os,socket,subprocess,sys\n"
            "from sitecustomize import audit_process_arguments\n"
            "if os.name == 'nt':\n"
            " fixture = " + repr(["C:\\中文 路径\\python.exe", "a \"quoted\" value", "", "尾部\\"]) + "\n"
            " serialized = subprocess.list2cmdline(fixture)\n"
            " assert audit_process_arguments(None,serialized) == (fixture[0],fixture)\n"
            " assert audit_process_arguments('node',serialized)[0] == 'node'\n"
            " for invalid in ('', '   ', '\\x00', ' ' + serialized):\n"
            "  try: audit_process_arguments(None,invalid)\n"
            "  except (OSError,ValueError): pass\n"
            "  else: raise AssertionError('Malformed Windows command was accepted')\n"
            "for action in (lambda: subprocess.run(['node','--version']), "
            "lambda: subprocess.run([sys.executable,'-c','pass'], executable='node'), "
            "lambda: socket.create_connection(('192.0.2.1',443),timeout=1)):\n"
            " try: action()\n"
            " except (OSError,PermissionError): pass\n"
            "print('all attempts caught')\n"
        )
        offset = len(self._audit())
        result = self._python(code, permit_denials=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        denied = [row for row in self._audit()[offset:] if row["kind"] == "denied"]
        self.assertEqual(len(denied), 3, denied)
        self.assertEqual(denied[0]["event"], "subprocess.Popen")
        self.assertEqual(denied[0]["detail"], "node")
        self.assertEqual(denied[1]["event"], "subprocess.Popen")
        self.assertEqual(denied[1]["detail"], "node")
        self.assertIn(denied[2]["event"], ("socket.getaddrinfo", "socket.connect"))

    def test_core_imports_and_material_reads_have_no_process_or_network_side_effect(self):
        code = (
            "import importlib.util,json,pathlib\n"
            "root=pathlib.Path(" + repr(str(SKILL)) + ")\n"
            "for name in ('evidence','ponytail'):\n"
            " spec=importlib.util.spec_from_file_location('rf_'+name,root/'scripts'/(name+'.py'))\n"
            " module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)\n"
            "for name in ('SKILL.md','references/business.md','references/work.md','references/verification.md'):\n"
            " assert (root/name).read_text(encoding='utf-8').strip(), name\n"
            "print(json.dumps({'imported':['evidence','ponytail'],'material_count':4}))\n"
        )
        offset = len(self._audit())
        result = self._python(code)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"imported": ["evidence", "ponytail"], "material_count": 4})
        self.assertFalse(any(row["kind"] == "spawn" for row in self._audit()[offset:]))

    def test_real_evidence_execution_preserves_chinese_arguments_cwd_and_output(self):
        literal = "中文 参数; echo MUST_REMAIN_LITERAL"
        code = "import os,sys; print(os.path.basename(os.getcwd()),sys.argv[1]); print('错误流原文',file=sys.stderr)"
        self._report(self._run(code, extra=(literal,)))
        receipt = json.loads((self.project / self.receipt).read_text(encoding="utf-8"))
        self.assertEqual(receipt["command"][-1], literal)
        self.assertEqual(receipt["exit_code"], 0)
        self._no_acceptance_claim(receipt)
        log = (self.project / receipt["log"]["path"]).read_text(encoding="utf-8")
        self.assertIn(self.project.name + " " + literal, log)
        self.assertIn("错误流原文", log)
        self._report(self._check())
        for name, checksum in self.pristine.items():
            self.assertEqual(self._files(self.project)[name], checksum, name)
        added = set(self._files(self.project)) - set(self.pristine)
        self.assertEqual(added, {self.receipt.as_posix(), self.receipt.as_posix() + ".output.txt"})

    def test_check_does_not_execute_again_and_detects_changed_legacy_material(self):
        code = "from pathlib import Path; p=Path('execution-count'); p.write_text(str(int(p.read_text())+1) if p.exists() else '1')"
        self._report(self._run(code))
        self._report(self._check())
        self.assertEqual((self.project / "execution-count").read_text(encoding="utf-8"), "1")
        self.legacy.write_bytes(self.legacy.read_bytes() + "\r\n新增业务条件。\r\n".encode("utf-8"))
        self._report(self._check(), freshness="stale", code=1)
        self.assertEqual((self.project / "execution-count").read_text(encoding="utf-8"), "1")

    def test_copied_project_handoff_keeps_relative_receipt_verifiable(self):
        self._report(self._run())
        before = self._files(self.project)
        checkout = self.root / "接手目录 空格 #20%"
        shutil.copytree(self.project, checkout, copy_function=shutil.copy2)
        self._report(self._check(project=checkout))
        self.assertEqual(self._files(checkout), before)
        self.assertEqual(self._files(self.project), before)

    def test_failed_python_command_keeps_its_failure_after_check(self):
        self._report(self._run("import sys; print('预期命令失败'); sys.exit(7)"), execution="failed", code=1)
        receipt = json.loads((self.project / self.receipt).read_text(encoding="utf-8"))
        self.assertEqual(receipt["exit_code"], 7)
        self._report(self._check(), execution="failed", code=1)
        self._no_acceptance_claim(receipt)

    def test_original_evidence_is_never_overwritten(self):
        self._report(self._run())
        before = self._files(self.project)
        result = self._run("from pathlib import Path; Path('must-not-run').write_text('ran')")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("existing evidence is preserved", json.loads(result.stderr)["error"])
        self.assertEqual(self._files(self.project), before)

    def test_changed_or_missing_log_cannot_keep_current_evidence(self):
        for scenario in ("changed", "missing"):
            with self.subTest(scenario=scenario):
                output = Path("docs/evidence") / (scenario + ".json")
                self._report(self._run(output=output))
                log = self.project / (output.as_posix() + ".output.txt")
                if scenario == "changed":
                    log.write_text("伪替换输出\n", encoding="utf-8")
                else:
                    log.unlink()
                self._report(self._check(output=output), freshness="stale", code=1)

    def test_input_mutation_during_execution_stays_invalid_without_node(self):
        code = "from pathlib import Path; Path('src/main.py').write_text('value = 2\\n',encoding='utf-8'); print('ok')"
        self._report(self._run(code), freshness="changed_during_run", code=1)
        self._report(self._check(), freshness="changed_during_run", code=1)


if __name__ == "__main__":
    unittest.main()

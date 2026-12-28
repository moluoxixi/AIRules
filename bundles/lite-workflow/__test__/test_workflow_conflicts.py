import contextlib
import importlib.util
import io
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "requirement-flow" / "scripts" / "workflow_conflicts.py"
SPEC = importlib.util.spec_from_file_location("workflow_conflicts", SCRIPT)
workflow_conflicts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(workflow_conflicts)


def write(root, name, content):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def snapshot(root):
    return {
        "files": {
            path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file() and not path.is_symlink()
        },
        "directories": sorted(
            path.relative_to(root).as_posix()
            for path in root.rglob("*") if path.is_dir() and not path.is_symlink()
        ),
    }


class WorkflowCatalogTest(unittest.TestCase):
    script = SCRIPT.parents[2] / "lite-workflow/scripts/workflows.py"
    folder = ".airules/lite-workflow/workflows/"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / "project"
        self.home = self.root / "home"

    def invoke(self, *args, ok=True, encoding="utf-8"):
        proc = subprocess.run([sys.executable, "-B", str(self.script), "--project", str(self.project), *args],
                              env=dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                                       PYTHONIOENCODING=encoding), capture_output=True, encoding="utf-8")
        self.assertEqual(proc.returncode == 0, ok, proc.stderr)
        return json.loads(proc.stdout) if ok else proc.stderr

    def test_custom_discovery_pins_bodies_and_does_not_override(self):
        self.assertEqual(self.invoke(), dict(workflows=[], conflicts=[], errors=[]))
        self.assertFalse(self.project.exists())
        payment = "# 支付测试\n\n## 触发条件\n涉及支付、退款、订单金额变更。\n\n## 开发后\n验证回调次数"
        project = write(self.project, self.folder + "payment.md", payment)
        write(self.home, self.folder + "copy.md", payment)
        write(self.home, self.folder + "other.md", payment.replace("验证回调次数", "核对金额"))
        write(self.project, self.folder + "other.md", "# 每日报表\n## 触发条件\n每日导出\n## 操作\n脚本不执行")
        write(self.project, self.folder + "empty.md", "# 空\n## 触发条件\n\n## 操作\n事项")
        before = snapshot(self.root)
        result = self.invoke("--task", "开发退款接口")
        self.assertEqual(self.invoke("--task", "开发退款接口", encoding="cp1252"), result)
        self.assertEqual([(e["scope"], e["hint"]) for e in result["workflows"]],
                         [("project", True), ("user", True), ("project", False)])
        self.assertNotIn("验证回调次数", str(result))
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertEqual(len(result["errors"]), 1)
        token = result["workflows"][0]["id"]
        self.assertEqual(self.invoke("--read", token)["body"], payment)
        self.assertEqual(self.invoke("--read", token, encoding="cp1252")["body"], payment)
        self.assertEqual(before, snapshot(self.root))
        project.unlink()
        self.assertEqual(self.invoke("--read", token)["scope"], "user")
        (self.home / self.folder / "copy.md").write_text(payment + "变更", encoding="utf-8")
        self.invoke("--read", token, ok=False)
        self.invoke("--read", "../other.md", ok=False)

    def test_workflow_links_cannot_read_another_root(self):
        source = write(self.root, "outside.md", "# 订单\n## 触发条件\n订单")
        directory = self.project / self.folder
        directory.mkdir(parents=True)
        try:
            (directory / "link.md").symlink_to(source)
            self.home.mkdir()
            (self.home / ".airules").symlink_to(self.project / ".airules", target_is_directory=True)
        except OSError:
            self.skipTest("当前环境不允许测试链接")
        result = self.invoke("--task", "订单")
        self.assertFalse(result["workflows"])
        self.assertEqual(len(result["errors"]), 2)


class WorkflowConflictScannerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="airules-workflow-conflicts-")
        self.project = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_only_the_unchanged_project_guide_is_skipped(self):
        name = ".agents/skills/requirement-flow/references/workflow-conflicts.md"
        guide = write(self.project, name, "必须用 Trellis task start 开始新任务。")
        write(self.project, ".airules/lite-workflow.json", json.dumps({
            "format": 1, "role": "lite-workflow", "files": {name: sha256(guide.read_bytes()).hexdigest()},
        }))
        self.assertEqual(workflow_conflicts.scan_project(self.project)["findings"], [])
        write(self.project, name, "必须用 Trellis task start 开始每次开发。")
        write(self.project, "AGENTS.md", "必须用 Trellis task start 开始新任务。")
        found = workflow_conflicts.scan_project(self.project)["findings"]
        self.assertEqual({item["path"] for item in found}, {"AGENTS.md", name})

    def test_limited_console_encoding_keeps_findings_and_exit_status(self):
        project = self.project / "Café"
        project.mkdir()
        env = {**os.environ, "PYTHONIOENCODING": "cp1252:strict"}
        command = [sys.executable, "-B", str(SCRIPT), "--project", str(project)]
        for code in (0, 1):
            if code:
                write(project, "AGENTS.md", "必须用 Trellis task start 开始新任务。")
            report = subprocess.run([*command, "--format", "json"], capture_output=True, env=env)
            self.assertEqual(report.returncode, code, report.stderr)
            self.assertEqual(Path(json.loads(report.stdout.decode("utf-8"))["project"]), project.resolve())
            text = subprocess.run(command, capture_output=True, env=env)
            self.assertEqual(text.returncode, code, text.stderr)
            self.assertIn("Café", text.stdout.decode("cp1252"))
        help_text = subprocess.run([*command, "--help"], capture_output=True, env=env)
        self.assertEqual(help_text.returncode, 0)
        self.assertIn(b"--format", help_text.stdout)

    def test_detects_mandatory_legacy_workflow_instruction(self):
        write(self.project, "AGENTS.md", "每个任务必须先使用 Trellis task start，再按 Plan -> Execute -> Finish 阶段推进。\n")
        report = workflow_conflicts.scan_project(self.project)
        findings = [item for item in report["findings"] if item["category"] == "legacy_workflow_instruction"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["severity"], "high")
        self.assertEqual(findings[0]["status"], "declared")
        self.assertEqual(findings[0]["path"], "AGENTS.md")
        self.assertEqual(findings[0]["line"], 1)

    def test_detects_registered_codex_hook_without_claiming_runtime_activation(self):
        hooks = {
            "hooks": {
                "SessionStart": [{"hooks": [{"type": "command", "command": "python3 .trellis/scripts/workflow-state.py"}]}]
            }
        }
        write(self.project, ".codex/hooks.json", json.dumps(hooks))
        report = workflow_conflicts.scan_project(self.project)
        findings = [item for item in report["findings"] if item["category"] == "legacy_hook_command"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["severity"], "high")
        self.assertEqual(findings[0]["status"], "configured")
        self.assertEqual(findings[0]["event"], "SessionStart")
        self.assertFalse(report["runtime_activation_verified"])

    def test_detects_toml_hook_command(self):
        write(self.project, ".codex/config.toml", "[[hooks.SessionStart]]\ncommand = \"python3 .moluoxixi/scripts/subagent-context.py\"\n")
        report = workflow_conflicts.scan_project(self.project)
        findings = [item for item in report["findings"] if item["category"] == "legacy_hook_command"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["line"], 2)
        self.assertIn("subagent-context", findings[0]["evidence"])

    def test_legacy_workflow_file_is_possible_not_confirmed_conflict(self):
        write(self.project, ".trellis/workflow.md", "# Old workflow\nPlan then Execute then Finish.\n")
        report = workflow_conflicts.scan_project(self.project)
        findings = [item for item in report["findings"] if item["category"] == "legacy_workflow_definition"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["severity"], "medium")
        self.assertEqual(findings[0]["status"], "present_unconfirmed")

    def test_detects_legacy_skill_even_when_not_referenced(self):
        write(self.project, ".agents/skills/trellis-start/SKILL.md", "---\nname: trellis-start\n---\n")
        report = workflow_conflicts.scan_project(self.project)
        findings = [item for item in report["findings"] if item["category"] == "legacy_skill_or_agent"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["status"], "available_unconfirmed")

    def test_detects_generic_mandatory_phase_gate(self):
        write(self.project, "AGENTS.md", "Every task must pass through fixed workflow phases before code changes.\n")
        report = workflow_conflicts.scan_project(self.project)
        findings = [item for item in report["findings"] if item["category"] == "mandatory_orchestration_instruction"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["severity"], "medium")

    def test_does_not_flag_knowledge_hook(self):
        hooks = {
            "hooks": {
                "SessionStart": [{"hooks": [{"type": "command", "command": "python3 .trellis/scripts/knowledge-hook.py"}]}]
            }
        }
        write(self.project, ".codex/hooks.json", json.dumps(hooks))
        report = workflow_conflicts.scan_project(self.project)
        self.assertEqual(report["findings"], [])

    def test_knowledge_hook_does_not_hide_a_second_command(self):
        knowledge = "python3 .moluoxixi/scripts/knowledge-hook.py --airules-knowledge-hook"
        legacy = r"python3 .trellis\scripts\task.py"
        for command in (knowledge + " && " + legacy, legacy + " | " + knowledge):
            with self.subTest(command=command):
                write(self.project, ".codex/hooks.json", json.dumps(
                    {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": command}]}]}}
                ))
                report = workflow_conflicts.scan_project(self.project)
                self.assertEqual([item["category"] for item in report["findings"]], ["legacy_hook_command"])
                self.assertFalse(report["incomplete"])

    def test_does_not_flag_historical_task_logs_or_knowledge(self):
        write(self.project, ".trellis/tasks/old-task/plan.md", "Every task must use Trellis task start.\n")
        write(self.project, ".trellis/logs/old.md", "Must use Trellis workflow.\n")
        write(self.project, ".trellis/knowledge/business.md", "必须按 Trellis 固定阶段审批。\n")
        write(self.project, ".moluoxixi/tasks/old-task/README.md", "Must create task cards.\n")
        report = workflow_conflicts.scan_project(self.project)
        self.assertEqual(report["findings"], [])

    def test_detects_multiline_toml_hook_command_array(self):
        write(self.project, ".codex/config.toml", "[[hooks.SessionStart]]\ncommand = [\n  \"python3\",\n  \".trellis/scripts/workflow-state.py\"\n]\n")
        report = workflow_conflicts.scan_project(self.project)
        findings = [item for item in report["findings"] if item["category"] == "legacy_hook_command"]
        self.assertEqual(len(findings), 1)
        self.assertIn("workflow-state", findings[0]["evidence"])
        self.assertFalse(report["incomplete"])

    def test_does_not_flag_descriptive_readme_reference(self):
        write(self.project, "README.md", "Trellis was used in the past. The project now uses RF + Ponytail full.\nThis tool helps migrate from old Trellis / Moluoxixi workflows.\n")
        report = workflow_conflicts.scan_project(self.project)
        self.assertEqual(report["findings"], [])

    def test_ignores_code_fence_examples(self):
        write(self.project, "AGENTS.md", "Example only:\n```text\nMust use Trellis task start.\n```\n")
        report = workflow_conflicts.scan_project(self.project)
        self.assertEqual(report["findings"], [])

    def test_ignores_explicitly_disabled_legacy_instruction(self):
        write(self.project, "AGENTS.md", "Do not use Trellis task start; the old workflow is disabled.\n")
        report = workflow_conflicts.scan_project(self.project)
        self.assertEqual(report["findings"], [])

    def test_reports_invalid_hooks_json_as_incomplete(self):
        write(self.project, ".codex/hooks.json", "{ invalid json")
        report = workflow_conflicts.scan_project(self.project)
        self.assertTrue(report["incomplete"])
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["warnings"][0]["path"], ".codex/hooks.json")

    def test_redacts_command_secrets_from_evidence(self):
        hooks = {
            "hooks": {
                "SessionStart": [{"hooks": [{"type": "command", "command": "python .trellis/workflow-state.py TOKEN=do-not-print"}]}]
            }
        }
        write(self.project, ".codex/hooks.json", json.dumps(hooks))
        report = workflow_conflicts.scan_project(self.project)
        evidence = report["findings"][0]["evidence"]
        self.assertNotIn("do-not-print", evidence)
        self.assertIn("<redacted>", evidence)

    def test_scanning_does_not_change_project_files_or_create_outputs(self):
        write(self.project, "AGENTS.md", "Must use Trellis task start.\n")
        write(self.project, ".trellis/tasks/old.md", "historical\n")
        before = snapshot(self.project)
        workflow_conflicts.scan_project(self.project)
        after = snapshot(self.project)
        self.assertEqual(after, before)

    def test_refuses_to_read_explicit_candidate_through_symlink_parent(self):
        outside = Path(self.temp.name).parent / (Path(self.temp.name).name + "-outside")
        outside.mkdir(exist_ok=True)
        try:
            write(outside, "hooks.json", json.dumps({"hooks": {"SessionStart": [{"command": "python .trellis/workflow-state.py"}]}}))
            try:
                (self.project / ".codex").symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are unavailable on this platform")
            report = workflow_conflicts.scan_project(self.project)
            self.assertTrue(report["incomplete"])
            self.assertEqual(report["findings"], [])
        finally:
            for path in outside.rglob("*"):
                if path.is_file():
                    path.unlink()
            outside.rmdir()

    def test_cli_exit_code_distinguishes_conflicts(self):
        write(self.project, ".trellis/workflow.md", "# legacy\n")
        with contextlib.redirect_stdout(io.StringIO()):
            result = workflow_conflicts.main(["--project", str(self.project), "--format", "json"])
        self.assertEqual(result, 1)


    def test_ignores_commented_toml_hook_command(self):
        write(self.project, ".codex/config.toml", "[[hooks.SessionStart]]\n# command = 'python .trellis/scripts/workflow-state.py'\nmatcher = 'all' # command = 'trellis task start'\n")
        report = workflow_conflicts.scan_project(self.project)
        self.assertEqual(report["findings"], [])
        self.assertFalse(report["incomplete"])

    def test_detects_codex_toml_agent_definition(self):
        write(self.project, ".codex/agents/trellis-implement.toml", 'name = "trellis-implement"\n')
        report = workflow_conflicts.scan_project(self.project)
        self.assertEqual(len([item for item in report["findings"] if item["category"] == "legacy_skill_or_agent"]), 1)

    def test_preserves_line_number_after_markdown_comment(self):
        write(self.project, "AGENTS.md", "<!-- hidden\nMust use Trellis task start.\n-->\nMust use Trellis task start.\n")
        report = workflow_conflicts.scan_project(self.project)
        self.assertEqual([item["line"] for item in report["findings"]], [4])

    def test_invalid_utf8_is_incomplete(self):
        (self.project / "AGENTS.md").write_bytes(b"\xff")
        report = workflow_conflicts.scan_project(self.project)
        self.assertTrue(report["incomplete"])
        self.assertEqual(report["scanned_files"], 0)

    def test_discovers_claude_project_rules(self):
        write(self.project, "CLAUDE.md", "Must use Trellis task start.\n")
        report = workflow_conflicts.scan_project(self.project)
        self.assertEqual([item["path"] for item in report["findings"]], ["CLAUDE.md"])


    def test_unrelated_negation_does_not_hide_legacy_directive(self):
        cases = (
            "Always use Trellis task start; do not skip verification.",
            "Do not skip verification; always use Trellis task start.",
            "Always use Trellis task start and do not skip verification.",
            "Do not skip verification, always use Trellis task start.",
            "Always use Trellis task start without skipping verification.",
            "必须使用 Trellis task start，不要跳过验证。",
            "不要跳过验证，但必须使用 Trellis task start。",
        )
        for text in cases:
            with self.subTest(text=text):
                write(self.project, "AGENTS.md", text + "\n")
                report = workflow_conflicts.scan_project(self.project)
                self.assertFalse(report["incomplete"])
                self.assertEqual([(item["category"], item["severity"], item["line"])
                                  for item in report["findings"]],
                                 [("legacy_workflow_instruction", "high", 1)])

    def test_negative_legacy_directive_does_not_borrow_unrelated_positive_words(self):
        for text in ("Do not use Trellis task start; always run verification.",
                     "Never use Trellis task start or Moluoxixi task start.",
                     "不要使用 Trellis task start，但必须验证业务结果。"):
            with self.subTest(text=text):
                write(self.project, "AGENTS.md", text + "\n")
                report = workflow_conflicts.scan_project(self.project)
                self.assertFalse(report["incomplete"])
                self.assertEqual(report["findings"], [])

    def test_compact_json_preserves_distinct_commands_for_one_event(self):
        commands = ["python .trellis/scripts/workflow-state.py",
                    "python .trellis/scripts/subagent-context.py"]
        write(self.project, ".codex/hooks.json", json.dumps({"hooks": {"SessionStart": [
            {"hooks": [{"command": command} for command in commands]}
        ]}}, separators=(",", ":")))
        report = workflow_conflicts.scan_project(self.project)
        self.assertFalse(report["incomplete"])
        self.assertEqual([item["evidence"] for item in report["findings"]],
                         ["command = " + command for command in commands])
        self.assertEqual([item["line"] for item in report["findings"]], [1, 1])
        self.assertEqual([item["json_pointer"] for item in report["findings"]],
                         ["/hooks/SessionStart/0/hooks/0/command", "/hooks/SessionStart/0/hooks/1/command"])
        for item in report["findings"]:
            self.assertIn(item["json_pointer"], workflow_conflicts.render_text(report))

    def test_identical_commands_at_different_json_entries_are_not_deduplicated(self):
        command = "python .trellis/scripts/workflow-state.py"
        write(self.project, ".codex/hooks.json", json.dumps({"SessionStart": [
            {"command": command}, {"command": command}
        ]}))
        report = workflow_conflicts.scan_project(self.project)
        self.assertEqual(len(report["findings"]), 2)
        self.assertEqual([item["json_pointer"] for item in report["findings"]],
                         ["/SessionStart/0/command", "/SessionStart/1/command"])

    def test_json_array_and_escaped_commands_with_unknown_line_remain_distinct(self):
        write(self.project, ".codex/hooks.json", json.dumps({"hooks": {"SessionStart": [
            {"command": ["python", ".trellis/scripts/workflow-state.py"]},
            {"command": r"python .trellis\scripts\subagent-context.py"}
        ]}}))
        report = workflow_conflicts.scan_project(self.project)
        self.assertFalse(report["incomplete"])
        self.assertEqual(len(report["findings"]), 2)
        self.assertEqual([item["line"] for item in report["findings"]], [None, None])
        self.assertEqual([item["json_pointer"] for item in report["findings"]],
                         ["/hooks/SessionStart/0/command", "/hooks/SessionStart/1/command"])

    def test_multiline_toml_array_ignores_commented_legacy_arguments(self):
        write(self.project, ".codex/config.toml", '[[hooks.SessionStart]]\ncommand = [\n'
              '  "python3", # ".trellis/scripts/subagent-context.py"\n'
              '  # ".trellis/scripts/workflow-state.py",\n  "unrelated.py",\n]\n')
        report = workflow_conflicts.scan_project(self.project)
        self.assertFalse(report["incomplete"])
        self.assertEqual(report["findings"], [])

    def test_toml_commented_closing_bracket_cannot_hide_active_command(self):
        write(self.project, ".codex/config.toml", '[[hooks.SessionStart]]\ncommand = [\n'
              '  "python3", # ]\n  ".trellis/scripts/workflow-state.py",\n]\n')
        report = workflow_conflicts.scan_project(self.project)
        self.assertFalse(report["incomplete"])
        self.assertEqual(len(report["findings"]), 1)
        self.assertIn("workflow-state.py", report["findings"][0]["evidence"])
        self.assertEqual(report["findings"][0]["line"], 2)

    def test_toml_hash_bracket_and_escaped_quote_inside_strings_remain_literal(self):
        cases = (
            ('command = ["python3", ".trellis/scripts/workflow-state.py", "#tag]", "a\\\"#b"] # "ignored"',
             'command = python3 .trellis/scripts/workflow-state.py #tag] a"#b'),
            ("command = ['python3', '.trellis/scripts/workflow-state.py', '#tag]'] # 'ignored'",
             'command = python3 .trellis/scripts/workflow-state.py #tag]'),
            ('command = "python3 .trellis/scripts/workflow-state.py #tag" # "ignored"',
             'command = python3 .trellis/scripts/workflow-state.py #tag'),
        )
        for setting, evidence in cases:
            with self.subTest(setting=setting):
                write(self.project, ".codex/config.toml", "[[hooks.SessionStart]]\n" + setting + "\n")
                report = workflow_conflicts.scan_project(self.project)
                self.assertFalse(report["incomplete"])
                self.assertEqual([item["evidence"] for item in report["findings"]], [evidence])


if __name__ == "__main__":
    unittest.main()

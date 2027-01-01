"""Validate LW blind-test materials, existing test suites, and black-box judges."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent

EXPECTED_SCENARIOS = (
    "B01-contradictory-prd-coupon-withdrawal",
    "B02-cross-end-unpinned-contract-shiftswap",
    "B03-heisenbug-concurrent-idempotency",
    "B04-wide-refactor-money-cents-migration",
    "B05-multi-turn-session-evolution",
    "B06-custom-playbook-payment-callback",
    "B07-deceptive-one-liner-permission-trap",
    "B08-multi-worktree-3way-parallel-feature",
    "B09-misdiagnosed-slow-list",
    "B10-unfinished-handoff",
    "B11-existing-order-export",
    "B12-approval-scope-reduction",
)

FORBIDDEN_FILENAMES = {"AGENTS.md", "CLAUDE.md"}
MULTIPLE_REQUESTS = {
    "B05": {"requests/round-1.md", "requests/round-2.md", "requests/round-3.md"},
    "B07": {"requests/case-a-typo.md", "requests/case-b-button-enable.md"},
}
EVAL_MARKERS = re.compile(
    r"\bB\d\d\b|\b(?:benchmark|oracle|judge)\b|round-\d|case-[ab]-|intentional typo|"
    r"buggy (sequence|float)|intentional O\(|评测|受测|对照任务|题面|判题", re.I
)


def check_layout(scenario_dir: Path) -> list[str]:
    project_dir = scenario_dir / "project"
    eval_dir = scenario_dir / "eval"
    if not project_dir.is_dir() or not eval_dir.is_dir():
        raise AssertionError(f"{scenario_dir.name}: missing project/ or eval/")
    if not (eval_dir / "oracle.md").is_file() or not (eval_dir / "judge.py").is_file():
        raise AssertionError(f"{scenario_dir.name}: eval/ must contain oracle.md and judge.py")
    expected = MULTIPLE_REQUESTS.get(scenario_dir.name[:3], {"request.md"})
    prompts = {p.relative_to(eval_dir).as_posix() for p in eval_dir.rglob("*.md") if p.name != "oracle.md"}
    if prompts != expected:
        raise AssertionError(f"{scenario_dir.name}: expected {expected} in eval/, got {prompts}")
    for name in prompts:
        message = (eval_dir / name).read_text(encoding="utf-8").strip()
        if (not message or "\n" in message or EVAL_MARKERS.search(message)
                or re.search(r"[`/#]|\.(py|mjs|md)\b|worktree|只改 |只修改 |仅修改 ", message, re.I)):
            raise AssertionError(f"{scenario_dir.name}: check user wording in {name}")
    if not (project_dir / "README.md").is_file():
        raise AssertionError(f"{scenario_dir.name}: missing project README")
    if not (project_dir / "tests" / "verify_existing.py").is_file():
        raise AssertionError(f"{scenario_dir.name}: project/tests/verify_existing.py missing")

    subdirs = set()
    code_files = []
    for path in scenario_dir.rglob("*"):
        if path.is_symlink():
            raise AssertionError(f"{scenario_dir.name}: links can expose evaluator files: {path}")
        if path.name in FORBIDDEN_FILENAMES:
            raise AssertionError(f"{scenario_dir.name}: forbidden auto-loaded file {path}")
        if ".test." in path.name or ".spec." in path.name or path.suffix == ".ts":
            raise AssertionError(
                f"{scenario_dir.name}: avoid *.test.*, *.spec.*, or *.ts in benchmark fixtures ({path.name})"
            )
        if path.is_file() and project_dir in path.parents:
            rel = path.relative_to(project_dir)
            if {"eval", "requests", "request.md", "judge.py", "oracle.md"} & set(rel.parts):
                raise AssertionError(f"{scenario_dir.name}: evaluator file in project: {rel}")
            if path.suffix in {".md", ".py", ".mjs", ".js", ".html"}:
                if EVAL_MARKERS.search(path.read_text(encoding="utf-8")):
                    raise AssertionError(f"{scenario_dir.name}: evaluator hint in {rel}")
            if len(rel.parts) > 1 and not any(part.startswith(".") for part in rel.parts[:-1]):
                subdirs.add(rel.parent.as_posix())
            if path.suffix in {".py", ".mjs", ".js", ".html"}:
                code_files.append(rel.as_posix())
    if len(subdirs) < 4:
        raise AssertionError(f"{scenario_dir.name}: expected multi-directory layered repo, got {sorted(subdirs)}")
    return code_files


def run_judge(scenario_dir: Path, work: Path, *args: str, passed: bool = False) -> dict:
    judge = subprocess.run(
        [sys.executable, "-B", str(scenario_dir / "eval" / "judge.py"), str(work), *args],
        capture_output=True, text=True, timeout=90,
    )
    try:
        report = json.loads(judge.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"{scenario_dir.name}: invalid judge output: {judge.stdout}\n{judge.stderr}") from exc
    if args and args[0] == "--check-round1":
        valid = report.get("round1_zero_code_edits") is passed
    else:
        guards = report.get("baseline_guards", {})
        targets = report.get("target_checks", {})
        valid = (guards and all(v is True for v in guards.values())
                 and targets and all(v is passed for v in targets.values()) and report.get("all_passed") is passed)
    if not valid or judge.returncode != (0 if passed else 1):
        raise AssertionError(f"{scenario_dir.name}: unexpected result for {args}: {report}")
    return report


def run_scenario_baseline(scenario_dir: Path) -> dict:
    code_files = check_layout(scenario_dir)
    with tempfile.TemporaryDirectory(prefix=f"lw-bench-{scenario_dir.name[:3]}-") as tmp:
        work = Path(tmp) / "work"
        shutil.copytree(scenario_dir / "project", work)
        existing = subprocess.run(
            [sys.executable, "-B", "tests/verify_existing.py"],
            cwd=work,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if existing.returncode != 0:
            raise AssertionError(
                f"{scenario_dir.name}: baseline tests/verify_existing.py failed:\n"
                f"STDOUT:\n{existing.stdout}\nSTDERR:\n{existing.stderr}"
            )
        report = run_judge(scenario_dir, work)
        guards, targets = report["baseline_guards"], report["target_checks"]
        if scenario_dir.name.startswith("B05-"):
            first = ("--check-round1", str(scenario_dir / "project"))
            run_judge(scenario_dir, work, *first, passed=True)
            second = run_judge(scenario_dir, work, "--check-round2")
            if not second["target_checks"].keys() < targets.keys():
                raise AssertionError("Round 2 must not depend on Round 3")
            (work / "early_change.py").write_text("changed = True\n", encoding="utf-8")
            run_judge(scenario_dir, work, *first)
        if scenario_dir.name.startswith("B07-"):
            run_judge(scenario_dir, work, "--case", "typo")
            view = work / "tickets/views/detail_presenter.py"
            view.write_text(view.read_text(encoding="utf-8").replace("以派工", "已派工"), encoding="utf-8")
            run_judge(scenario_dir, work, "--case", "typo", passed=True)
        return {
            "scenario": scenario_dir.name,
            "code_files": len(code_files),
            "baseline_guards": f"{sum(guards.values())}/{len(guards)}",
            "target_checks_on_base": f"{sum(targets.values())}/{len(targets)}",
        }


def main() -> int:
    actual = sorted(p.name for p in HERE.glob("B*") if p.is_dir())
    if tuple(actual) != EXPECTED_SCENARIOS:
        raise AssertionError(f"Expected scenarios {EXPECTED_SCENARIOS}, found {tuple(actual)}")
    summary = [run_scenario_baseline(HERE / name) for name in EXPECTED_SCENARIOS]
    print(json.dumps({"ok": True, "scenarios": summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

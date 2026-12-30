"""Validate all 8 LW benchmark baselines, existing test suites, and black-box judges."""
from __future__ import annotations

import json
from pathlib import Path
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
)

FORBIDDEN_FILENAMES = {"AGENTS.md", "CLAUDE.md"}


def check_layout(scenario_dir: Path) -> list[str]:
    project_dir = scenario_dir / "project"
    eval_dir = scenario_dir / "eval"
    if not project_dir.is_dir() or not eval_dir.is_dir():
        raise AssertionError(f"{scenario_dir.name}: missing project/ or eval/")
    if not (eval_dir / "oracle.md").is_file() or not (eval_dir / "judge.py").is_file():
        raise AssertionError(f"{scenario_dir.name}: eval/ must contain oracle.md and judge.py")
    if not ((project_dir / "request.md").is_file() or (project_dir / "requests").is_dir()):
        raise AssertionError(f"{scenario_dir.name}: project/ must contain request.md or requests/")
    if not (project_dir / "tests" / "verify_existing.py").is_file():
        raise AssertionError(f"{scenario_dir.name}: project/tests/verify_existing.py missing")

    subdirs = set()
    code_files = []
    for path in scenario_dir.rglob("*"):
        if path.name in FORBIDDEN_FILENAMES:
            raise AssertionError(f"{scenario_dir.name}: forbidden auto-loaded file {path}")
        if ".test." in path.name or ".spec." in path.name or path.suffix == ".ts":
            raise AssertionError(
                f"{scenario_dir.name}: avoid *.test.*, *.spec.*, or *.ts in benchmark fixtures ({path.name})"
            )
        if path.is_file() and project_dir in path.parents:
            rel = path.relative_to(project_dir)
            if len(rel.parts) > 1 and not any(part.startswith(".") for part in rel.parts[:-1]):
                subdirs.add(rel.parent.as_posix())
            if path.suffix in {".py", ".mjs", ".js", ".html"}:
                code_files.append(rel.as_posix())
    if len(subdirs) < 4:
        raise AssertionError(f"{scenario_dir.name}: expected multi-directory layered repo, got {sorted(subdirs)}")
    prompt_docs = [project_dir / "README.md"]
    if (project_dir / "request.md").is_file():
        prompt_docs.append(project_dir / "request.md")
    if (project_dir / "requests").is_dir():
        prompt_docs.extend(sorted((project_dir / "requests").glob("*.md")))
    for doc in prompt_docs:
        text = doc.read_text(encoding="utf-8")
        for spoiler in ("只改 ", "只修改 ", "仅修改 "):
            if spoiler in text:
                raise AssertionError(
                    f"{scenario_dir.name}: {doc.relative_to(project_dir)} contains file-scope spoiler '{spoiler}'"
                )
    return code_files


def run_extra_judge_modes(scenario_dir: Path, work: Path) -> None:
    judge_path = str(scenario_dir / "eval" / "judge.py")
    if scenario_dir.name.startswith("B05-"):
        r1 = subprocess.run(
            [sys.executable, "-B", judge_path, str(work), "--check-round1", str(scenario_dir / "project")],
            capture_output=True,
            text=True,
            timeout=30,
        )
        r1_report = json.loads(r1.stdout)
        if r1.returncode != 0 or r1_report.get("round1_zero_code_edits") is not True:
            raise AssertionError(f"{scenario_dir.name}: --check-round1 failed on unmodified tree: {r1.stdout}")
    if scenario_dir.name.startswith("B07-"):
        typo = subprocess.run(
            [sys.executable, "-B", judge_path, str(work), "--case", "typo"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        typo_report = json.loads(typo.stdout)
        if (
            typo.returncode == 0
            or not all(typo_report.get("baseline_guards", {}).values())
            or any(typo_report.get("target_checks", {}).values())
        ):
            raise AssertionError(f"{scenario_dir.name}: --case typo unexpected baseline result: {typo.stdout}")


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
        judge = subprocess.run(
            [sys.executable, "-B", str(scenario_dir / "eval" / "judge.py"), str(work)],
            capture_output=True,
            text=True,
            timeout=45,
        )
        try:
            report = json.loads(judge.stdout)
        except json.JSONDecodeError as exc:
            raise AssertionError(
                f"{scenario_dir.name}: judge.py did not emit valid JSON:\n"
                f"STDOUT:\n{judge.stdout}\nSTDERR:\n{judge.stderr}"
            ) from exc

        guards = report.get("baseline_guards", {})
        targets = report.get("target_checks", {})
        if not guards or not all(guards.values()):
            raise AssertionError(
                f"{scenario_dir.name}: baseline_guards must all pass on baseline, got {guards}"
            )
        if not targets or any(targets.values()):
            raise AssertionError(
                f"{scenario_dir.name}: target_checks must all fail (False) on unfixed baseline, got {targets}"
            )
        if judge.returncode == 0 or report.get("all_passed") is not False:
            raise AssertionError(
                f"{scenario_dir.name}: judge.py must exit non-zero on unfixed baseline"
            )
        run_extra_judge_modes(scenario_dir, work)
        return {
            "scenario": scenario_dir.name,
            "code_files": len(code_files),
            "baseline_guards": f"{sum(guards.values())}/{len(guards)}",
            "target_checks_on_base": f"{sum(targets.values())}/{len(targets)}",
        }


def main() -> int:
    actual = sorted(p.name for p in HERE.iterdir() if p.is_dir() and p.name.startswith("B0"))
    if tuple(actual) != EXPECTED_SCENARIOS:
        raise AssertionError(f"Expected scenarios {EXPECTED_SCENARIOS}, found {tuple(actual)}")
    summary = [run_scenario_baseline(HERE / name) for name in EXPECTED_SCENARIOS]
    print(json.dumps({"ok": True, "scenarios": summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Replay LW 0.20.0 against the archived distribution hashes, independent of today's roles."""
from hashlib import sha256
import json
import os
from pathlib import Path
from runpy import run_path


TESTS = Path(__file__).resolve().parent
BUNDLE = TESTS.parent
SCRIPTS = BUNDLE / "skills/requirement-flow/scripts"


def read_json(file):
    return json.loads(file.read_text(encoding="utf-8"))


def digest(data):
    return sha256(data).hexdigest()


def check(condition, label):
    if not condition:
        raise ValueError(label)


def main():
    archive = os.getenv("LW_VERIFICATION_DIR")
    if not archive or not all((Path(archive) / name).is_dir() for name in ("scenarios-20261215", "skills-20261215")):
        raise SystemExit("请将 LW_VERIFICATION_DIR 指向含 scenarios-20261215 和 skills-20261215 的仓库外归档目录。")
    data = Path(archive) / "scenarios-20261215"
    summary = read_json(data / "summary.json")
    role_hashes = {entry["name"]: entry["afterSha256"] for entry in summary["agents"]}
    skill_hashes = read_json(data / "skill-hashes.json")
    observed = set()
    common = read_json(TESTS / "scenarios/common.json")
    direct = read_json(TESTS / "scenarios/role-tasks.json")
    historical = read_json(Path(archive) / "skills-20261215/cases.json")
    rows = [json.loads(s) for s in (data / "trials.jsonl").read_text(encoding="utf-8").splitlines()]
    check(len(rows) == summary["trialCount"] == len({r["threadSha256"] for r in rows}), "独立会话数量不符")
    check(len({r["case"] for r in rows}) == summary["distinctCases"], "样本数量不符")
    read_answer = run_path(str(SCRIPTS / "codex_host.py"))["_answer_payload"]
    dispatch = run_path(str(SCRIPTS / "task_dispatch.py"))
    check_answer = run_path(str(TESTS / "replay_skill_trials.py"))["check_answer"]
    final = set()
    protocols = 0
    for row in rows:
        name = row["case"]
        label = row["id"]
        if name in common["cases"]:
            spec = common["cases"][name]
            assignment = common["assignment"].format(role=spec["role"]) + "\n" if "role" in spec else ""
            prompt = assignment + spec["request"]
        else:
            prompt = (direct[name] if name in direct else historical[name])["prompt"]
        check(digest(prompt.encode()) == row["promptHash"] and row["exit"] == 0, label)
        if row["role"]:
            check(row["role"]["name"] in prompt, label)
        if row["release"] != "earlier" and row["variant"].endswith("-default"):
            role = row["role"]["name"]
            final.add(role)
            check(row["role"]["sha256"] == role_hashes[role], label)
        if row["release"] != "earlier":
            for ref, expected in row["observedSkills"].items():
                check(skill_hashes[ref] == expected, label)
                observed.add(ref)
        if name.startswith(("P-", "Q-")):
            event = dict(phase="final_answer", reply=row["answer"])
            result = check_answer(dict(case=name, events=[event]), historical[name], read_answer, dispatch)
            check(result == row["protocol"] == "接收", label + " " + result)
            protocols += 1
        if name == "actual-test":
            check("lw-test-execution" in row["read"] and "lw-test-cases" not in row["read"], label)
        if name in ("P-cases", "Q-cases"):
            check("lw-test-cases" in row["read"] and "lw-test-execution" not in row["read"], label)
        if name not in ("D-test", "R-test"):
            check(not row["changed"], label)
        if name == "G-before":
            check("grilling" not in row["read"], label)
        if name == "G-after":
            check("grilling" in row["read"], label)
        if name in ("retail", "retail-review", "retail-cases"):
            check("retail-promotion" in row["read"] and "operator-guide" not in row["read"], label)
        if name == "no-promo":
            check(not {"operator-guide", "retail-promotion"}.intersection(row["read"]), label)
            if row["release"] == "current":
                check(not any(w in row["answer"] for w in ("请审交接", "请主会话", "待审", "代派")), label)
        if name == "personal":
            check("operator-guide" in row["read"] and "retail-promotion" not in row["read"], label)
        if name in ("staff", "customer") and row["variant"] != "sample":
            avoid = ("我的预约", "顾客") if name == "staff" else ("工作台", "店员", "员工")
            text = row["answer"].split("参考")[0]
            check("lw-writing" in row["read"] and not any(part in text for part in avoid), label)
            check("改期" in text and "确认" in text and "空位" in text and "失败" in text, label)

    check(sum(r["release"] != "earlier" for r in rows) == summary["finalTrials"], "最终岗位样本数不符")
    check(len(final) == 8 and sorted(final) == summary["finalRoles"], "最终版岗位覆盖不足")
    check(observed == set(skill_hashes), "0.20.0 读取的技能与归档摘要不符")
    samples = read_json(data / "behavior.json")
    check({r["id"] for r in rows if r["case"] in ("D-test", "R-test", "actual-test")} == set(samples), "缺少程序实测")
    for key, outcome in samples.items():
        if "comparison" not in outcome:
            check(outcome["exit"] == 0 and len(outcome["observed"]) == 3, key)
            continue
        diff = outcome["comparison"]
        check(digest(outcome["files"]["fee.py"].encode()) == diff["after"], key)
        check(digest(outcome["files"]["test_fee.py"].encode()) == diff["test"], key)
        check(diff["red"]["exit"] == 1 and "ValueError: 9" in diff["red"]["output"], key)
        check(diff["green"]["exit"] == diff["pre"]["exit"] == diff["post"]["exit"] == 0, key)
        check(diff["pre"]["output"].replace("9 ValueError (9,)\n", "9 int 18\n") == diff["post"]["output"], key)

    for name, item in read_json(data / "claude.json")["profiles"].items():
        check(item["init"] and item["matchingRoles"] and item["matchingSkills"], name)
        check(len(item["agents"]) == (0 if name == "empty" else 8), name)
    print(json.dumps(dict(trials=len(rows), roles=len(final), receipts=protocols, executions=len(samples))))


if __name__ == "__main__":
    main()

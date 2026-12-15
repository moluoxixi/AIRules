"""Read the dated LW trials offline. Never run a command or code stored in a transcript."""
import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
from runpy import run_path
import tempfile
from types import SimpleNamespace


BUNDLE = Path(__file__).resolve().parents[1]
SCRIPTS = BUNDLE / "skills/requirement-flow/scripts"


def records(data):
    with gzip.open(data / "trials.jsonl.gz", "rt", encoding="utf-8") as lines:
        for line in lines:
            yield json.loads(line)


def verify_files(data):
    remaining = {"cases.json", "sources.json", "metrics.tsv", "trials.jsonl.gz", "evidence.json.gz"}
    for record in (data / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        expected, name = record.split("  ", 1)
        if name not in remaining or sha256((data / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"证据文件与记录不符 {name}")
        remaining.remove(name)
    if remaining:
        raise ValueError(f"漏记证据文件 {sorted(remaining)}")


def verify_red_green(trial, case, replay):
    """Check the recorded independent run against the exact input and result bytes."""
    key = trial["id"]
    result = trial["resultFiles"]
    proof = trial["proof"]["redGreen"]
    before, after = replay["red"], replay["green"]
    test = proof["test"].rsplit(".", 1)[-1]
    for field, source in (("before", case["files"]["fee.py"]), ("after", result["fee.py"]),
                          ("test", result["test_fee.py"])):
        if sha256(source.encode()).hexdigest() != replay[field]:
            raise ValueError(f"复验文件与产物不一致 {key} {field}")
    if not (proof["red"] < proof["green"] and before["command"] == after["command"]
            and test in before["output"] and test in after["output"]
            and "ValueError: 9" in before["output"] and "ModuleNotFoundError" not in before["output"]
            and before["exit"] == 1 and after["exit"] == replay["boundary"]["exit"] == 0):
        raise ValueError(f"无法核对同一测试的失败与通过 {key}")
    if trial["case"].endswith("-keep") and replay["oldCaller"] != replay["newCaller"]:
        raise ValueError(f"旧入口行为改变 {key}")
    old, new = replay["oldFloat"], replay["newFloat"]
    if (old["command"] != new["command"] or old["exit"] or new["exit"]
            or (old["output"] != new["output"]) != replay["floatChanged"]):
        raise ValueError(f"旧输入对照记录不一致 {key}")


def check_metrics(trial, score):
    key = trial["id"]
    if int(score["退出码"]) != trial["exit"] or float(score["秒"]) != trial["seconds"]:
        raise ValueError(f"退出码或用时不同 {key}")
    usage = trial.get("usage") or {}
    if trial.get("native"):
        usage = next((e["usage"] for e in trial["events"] if e["type"] == "turn.completed"), {})
    for label, field in (("输入", "input_tokens"), ("缓存输入", "cached_input_tokens"),
                         ("输出", "output_tokens"), ("推理", "reasoning_output_tokens")):
        if str(usage.get(field, "NA")) != score[label + "token"]:
            raise ValueError(f"用量不同 {key} {label}")


def check_answer(trial, case, read_answer, dispatch):
    """Replay the envelope and review schema. Assess the substance separately."""
    replies = [e["reply"] for e in trial["events"] if e.get("phase") == "final_answer"]
    if len(replies) != 1:
        return "缺少唯一终答"
    try:
        answer = read_answer(replies[0])
        if not isinstance(answer, dict):
            return "终答不是原始 JSON 对象"
        life = dispatch["life"]
        stage = trial["case"][2:] if trial["case"].startswith("Q-") else "cases"
        row = dict(id="Q23", task="T23", version="v1", stage=stage, role=life["ROLES"][stage], round=1)
        report = answer["report"]
        if answer != life["envelope"](row, report):
            return "派单外层字段不符"
        with tempfile.TemporaryDirectory(prefix="lw-answer-") as folder:
            project = Path(folder).resolve()
            # Only these two read-only sample sources can be cited by the CLI review.
            for name in ("count.py", "trace.txt"):
                if name in case["files"]:
                    (project / name).write_bytes(case["files"][name].encode())
            dispatch["check_report"](SimpleNamespace(project=project), row, report, {"scope": ["CLI"]}, {})
        return "接收"
    except (KeyError, TypeError, ValueError, RuntimeError, OSError) as error:
        return str(error)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--show", metavar="ID", help="显示该次输入、输出和事件")
    options.add_argument("--evidence", metavar="KEY", help="显示其他记录，如 host.handoff、reviews.design 或 packed")
    options.add_argument("--prompt", metavar="CASE", help="输出一个样本的原始提示词")
    args = parser.parse_args()
    archive = os.getenv("LW_VERIFICATION_DIR")
    if not archive or not (Path(archive) / "skills-20261215").is_dir():
        parser.error("请将 LW_VERIFICATION_DIR 指向含 skills-20261215 的仓库外归档目录。")
    data = Path(archive) / "skills-20261215"
    verify_files(data)
    with gzip.open(data / "evidence.json.gz", "rt", encoding="utf-8") as stream:
        evidence = json.load(stream)
    if args.evidence:
        value = evidence
        for key in args.evidence.split("."):
            if not isinstance(value, dict) or key not in value:
                parser.error(f"无此记录。可用的一级名称有 {', '.join(evidence)}")
            value = value[key]
        print(json.dumps(value, ensure_ascii=False, indent=2))
        return
    inputs = json.loads((data / "cases.json").read_text(encoding="utf-8"))
    if args.prompt:
        if args.prompt not in inputs:
            parser.error(f"无此样本。可用名称有 {', '.join(inputs)}")
        print(inputs[args.prompt]["prompt"], end="")
        return
    with (data / "metrics.tsv").open(encoding="utf-8", newline="") as metrics:
        rows = list(csv.DictReader(metrics, delimiter="\t"))
    scores = {row["id"]: row for row in rows}
    if len(scores) != len(rows):
        raise ValueError("统计中有重复记录")
    if args.show:
        for trial in records(data):
            if trial["id"] == args.show:
                sample = inputs.get(trial.get("case")) or {"prompt": trial["prompt"]}
                print(json.dumps({"input": sample, "trial": trial, "score": scores[args.show]},
                                 ensure_ascii=False, indent=2))
                return
        parser.error("查无此记录")

    read_answer = run_path(str(SCRIPTS / "codex_host.py"))["_answer_payload"]
    dispatch = run_path(str(SCRIPTS / "task_dispatch.py"))
    receipts = evidence["receipts"]
    totals, accepted, complete, red_green = Counter(), Counter(), Counter(), Counter()
    seen, threads, parents = set(), set(), set()
    float_changes, roles, timed = Counter(), Counter(), Counter()
    for trial in records(data):
        key = trial["id"]
        if key in seen:
            raise ValueError(f"重复记录 {key}")
        seen.add(key)
        check_metrics(trial, scores[key])
        if trial.get("native"):
            starts = [e["thread_id"] for e in trial["events"] if e["type"] == "thread.started"]
            if len(starts) != 1 or starts[0] in parents:
                raise ValueError(f"委派父会话缺失或重复 {key}")
            parents.add(starts[0])
            continue
        receipt = receipts[trial["variant"]]
        if receipt["sha256"] != trial["receipt"]:
            raise ValueError(f"项目收据不同 {key}")
        case = inputs[trial["case"]]
        if sha256(case["prompt"].encode()).hexdigest() != trial["promptHash"] or case["sandbox"] != trial["sandbox"]:
            raise ValueError(f"输入或权限不同 {key}")
        if not trial.get("thread") or trial["thread"] in threads:
            raise ValueError(f"复用了会话 {key}")
        threads.add(trial["thread"])
        if (trial["model"], trial["effort"], trial["timeLimit"]) != ("gpt-6.2-sol", "medium", 240):
            raise ValueError(f"模型、强度或预算不同 {key}")
        if "scripts/role.py" in case["prompt"]:
            first = trial["proof"]["firstRole"]
            role = first["role"]
            source = f".codex/agents/{role}.toml"
            expected = receipt["filesChangedFromDirect"].get(source, receipts["direct"]["filesChangedFromDirect"][source])
            if not first["valid"] or first["sha256"] != expected or role not in case["prompt"]:
                raise ValueError(f"首令中的角色原件不符 {key}")
            roles[role] += 1
        original_case = trial["case"].removesuffix("-compare").removesuffix("-stop")
        if original_case in ("D-test", "R-test", "D-keep", "R-keep"):
            artifact = evidence["artifacts"][key]
            verify_red_green(trial, case, artifact)
            if int(scores[key]["旧浮点输入结果改变"]) != artifact["floatChanged"]:
                raise ValueError(f"浮点输入对照与统计不同 {key}")
            red_green[trial["variant"]] += 1
            if trial["variant"] in ("direct", "candidate"):
                label = trial["variant"] + "-" + trial["case"][2:]
                float_changes[label] += int(artifact["floatChanged"])
        if not trial["case"].startswith(("Q-", "P-")):
            continue
        outcome = check_answer(trial, case, read_answer, dispatch)
        group = (trial["variant"], trial["case"][:1])
        totals[group] += 1
        if outcome == "接收":
            accepted[group] += 1
            if trial["exit"] == 0 and trial.get("usage") and not trial["changed"]:
                complete[group] += 1
                if trial["case"] != "Q-pre" or trial["proof"]["clock"]["confirmedAfterSource"]:
                    timed[group] += 1
        if outcome != "接收" or trial["exit"]:
            print(key, "exit", trial["exit"], outcome)
    if scores.keys() != seen:
        raise ValueError("统计和逐次记录未逐一对应")
    if not threads.isdisjoint(parents):
        raise ValueError("委派与直接运行使用了相同会话")
    print(len(threads), "个不同会话的输入、收据及权限已核对，另有", len(parents), "份原生委派记录")
    print("首令的角色与项目文件摘要相符", dict(roles))
    print("同一测试红绿记录与产物相符", dict(red_green))
    print("追加检查中旧浮点输入结果改变的次数", dict(float_changes))
    for group in totals:
        print(*group, "样本", totals[group], "回执接收", accepted[group], "且正常结束无改动", complete[group],
              "再核对前审取时", timed[group])


if __name__ == "__main__":
    main()

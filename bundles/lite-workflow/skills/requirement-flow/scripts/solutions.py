"""Versioned technical designs. A choice is reusable project knowledge, never permission to implement."""
from pathlib import Path
from runpy import run_path


life = run_path(str(Path(__file__).with_name("lifecycle.py")))
require, fields, digest = (life[k] for k in ("require", "fields", "digest"))
text_fields, words = life["text_fields"], life["words"]
STAGES = life["SOLUTION"]


def revision(item, number):
    records = item.get("solutions", [])
    require(type(number) is int and 1 <= number <= len(records), "请核对技术方案版次")
    return records[number - 1]


def version(target, number, author=None):
    # The goal digest already includes the owning object and draft revision.
    return digest(["architecture", target, number, author])


def check_report(stage, report):
    if stage == "architecture-review":
        fields(report, ["verdict", "basis", "issues", "counterexample", "verification"], [])
        text_fields(report, "counterexample", "verification")
        require(life["assessment"](report) or (report["verdict"] == "fail" and report["issues"]),
                "技术评审通过须无未决项，退回须列问题")
        return
    fields(report, ["version", "detail", "source", "sha256", "baseline", "options", "choice",
                    "assumptions", "reconsider", "verification"], ["blockers"])
    life["string_list"](report.get("blockers", []))
    text_fields(report, "version", "detail", "source", "sha256", "choice", "reconsider", "verification")
    words(report["baseline"], "技术方案适用基线")
    life["string_list"](report["assumptions"])
    keys = set()
    for option in life["common"]["object_list"](report, "options"):
        names = ["id", "title", "benefit", "cost", "risk", "reason"]
        fields(option, names, [])
        text_fields(option, *names)
        life["identifier"](option["id"])
        require(option["id"] not in keys, "方案选项编号重复")
        keys.add(option["id"])
    require(report["choice"] in keys, "请指定本版候选中的推荐项")


def blockers(item, sol):
    previous = (row["reviews"][0]["report"] for row in item["solutions"][:sol["revision"] - 1]
                if row["target"] == sol["target"])
    return life["design_blockers"](sol["reviews"][0]["report"], previous)


def check_source(project, item, report, number):
    life["evidence"](project, report)
    path = life["project_source_name"](project, report["source"])
    for record in item.get("solutions", [])[:number - 1]:
        old = record["reviews"][0]["report"]
        require(old["version"] != report["version"] and life["project_source_name"](project, old["source"]) != path,
                "请保留旧方案，使用新版本名和新原件路径")


def author_for(item, number):
    return revision(item, number)["reviews"][0]


def binding(flow, item, stage, number, *, settling=False):
    require(life["owner"](flow.model, item) is item, "技术方案请使用所属需求标识，或独立任务标识")
    require(not item.get("deferred"), "任务已延期，请先核对范围")
    draft = flow.rules(item, collecting_failure=settling)
    if not settling:
        require("confirmed" not in draft, "正式架构评审须先补正目标并独立审核")
        report = life["latest"](draft["reviews"], "requirements")["report"]
        if "goal" in report:
            for task, rid in life["intents"]()["reviewed_tasks"](flow.model, item, draft, report):
                require(life["intents"]()["reviewed_id"](flow.model, task["intent"], report) == rid,
                        "需求授权已变化，请独立复核目标后再设计")
                life["intents"]()["verify"](flow, task)
        elif "intent" in item:
            raise ValueError("请独立复核本人授权和目标达成情况")
    target = life["target_version"](item)
    count = len(item.get("solutions", []))
    if stage == "architecture":
        require(number == count + 1 or (number == count and revision(item, number)["target"] == target),
                "技术方案须按下一版次交稿")
        return version(target, number)
    require(number == count, "仅可评审最新技术方案")
    author = author_for(item, number)
    report = flow.verify(author, version(target, number), "architecture", item)
    check_source(flow.project, item, report, number)
    return version(target, number, author)


def check_open(item, row):
    """A later edition cannot strand an author or a reviewer still holding the old one."""
    require(not any(other is not row and other["stage"] in STAGES
                    and other["state"] in ("pending", "running", "delivering")
                    for other in item["dispatches"].values()), "技术方案已有在途委派，请先结清原单")
    if row["stage"] == "architecture":
        require(row["round"] == len(item.get("solutions", [])) + 1, "请指定下一技术方案版次")
    else:
        require(len(revision(item, row["round"])["reviews"]) == 1, "已有技术评审，修订后请重新送审")


def record(item, row, proof):
    if row["stage"] == "architecture":
        item.setdefault("solutions", []).append({"revision": row["round"], "target": row["target"],
                                                 "reviews": [proof]})
    else:
        revision(item, row["round"])["reviews"].append(proof)


def decision_data(solution, archive):
    report = solution["reviews"][0]["report"]
    data = {k: solution[k] for k in ("revision", "target", "reviews")}
    if archive:
        data["approval"] = solution["approval"]
    return data, {"choice": report["choice"], "sha256": digest(data)}


def validate(model, item, check_record):
    """Only local consistency. Permission and evidence are checked against their originals at use."""
    drafts = {life["target_version"](item, d) for d in item.get("drafts", [])}
    for n, sol in enumerate(life["common"]["object_list"](item, "solutions"), 1):
        fields(sol, ["revision", "target", "reviews"], ["approval", "archive"])
        require(type(sol["revision"]) is int and sol["revision"] == n and sol["target"] in drafts,
                "技术方案版次或关联目标不符")
        records = life["common"]["object_list"](sol, "reviews")
        require(1 <= len(records) <= 2, "缺少技术方案或存在重复评审")
        for i, proof in enumerate(records):
            stage = STAGES[i]
            check_record(proof)
            require(proof["round"] == n and proof["task"] == item["id"], "技术方案归属或版次不符")
            check_report(stage, proof["report"])
            key = version(sol["target"], n, records[0] if i else None)
            row = life["verify_record"](model, proof, key, stage, task=item)
            require(row.get("target") == sol["target"], "技术方案依据与原始委派不符")
        for slot, action in (("approval", "solution"), ("archive", "archive-solution")):
            if slot not in sol:
                continue
            require(not blockers(item, sol), "技术方案仍有阻塞项，不能采用或归档")
            require(len(records) == 2 and life["assessment"](records[1]["report"])
                    and "approval" in sol, "未通过独立技术评审或缺采用决定")
            saved = life["get"](model["receipts"], sol[slot])
            data, expected = decision_data(sol, slot == "archive")
            rid = "receipt-" + life["decision_key"](action, item["id"], str(n), 0, data)[:24]
            require(saved["id"] == rid and saved["action"] == action and saved["object"] == item["id"]
                    and saved["round"] == 0 and saved["version"] == str(n) and saved["result"] == expected,
                    "技术方案决定与原件不符")


def reviewed(flow, item, sol):
    n = sol["revision"]
    author = sol["reviews"][0]
    report = flow.verify(author, version(sol["target"], n), "architecture", item)
    check_source(flow.project, item, report, n)
    require(not blockers(item, sol), "技术方案仍有阻塞项，请核对依据、提交新版并重新独立评审")
    review = life["latest"](sol["reviews"], "architecture-review")
    verdict = flow.verify(review, version(sol["target"], n, author), "architecture-review", item)
    require(life["assessment"](verdict), "技术方案未独立通过，请修订后送审")
    return report


def decision(flow, item, sol, *, archive=False, historical=False):
    """A historical choice can explain a later plan. Only a fresh start decision permits work."""
    slot, action = ("archive", "archive-solution") if archive else ("approval", "solution")
    report = sol["reviews"][0]["report"]
    data, result = decision_data(sol, archive)
    n = sol["revision"]
    hint = f'技术方案{n} 选项{life["display"](report["choice"])} 不开工'
    # A later release may replace the parent title. Keep the original decision sentence stable.
    target = next(d for d in item["drafts"] if life["target_version"](item, d) == sol["target"])
    subject = {"id": item["id"], "title": target["title"]}
    return flow.decision(action, subject, str(n), 0, data, hint, result, previous=sol.get(slot),
                         archived=historical)


def decide(flow, item, args, archive=False):
    require(args.round is None and not getattr(args, "when_passed", False), "技术方案只按版次确认，不指定交付轮次")
    require(life["owner"](flow.model, item) is item, "请按所属需求或独立任务确认技术方案")
    sol = revision(item, args.revision)
    flow.rules(item)
    require(not item.get("deferred") and sol is item["solutions"][-1]
            and sol["target"] == life["target_version"](item), "目标或技术方案已变，请核对最新版本")
    report = reviewed(flow, item, sol)
    if archive:
        require(sol.get("approval"), "归档前请先确认采用的技术方案")
        decision(flow, item, sol, historical=True)
    receipt = decision(flow, item, sol, archive=archive)
    sol["archive" if archive else "approval"] = receipt["id"]
    return {"revision": sol["revision"], **report, "review": sol["reviews"][1]["report"],
            "receipt": receipt, "authorizesStart": False}


def pinned(item, rd):
    sol = revision(item, rd["solution"])
    if life["human_review"](rd, "solution"):
        valid = sol.get("approval") and sol["approval"] == rd.get("solutionReceipt") and "solutionProof" not in rd
    else:
        review = life["latest"](sol["reviews"], "architecture-review")
        valid = (review and life["assessment"](review["report"]) and not blockers(item, sol)
                 and "solutionReceipt" not in rd and rd.get("solutionProof") == decision_data(sol, False)[1])
    require(sol["target"] == rd["target"] and valid, "技术方案采用依据或目标已变化")
    report = sol["reviews"][0]["report"]
    require(set(rd["baseline"]) == set(report["baseline"]), "适用基线已变化，请重新评估技术方案")
    return sol


def attach(flow, item, rd):
    rows = item.get("solutions", [])
    relevant = rows and rows[-1]["target"] == rd["target"]
    if not relevant and "solution" not in rd:
        return
    require(relevant and "solution" in rd and rows[-1]["revision"] == rd["solution"],
            "本轮须明确引用当前目标的最新技术方案版次")
    if life["human_review"](rd, "solution"):
        rd["solutionReceipt"] = rows[-1].get("approval")
        sol = pinned(item, rd)
        reviewed(flow, item, sol)
        decision(flow, item, sol, historical=True)
    else:
        reviewed(flow, item, rows[-1])
        rd["solutionProof"] = decision_data(rows[-1], False)[1]
        pinned(item, rd)


def started(task, rd):
    """Once issued, an implementation settles against its original decision, even after a redesign."""
    return any(row["stage"] == "develop" and row["round"] == rd["round"]
               and (row["state"] in ("pending", "running", "delivering", "done") or row.get("executor"))
               for row in task.get("dispatches", {}).values())


def check_current(item, rd):
    rows = item.get("solutions", [])
    if rows and rows[-1]["target"] == rd["target"]:
        require(rd.get("solution") == rows[-1]["revision"], "技术方案已更新，请按新版本重新准备本轮")


def verify_plan(flow, task, rd, *, starting=False):
    item = life["owner"](flow.model, task)
    if starting or not started(task, rd):
        check_current(item, rd)
    if "solution" not in rd:
        return None
    sol = pinned(item, rd)
    report = reviewed(flow, item, sol)
    if "solutionReceipt" in rd:
        decision(flow, item, sol, historical=True)
    return report


def pending(item, number=None):
    """Recover an unfinished design from its original request, even before the first draft exists."""
    rows = item.get("solutions", [])
    for row in item.get("dispatches", {}).values():
        if (row["stage"] not in STAGES or row["state"] == "done" or row.get("next")
                or number is not None and number != row["round"]):
            continue
        if row["state"] in ("failed", "uncreated"):
            expected = len(rows) + 1 if row["stage"] == "architecture" else len(rows)
            if row.get("target") != life["target_version"](item) or row["round"] != expected:
                continue
        yield {"object": item["id"], "revision": row["round"], "request": row["id"],
               "stage": row["stage"], "state": row["state"], "owner": row["owner"],
               "executor": row.get("executor"), "next": "先核对原请求、执行者、原件和收讫，不能重复派单"}


def describe(item, sol, *, model=None, task=None):
    """Historical status for the offline handbook, read-only map and resumption."""
    author = sol["reviews"][0]
    report = author["report"]
    issues = blockers(item, sol)
    if issues and not report.get("blockers"):
        report = dict(report, blockers=issues)
    review = life["latest"](sol["reviews"], "architecture-review")
    targets = [task or item] if task or "contexts" in item or not model else life["requirements"](model, item)
    automated = any(t.get("intent") and "solution" not in life["get"](
        model["receipts"], t["intent"])["result"]["terms"].get("review", []) for t in targets) if model else False
    status = ("已归档" if sol.get("archive") else "已采用" if sol.get("approval")
              else "需修订" if report.get("blockers") else "待独立评审" if not review
              else "需修订" if not life["assessment"](review["report"])
              else "已独立通过" if automated else "待本人选择")
    return {"revision": sol["revision"], "status": status,
            "current": sol is item["solutions"][-1] and sol["target"] == life["target_version"](item),
            "review": review["report"] if review else None, **report}

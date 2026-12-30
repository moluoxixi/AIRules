#!/usr/bin/env python3
"""维护任务、产品需求与产品功能的同源全景图。"""
import ast
from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path
import re
from runpy import run_path
import sys
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
common = run_path(str(HERE / "panorama.py"))
require = common["require"]
fields = common["fields"]
string = common["string"]
string_list = common["string_list"]
item_id = common["identifier"]
LEGACY = "project-panorama/1"
life = run_path(str(HERE / "lifecycle.py"))
SCHEMA = life["SCHEMA"]
summary = life["summary"]
by_id = life["get"]
digest = life["digest"]
now = life["now"]
GROUP = {"requirement": "requirements", "feature": "features", "task": "tasks"}


@lru_cache(maxsize=1)
def view():
    return run_path(str(HERE / "project_view.py"))


@lru_cache(maxsize=1)
def host():
    return run_path(str(HERE / "codex_host.py"))


def objects(value):
    require(isinstance(value, list) and all(isinstance(x, dict) for x in value), "需要对象列表")
    return value


def position(number, length):
    require(type(number) is int and 1 <= number <= length, "引用的修订或上下文不存在：" + str(number))
    return number - 1


def at_version(items, ref):
    fields(ref, ["id", "revision"], [])
    item_id(ref["id"])
    item = by_id(items, ref["id"])
    return item["versions"][position(ref["revision"], len(item["versions"]))]


def sourced(value):
    for key in ("detail", "source", "recordedAt"):
        string(value[key])
    binding = value["sourceBinding"]
    fields(binding, ["status"], ["sha256"])
    require(binding["status"] in ("bound", "missing", "unavailable", "external", "text"), "来源状态无效")
    if binding["status"] == "bound":
        require(isinstance(binding.get("sha256"), str) and
                re.fullmatch(r"[a-f0-9]{64}", binding["sha256"]), "来源摘要无效")
    else:
        require("sha256" not in binding, "未绑定的来源不能有摘要")


def validate(model):
    v2 = isinstance(model, dict) and model.get("schema") == SCHEMA
    fields(model, ["schema", "revision", *GROUP.values(), *(["receipts"] if v2 else [])], [])
    require(model["schema"] in (SCHEMA, LEGACY), "目录中已有其他格式，保留原件；请检查项目路径")
    require(type(model["revision"]) is int and model["revision"] >= 1, "项目版次无效")
    for group in GROUP.values():
        ids = set()
        for item in objects(model[group]):
            item_id(item.get("id"))
            string(item.get("title"))
            require(item["id"] not in ids, "同类标识重复：" + item["id"])
            ids.add(item["id"])
    for group in ("features", "requirements"):
        for item in model[group]:
            fields(item, ["id", "title", "versions"], life["REQ_FIELDS"] if v2 and group == "requirements" else [])
            versions = objects(item["versions"])
            require((not versions and group == "requirements" and v2) or
                    (versions and item["title"] == versions[-1].get("title")), "当前标题与最近修订不符")
            for n, v in enumerate(versions, 1):
                extra = ["features"] if group == "requirements" else ["environment", "role", "baseline"]
                fields(v, ["revision", "title", "detail", "source", "sourceBinding", "recordedAt", *extra],
                       ["proof", "delivery"] if v2 else [])
                require(type(v["revision"]) is int and v["revision"] == n, "产品修订必须连续")
                string(v["title"])
                sourced(v)
                if group == "features":
                    for k in extra:
                        string(v[k])
                else:
                    string_list(v["features"])
                    require(len(set(v["features"])) == len(v["features"]), "功能关联重复")
                    for key in v["features"]:
                        by_id(model["features"], key)
    for task in model["tasks"]:
        fields(task, ["id", "title", "detail", "source", "sourceBinding", "recordedAt", "contexts", "results"],
               life["TASK_FIELDS"] if v2 else [])
        sourced(task)
        for n, ctx in enumerate(objects(task["contexts"]), 1):
            fields(ctx, ["revision", "recordedAt", "requirements", "features", "baseline"], [])
            require(type(ctx["revision"]) is int and ctx["revision"] == n, "任务上下文必须连续")
            string(ctx["recordedAt"])
            string_list(ctx["baseline"])
            require(ctx["baseline"] or ctx["features"] or ctx["requirements"], "任务上下文为空")
            for group in ("requirements", "features"):
                seen = set()
                for ref in objects(ctx[group]):
                    at_version(model[group], ref)
                    pair = (ref["id"], ref["revision"])
                    require(pair not in seen, "固定版本关联重复")
                    seen.add(pair)
        for result in objects(task["results"]):
            fields(result, ["context", "detail", "source", "sourceBinding", "recordedAt"], ["gap"])
            sourced(result)
            if result["context"] is not None:
                position(result["context"], len(task["contexts"]))
            if "gap" in result:
                string(result["gap"])
    if v2:
        try:
            life["validate"](model)
        except (KeyError, TypeError, IndexError, AttributeError) as exc:
            raise ValueError("任务或回执字段无效，请保留原件并核对记录") from exc


def parse_ref(value):
    key, sep, version = value.rpartition("@")
    item_id(key)
    require(sep and re.fullmatch(r"[1-9][0-9]*", version), "请用 标识@修订号 固定历史版本")
    return {"id": key, "revision": int(version)}


def add_context(task, args):
    previous = task["contexts"][-1] if task["contexts"] else {}
    ctx = {"baseline": args.baseline if args.baseline is not None else previous.get("baseline", [])}
    for name in ("requirement", "feature"):
        raw = getattr(args, name)
        ctx[GROUP[name]] = ([parse_ref(ref) for ref in raw] if raw is not None else previous.get(GROUP[name], []))
    if not any(ctx.values()) or all(previous.get(key) == val for key, val in ctx.items()):
        return
    ctx.update(revision=len(task["contexts"]) + 1, recordedAt=now())
    task["contexts"].append(ctx)


def new_id(kind, key):
    return kind + "-" + digest(key)[:12]


def observation(args, project):
    return {"detail": args.detail if args.detail is not None else args.title, "source": args.source,
            "sourceBinding": common["source_binder"](project, project)(args.source)}


def pending_proposals(requirement, releases):
    """A partial release merges only the changes belonging to delivered tasks."""
    delivered = set()
    for target in reversed(requirement.get("drafts", [])):
        release = releases.get(life["target_version"](requirement, target))
        if not release:
            if target is life["current"](requirement):
                yield dict(target, id=requirement["id"])
                yield from target["changes"]
            continue
        pending = {d["task"] for d in release["deferred"]} - delivered
        if pending:
            if target is life["current"](requirement):
                yield dict(target, id=requirement["id"])
            included = life["delivered_changes"](target, release)
            scopes = {s for d in release["deferred"] if d["task"] in pending for s in d["scope"]}
            for change in target["changes"]:
                if change not in included and (change["task"] in pending if "task" in change
                                               else change["scope"] in scopes):
                    yield change
        delivered.update(t["task"] for t in release["tasks"])


def guard_fact(flow, item, fact, inputs, observed, *, separate=False):
    """A current literal or passing assertion can still belong to an unreleased change."""
    reason = "所补录的规则或依据属于未归档变更，请保留草案并走整项需求归档"
    versions = {v["delivery"]["target"]: (req, v)
                for req in flow.model["requirements"] for v in req["versions"] if "delivery" in v}
    releases = {key: version["delivery"] for key, (_, version) in versions.items()}
    replacements = {}
    details = {fact["detail"].strip(), observed.strip()}
    for requirement in flow.model["requirements"]:
        for proposed in pending_proposals(requirement, releases):
            if proposed["detail"].strip() not in details:
                continue
            require(item["id"] != proposed["id"], reason)
            if fact["title"] != proposed["title"]:
                continue
            distinct = (separate and "role" in fact and "role" in proposed
                        and (fact["environment"], fact["role"]) != (proposed["environment"], proposed["role"])
                        and fact["source"] != proposed["source"])
            if distinct and fact["sourceBinding"]["status"] == proposed["sourceBinding"]["status"] == "bound":
                distinct = set(flow.release_path(fact["source"])[1]).isdisjoint(flow.release_path(proposed["source"])[1])
            require(distinct, reason)

    # Evidence inputs are literal project paths, including extensionless
    # files. Match both spelling and file identity against candidate links.
    proofs = {}
    if fact["sourceBinding"]["status"] == "bound":
        for alias in flow.release_path(fact["source"])[1]:
            proofs[alias] = fact["sourceBinding"]["sha256"]
    for path, sha in inputs:
        proofs[path] = sha
        info = common["source_tools"]()[1]["local"](flow.project, path).stat()
        if info.st_ino:
            proofs[(info.st_dev, info.st_ino)] = sha
    dispatch = life["dispatcher"]()
    for task in flow.model["tasks"]:
        # A later release of this task may supersede an earlier draft at the same path.
        published = {}
        for rd in reversed(task.get("rounds", [])):
            released = releases.get(rd["target"], {}).get("tasks", [])
            # Archiving an independent task or linking it to a requirement is
            # not approval to publish its business rules. Only the exact delivery
            # included in a requirement release can supersede those bytes.
            if any(t["task"] == task["id"] and t["round"] == rd["round"] and t["delivery"] == rd.get("delivery")
                   for t in released):
                for f in rd["candidate"]["files"]:
                    path = flow.release_path(f["source"])[0]
                    published.setdefault((rd["object"], path), (rd["target"], f))
                    published.setdefault((task["id"], path), (rd["target"], f))
                continue
            reports = [r["report"] for r in rd["reviews"] if r["stage"] in ("develop", "fix")]
            reports.extend(rd[key]["report"] for key in ("implementation", "correction") if key in rd)
            if rd.get("candidate") and not reports:
                reports.append(rd["candidate"])
            for row in task.get("dispatches", {}).values():
                if row["round"] != rd["round"] or row["stage"] not in ("develop", "fix"):
                    continue
                stopped = row["state"] == "failed" and row.get("executor") and "written" not in row
                if stopped and row["stage"] == "fix" and "next" in row:
                    # A repair can first supply the stopped writer's inventory on retry.
                    progress = task["dispatches"][row["next"]]["progressSource"]
                    original = dispatch["before_repair"](task, row["batch"])
                    dispatch["fix_inventory"](flow, task, row, progress, baseline=original, current=False)
                    row = dict(row, written=progress)
                    stopped = False
                if stopped or row["state"] in ("pending", "running", "delivering"):
                    plan = by_id(rd["split"]["parts"], row["part"]) if "part" in row else row.get("batch", rd)
                    for path in plan.get("files", []):
                        require(proofs.keys().isdisjoint(flow.release_path(path)[1]), reason)
                    if not plan.get("files") and "pendingReport" not in row and "answer" not in row:
                        writing = (list(dispatch["uncollected_files"](flow, row))
                                   if row["state"] == "running" else [])
                        require(writing, "未归档的开发或修复单尚未核清写入范围，请先核收原单或核实停止进展")
                        reports.append({"files": writing})
                if "pendingReport" in row:
                    reports.append(row["pendingReport"])
                if "answer" in row:
                    reports.append(row["answer"])
                if "written" in row:
                    reports.append({"files": dispatch["written_files"](flow.project, row)})
            for report in reports:
                for f in report["files"]:
                    path, aliases = flow.release_path(f["source"])
                    # Compare by path and identity. A comment or an editor's atomic
                    # replacement must not turn a pending submission into a fact.
                    for alias in proofs.keys() & set(aliases):
                        prior = published.get((rd["object"], path))
                        require(prior, reason)
                        key, approved = prior
                        # Another task in the same requirement may have released newer bytes.
                        if key not in replacements:
                            req, version = versions[key]
                            replacements[key] = flow.later_files(req, version["revision"])
                        approved = replacements[key].get(path, approved)
                        require(approved["sha256"] == proofs[alias], reason)


def product_edit(flow, args, proof, inputs, observed):
    model, project = flow.model, flow.project
    kind = args.command
    items = model[GROUP[kind]]
    v = {"title": args.title, **observation(args, project), "proof": proof}
    if kind == "feature":
        v.update(environment=args.environment, role=args.role, baseline=args.baseline)
    if args.id:
        require(args.revision is not None, "更新前请读取该条目当前修订，并用 --revision 指定")
        item = by_id(items, args.id)
        if 0 <= args.revision < len(item["versions"]):
            saved = item["versions"][args.revision]
            require(all(saved.get(k) == value for k, value in v.items())
                    and (kind != "requirement" or args.feature is None or args.feature == saved["features"]),
                    "产品修订冲突；请重读现有修订再合并")
            return item, saved["revision"]
        require(args.revision == len(item["versions"]), "产品修订冲突；请重读现有修订再合并")
    else:
        require(args.revision is None, "创建新条目无需指定修订")
        matches = [] if args.new else [x for x in items if x["title"] == args.title]
        require(len(matches) <= 1, "同名条目有多个，请用 --id 选择：" + ", ".join(x["id"] for x in matches))
        item = matches[0] if matches else life["find"](items, new_id(kind, v))
        if item is None:
            item = {"id": new_id(kind, v), "title": args.title, "versions": []}
            items.append(item)
    previous = item["versions"][-1] if item["versions"] else {}
    if kind == "requirement":
        v["features"] = args.feature if args.feature is not None else previous.get("features", [])
    else:
        previous = next((x for x in reversed(item["versions"])
                         if (x["environment"], x["role"]) == (v["environment"], v["role"])), {})
    if all(previous.get(k) == val for k, val in v.items()) and item["title"] == v["title"]:
        return item, previous["revision"]
    require(args.id or not item["versions"],
            "已有同名条目：" + item["id"] + "；用 --id 和 --revision 更新，确实独立的业务条目可用 --new")
    guard_fact(flow, item, v, inputs, observed, separate=args.new or args.id is not None)
    v.update(revision=len(item["versions"]) + 1, recordedAt=now())
    item["versions"].append(v)
    item["title"] = args.title
    return item, v["revision"]


def task_resume(model, query):
    tasks = model["tasks"]
    def candidates(items):
        return {"candidates": [{k: x[k] for k in ("id", "title", "detail", "source")} for x in items]}

    if not query:
        return candidates(tasks)
    task = next((x for x in tasks if x["id"] == query), None)
    if not task:
        matches = ([x for x in tasks if query.casefold() == x["title"].casefold()]
                   or [x for x in tasks if query.casefold() in x["title"].casefold()])
        require(matches, "未找到任务，可查旧卡 .requirements/{active,archive}/ 或项目阅读器")
        if len(matches) > 1:
            return candidates(matches)
        task = matches[0]
    pinned = {"requirements": {}, "features": {}}
    linked = {"requirements": set(), "features": set()}
    for ctx in task["contexts"]:
        for group, versions in pinned.items():
            for ref in ctx[group]:
                linked[group].add(ref["id"])
                versions[f'{ref["id"]}@{ref["revision"]}'] = at_version(model[group], ref)
    if task.get("requirement"):
        linked["requirements"].add(task["requirement"])
    current = {"requirements": {}, "features": {}}
    for item in model["requirements"]:
        if item["id"] in linked["requirements"] and item["versions"]:
            latest = item["versions"][-1]
            current["requirements"][item["id"]] = latest
            linked["features"].update(latest["features"])
    for item in model["features"]:
        if item["id"] in linked["features"]:
            scopes = {(v["environment"], v["role"]): v for v in item["versions"]}
            current["features"][item["id"]] = list(scopes.values())
    return {"id": task["id"], "task": task, "pinned": pinned, "current": current}


def inspect_test_evidence(flow, task, rd, gate):
    """Explain a paused round only. Never replace the full delivery check or clear its pause."""
    dispatch = life["dispatcher"]()
    try:
        version = dispatch["previous_steps"](flow, task, rd, "test")
    except (ValueError, OSError) as exc:
        stages = "代码复审、联调及前置依据" if rd["integration"] == "required" else "代码复审及前置依据"
        raise ValueError(f"{stages}待核对。{exc}") from exc
    review = life["latest"](rd["reviews"], "test")
    report = flow.verify(review, version, "test", task)
    if rd.get("delivery"):
        require(rd["delivery"]["sha256"] == digest([version, review]), "交付摘要不符，请按当前成果复验")

    # The full receipt above binds all three claims. Check the observations and each
    # milestone independently so a missing acceptance log cannot erase a valid test.
    errors, results = [], {}
    try:
        dispatch["verify_bug_sources"](flow.project, report)
    except (ValueError, OSError) as exc:
        errors.append(f"测试{exc}")
    try:
        observations = {**review, "report": {**report, "milestones": []}}
        dispatch["execution_checks"](flow, task, rd, observations)
        if life["assessment"](report) and rd.get("delivery"):
            results["testing"] = "已通过"
        elif any(o["mode"] == "actual" and o["verdict"] == "fail" for o in report.get("observations", [])):
            results["testing"] = "未通过"
    except (ValueError, OSError) as exc:
        errors.append(f"测试实测待复验。{exc}")
    labels = {"deployment": "部署", "acceptance": "业务验收"}
    for row in common["object_list"](report, "milestones"):
        kind = row.get("kind")
        require(kind in labels, "请核对本轮部署和业务验收原件是否逐项唯一")
        label = labels.pop(kind)
        try:
            original = dispatch["original_record"](flow.project, row)
            dispatch["milestone_proof"](task, rd, review, row, original)
            results[kind] = "已通过" if row["verdict"] == "pass" else "未通过"
        except (ValueError, OSError) as exc:
            errors.append(f"{label}待复验。{exc}")
    # A later successful reread cannot turn a transient failure into a positive result.
    if errors or not rd.get("delivery"):
        gate.update(results)
    if errors:
        raise ValueError("。".join(errors))


def repair_next(writer):
    return f'重新核实授权后用 retry --previous {writer["id"]} 按原批次接手，不重复登记批次'


def show_dispatches(gate, task):
    """An open request is evidence of a dispatch, never of permission or a live process."""
    labels = {"pending": "待核实创建", "running": "执行中", "delivering": "待收讫"}
    active = [{k: row[k] for k in ("id", "stage", "state", "round", "dispatcher", "executor", "version") if k in row}
              for row in task.get("dispatches", {}).values()
              if row["state"] in labels and not any(row.get(k) for k in ("stale", "held", "next"))]
    if active:
        gate["inFlight"] = active
    if gate["status"] != "verified" or "merge" in gate:
        return
    current = [r for r in active if r["round"] == gate.get("round")
               and r["stage"] in ("develop", "pre", "integration", "post", "test")]
    if not current:
        # A started execution may have external effects. retry is limited to requests that never started.
        for row in task.get("dispatches", {}).values():
            if (row["round"] == gate.get("round") and row["stage"] in ("test", "integration")
                    and row["state"] == "failed" and row.get("executor") and not row.get("next")
                    and not life["delivered"](task).get("delivery")):
                gate.update(status="paused", reason=f'{view()["STAGES"][row["stage"]]}单 {row["id"]} 已停止',
                            next="请核对原单已执行的操作与环境，确认可安全复验后另开轮次，不重复派发")
                if row["stage"] == "test":
                    gate["testing"] = "已停止"
                break
        return
    for r in current:
        if r["stage"] in ("develop", "test"):
            gate["development" if r["stage"] == "develop" else "testing"] = labels[r["state"]]
    gate["next"] = "、".join(f'{view()["STAGES"][r["stage"]]}单 {r["id"]} {labels[r["state"]]}' for r in current)
    gate["next"] += "。请查原单与执行者，完成后按原单核收，不重复派发"


def resume_gate(flow, info, history):
    task = info["task"]
    rd = life["delivered"](task)
    keys = ("development", "testing", "deployment", "acceptance")
    gate = {"status": "paused", "basis": "本次只核对当前依据，各项操作仍须核实有效授权"}
    for key in keys:
        gate[key] = history[key] if history[key] in ("未开始", "未执行", "未记录") else "待复验"
    next_step = "先核对需求归属、当前目标和原件，补齐两项独立审核"
    try:
        obj = life["owner"](flow.model, task)
        info["drafts"] = obj.get("drafts", [])
        requests = []
        if any(row["stage"] in life["SOLUTION"] for row in obj.get("dispatches", {}).values()):
            requests = list(life["solutions"]()["pending"](obj))
        if requests:
            info["solutionRequests"] = requests
        if obj.get("solutions"):
            info["solutions"] = [life["solutions"]()["describe"](obj, sol, model=flow.model, task=task)
                                 for sol in obj["solutions"]]
        if task.get("deferred"):
            gate.update(reason="任务已延期，请保留原承诺", round=rd["round"], scope=rd["scope"],
                        next=f'核对接续条件并请本人确认 reopen {task["id"]} --round {rd["round"]}，再按新目标复审')
            if task["deferred"].get("checkpoint"):
                gate["pendingBugs"] = task["deferred"]["checkpoint"]["bugs"]
                gate["next"] = f'请本人确认 reopen {task["id"]} --round {rd["round"]}，核实原候选和原批次后继续修复、复验'
            return gate
        release = life["prior_release"](obj, task, rd)
        if release and rd["target"] != life["target_version"](obj):
            gate.update(reason="当前目标已变化，历史交付不能授权新工作", round=rd["round"], scope=rd["scope"],
                        release=release["revision"],
                        next=f'已收录在正式第{release["revision"]}版，仅供追溯。新工作须核对当前采用版并另开轮次')
            return gate
        if release:
            number = release["revision"]
            gate.update(round=rd["round"], scope=rd["scope"], release=number)
            next_step = f"请复核正式第{number}版的归档、原交付及前置任务"
            require(release is obj["versions"][-1], "正式需求修订冲突，请核对最新版本")
            flow.verify_release(obj, task, rd, release)
            flow.prerequisites(task, rd, historical=True)
            gate.update({key: history[key] for key in keys})
            gate.update(status="verified", next=f"本轮已收录在正式第{number}版。新工作请核对采用版、修订目标并另开轮次")
            return gate
        if "intent" in task:
            next_step = "核实当前需求授权，仅确认变更或缺失的权限"
            info["intent"] = life["get"](flow.model["receipts"], task["intent"])["result"]["terms"]
            life["intents"]()["verify"](flow, task)
            if task.get("minor", {}).get("receipt") == task["intent"] and not rd:
                next_step = "核对勘误原件与自检证据"
                life["verify_correction"](flow, task)
                gate.update({key: history[key] for key in keys})
                gate.update(status="verified", next=history["next"])
                return gate
            next_step = "请独立核对当前授权、目标达成、状态机和前后端逻辑"
        target = flow.rules(obj)
        if "intent" in task:
            life["intents"]()["goal_for"](flow.model, target, task["intent"])
        next_step = "请准备本轮范围、用例和方案"
        if not rd and info.get("solutions"):
            last = info["solutions"][-1]
            if last["current"]:
                next_step = "技术方案" + last["status"] + "，尚未开工"
                if obj["solutions"][-1].get("approval"):
                    life["solutions"]()["reviewed"](flow, obj, obj["solutions"][-1])
                    life["solutions"]()["decision"](flow, obj, obj["solutions"][-1], historical=True)
                    next_step += "。如需开发，先复核基线、范围和用例"
            else:
                next_step = "目标已变化，先重新评估原技术方案"
        if not rd and requests:
            next_step = requests[0]["request"] + " · " + requests[0]["next"]
        require(rd, next_step)
        gate.update(round=rd["round"], scope=rd["scope"])
        next_step = "请按暂停原因核对本轮范围、用例、方案、本人决定和前置交付"
        if rd.get("stop") == "plan" and rd.get("intent") == task.get("intent"):
            next_step = "请核对方案原件和当前基线，未授权开发"
            flow.round(task, rd["round"])
            flow.prerequisites(task, rd)
            life["solutions"]()["verify_plan"](flow, task, rd)
            if "cases" in rd:
                next_step = "请核对用例原件、审核结论和需本人确认的事项"
                flow.planning(task, rd, "cases")
                gate["cases"] = "已独立审核"
                if life["human_review"](rd, "cases"):
                    next_step = "请本人确认用例，不授权开发"
                    flow.approve(task, rd, "cases", recheck=True)
                    gate["cases"] = "本人已采用"
            if "plan" in rd:
                next_step = "请核对实施方案原件和阻塞项，未授权开发"
                flow.planning(task, rd, "start")
                gate["plan"] = "已核实"
                if "rollback" in rd:
                    gate.update(status="planned", next="已交付实施范围、正反例、只读依赖和回退方式，未授权开发")
                    return gate
            if "cases" in gate and "plan" in gate:
                gate.update(status="planned", next="方案与用例已完成，未授权开发，到此停止")
                return gate
            next_step = history["next"]
            raise ValueError("仅授权方案和用例，尚未全部完成，未授权开发")
        flow.execution(task, rd["round"])
        prior_fix = task["dispatches"][rd["priorFix"]["request"]] if rd.get("priorFix") else {}
        recheck = "请按暂停原因核对当前版本，补齐原件并复验后重新接续"
        if rd.get("delivery"):
            try:
                flow.finish(task, rd["round"])
            except (ValueError, OSError):
                # finish() can itself stop on a revoked decision. Only diagnose the
                # recorded evidence after confirming access is still current.
                flow.execution(task, rd["round"])
                next_step = recheck
                life["dispatcher"]()["checked_candidate"](flow, task, rd)
                gate["development"] = "已有实现"
                inspect_test_evidence(flow, task, rd, gate)
                raise
            gate.update({key: history[key] for key in keys})
        elif (task.get("batches") and task["batches"][-1]["status"] == "fixing"
              and (rd.get("candidate") or "next" in prior_fix)):
            next_step = "请核对修复批次和已写范围，补齐原件并复验，不能重复派发"
            writer = life["dispatcher"]()["inspect_charged_fix"](flow, task, rd)
            name = ("修复续单 " if "previous" in writer else "修复单 ") + writer["id"]
            if writer["state"] in ("failed", "uncreated"):
                next_step = (f'核实环境和授权后用新号 retry --previous {writer["id"]} --progress 恢复记录.json，'
                             '记录须含 task、request、version 和 detail')
                require(writer.get("executor"), name + " 未创建或未加载，保留原批次，暂停派发")
                if writer.get("written"):
                    next_step = repair_next(writer)
                    raise ValueError(name + " 已停止，已核实最新进展")
                next_step = "请用 stopped --progress 核实本单已写范围，无新进展时暂停派发"
                raise ValueError(name + " 已停止")
            if writer["state"] == "delivering":
                next_step = "请按原单核对收讫，收齐后独立复审和复测"
                raise ValueError(name + " 等待收讫")
            next_step = "请按原单核对实际执行者、最新交稿或停止进展，不能重复派发"
            raise ValueError(name + " 尚未结清")
        elif rd.get("candidate"):
            next_step = recheck
            dispatch = life["dispatcher"]()
            dispatch["checked_candidate"](flow, task, rd)
            gate["development"] = "已有实现"
            last = life["last_stage"](rd)
            if last == "test":
                inspect_test_evidence(flow, task, rd, gate)
            elif last in life["CHECKS"]:
                # Reuse the next dispatch's evidence chain. A real failure keeps
                # its own diagnosis once all supporting records check out.
                order = dispatch["check_order"](rd)
                require(last in order, "请核对当前联调阶段与本轮授权")
                if life["failed_check"](rd):
                    version = dispatch["previous_steps"](flow, task, rd, last)
                    dispatch["verified_step"](flow, task, rd, last, version)
                else:
                    dispatch["previous_steps"](flow, task, rd, order[order.index(last) + 1])
        elif rd.get("priorFix"):
            next_step = f'请核实原修复单 {prior_fix["id"]} 的终态、进展原件和原批次，不能重复派发'
            life["dispatcher"]()["verify_takeover"](flow, task, rd)
        elif rd.get("split"):
            dispatch = life["dispatcher"]()
            writers = dispatch["split_requests"](task, rd)
            if len(writers) < len(rd["split"]["parts"]):
                next_step = "请先核收已派原单，按最新技术方案准备新一轮"
                life["solutions"]()["check_current"](obj, rd)
            next_step = "请逐端核对原单、原件与文件内容，再由指定开发者汇总"
            if "git" in rd["split"]:
                merge = dispatch["next_merge"](flow, task, rd, writers.values())
                if merge:
                    gate["merge"] = merge
            else:
                for row in writers.values():
                    if row["state"] == "done":
                        report = dispatch["part_report"](task, rd, row, flow)
                        dispatch["code_files"](flow.project, report, rd, part=row["part"])
            gate["development"] = history["development"]
        next_step = history["next"]
        require(history["status"] != "blocked", next_step)
        gate.update(status="verified", next=history["next"])
        if "steps" in rd and rd.get("files") and not rd.get("candidate") and not any(
                row["stage"] == "develop" and row["round"] == rd["round"] for row in task.get("dispatches", {}).values()):
            gate["next"] = "负责人按核准范围实施、自测，使用 submit 提交本轮实现与自测原件"
        if "merge" in gate:
            gate["next"] = "请指定开发者核对并合入 merge.commit，再检查待合入的交稿"
        if prior_fix and not rd.get("candidate"):
            gate["next"] = repair_next(prior_fix)
        if gate["deployment"] == "未通过" or gate["acceptance"] == "未通过":
            gate["next"] = "核对未通过项及原始记录，请本人确认后续处理范围"
    except (ValueError, OSError) as exc:
        gate.update(reason=str(exc), next=next_step)
    return gate


def check_projection(page, model):
    recovery = (f'可单独读取 {page.with_name("model.json")}；'
                f'用 repair --revision {model["revision"]} 从该版模型恢复图页')
    try:
        actual = page.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise ValueError(f"无法读取全景图 {page}；{recovery}") from error
    require(any(actual == common["page_text"](candidate) for candidate in view()["published_pages"](model)),
            "全景图与模型不一致；" + recovery)


def _may_rebind(node, name):
    """Check visible writes without executing code or assuming a branch runs."""
    if isinstance(node, ast.Name):
        return node.id == name and isinstance(node.ctx, (ast.Store, ast.Del))
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return any(alias.name == "*" or (alias.asname or alias.name.split(".")[0]) == name
                   for alias in node.names)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        if node.name == name:
            return True
        # Defaults, decorators and bases are evaluated in the enclosing scope.
        for field, value in ast.iter_fields(node):
            if field == "body":
                continue
            children = value if isinstance(value, list) else (value,)
            if any(_may_rebind(child, name) for child in children if isinstance(child, ast.AST)):
                return True
        # Local assignments alone do not replace a module binding.
        return any(isinstance(child, ast.Global) and name in child.names
                   for child in ast.walk(node))
    if isinstance(node, ast.Lambda):
        return _may_rebind(node.args, name)
    if isinstance(node, ast.comprehension):
        # Comprehension targets are local, but assignment expressions can escape.
        return (_may_rebind(node.iter, name)
                or any(_may_rebind(test, name) for test in node.ifs))
    if isinstance(node, ast.ExceptHandler) and node.name == name:
        return True
    if isinstance(node, ast.AnnAssign) and node.value is None and isinstance(node.target, ast.Name):
        return _may_rebind(node.annotation, name)
    if sys.version_info >= (3, 10) and isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name == name:
        return True
    if sys.version_info >= (3, 10) and isinstance(node, ast.MatchMapping) and node.rest == name:
        return True
    return any(_may_rebind(child, name) for child in ast.iter_child_nodes(node))


def literal_fact(path, text, line, quote, detail):
    """Only claim a directly observable literal. Never infer a runtime result from text."""
    reason = "补录事实无法由此代码原文核实，请提供同版实测断言，拟议规则保留草案"
    require(path.suffix.lower() == ".py", reason)
    try:
        tree = ast.parse(text)
        compile(tree, str(path), "exec")
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise ValueError(reason) from exc
    for index, statement in enumerate(tree.body):
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)) and not statement.decorator_list:
            if len(statement.body) != 1 or not isinstance(statement.body[0], ast.Return):
                continue
            name = statement.name
            statement = statement.body[0]
        elif (isinstance(statement, ast.Assign) and len(statement.targets) == 1
              and isinstance(statement.targets[0], ast.Name)):
            name = statement.targets[0].id
        else:
            continue
        if (statement.lineno == statement.end_lineno == line and ast.get_source_segment(text, statement) == quote
                and isinstance(statement.value, ast.Constant) and isinstance(statement.value.value, str)
                and detail in (quote, statement.value.value)):
            try:
                require(not any(_may_rebind(later, name) for later in tree.body[index + 1:]), reason)
            except RecursionError as exc:
                raise ValueError(reason) from exc
            return statement.value.value
    raise ValueError(reason)


def fact(flow, args):
    path, sep, line = args.proof.rpartition(":")
    require(sep and line.isdecimal() and int(line) > 0, "补录依据应为项目内源码文件:行号")
    reader, evidence = common["source_tools"]()
    bound = life["source"](flow.project, path)
    if path.endswith(".json"):
        result = evidence["check"](SimpleNamespace(project=flow.project, receipt=path), flow.project.resolve())
        require(result["execution"] == "succeeded" and result["freshness"] == "current",
                "测试记录已失效，请回读当前版本")
        assertion = common["parse_json"](args.quote)
        life["text_fields"](assertion, "environment", "version", "input", "expected", "actual")
        checks = run_path(str(HERE / "atlas_assertion.py"))
        checks["check_real"](assertion)
        require(not checks["transport_only"](assertion["actual"]), "仅有执行或请求结果，不能补录业务事实")
        require(assertion["actual"] == assertion["expected"] == args.detail, "实测断言须与本次补录事实相符")
        if args.command == "feature":
            require(assertion["environment"] == args.environment and assertion["version"] == args.baseline
                    and assertion.get("role", args.role) == args.role, "实测断言与补录环境、版本或角色不符")
        path += evidence["OUTPUT_SUFFIX"]
        bound = {**life["source"](flow.project, path), "receipt": bound}
    source_path = reader["local_path"](flow.project.resolve(), path)
    raw = source_path.read_bytes()
    require(life["sha256"](raw).hexdigest() == bound["sourceBinding"]["sha256"], "读取期间补录依据发生变化")
    text = raw.decode("utf-8-sig")
    lines = text.splitlines()
    require(int(line) <= len(lines) and args.quote.strip() and args.quote.strip() == lines[int(line)-1].strip(),
            "补录依据与当前源码不符，拟议变更请保留在任务草案")
    inputs = [(path, bound["sourceBinding"]["sha256"])]
    observed = args.detail
    if "receipt" in bound:
        life["fresh"](flow.project, bound["receipt"])
        inputs.append((bound["receipt"]["source"], bound["receipt"]["sourceBinding"]["sha256"]))
        receipt = common["read_json"](reader["local_path"](flow.project.resolve(), bound["receipt"]["source"]))
        require(receipt["log"]["sha256"] == bound["sourceBinding"]["sha256"], "读取期间实测日志已变化")
        inputs.extend((f["path"], f["sha256"]) for f in receipt["inputs_after"]["files"] if f["kind"] == "file")
    else:
        observed = literal_fact(source_path, text, int(line), args.quote.strip(), args.detail)
    proof = {**bound, "line": int(line), "quote": args.quote}
    item, revision = product_edit(flow, args, proof, inputs, observed)
    content = {k: v for k, v in item["versions"][revision-1].items() if k != "recordedAt"}
    label = "业务功能" if args.command == "feature" else "需求条款"
    hint = f'{label} 第{revision}版 {life["display"](args.detail)} {life["display"](path)} 第{line}行'
    receipt = flow.decision("fact", item, str(revision), 0, content, hint, {"sha256": digest(content)})
    return {"kind": args.command, "id": item["id"], "revision": revision, "receipt": receipt, "proof": proof,
            "latestRevision": len(item["versions"])}


def assignment(flow, args):
    model = flow.model
    command = args.command
    if command == "register":
        observed = {"title": args.title, **observation(args, flow.project)}
        key = args.key or new_id("requirement", observed)
        item_id(key)
        obj = {"id": key, "title": args.title, "versions": [], "drafts": [], "references": []}
        receipt = flow.decision(command, obj, "0", 0, observed, "待审草案 " + life["display"](args.source),
                                {"sha256": digest(observed)})
        earlier = life["find"](model["requirements"], key)
        if not earlier:
            require(not life["find"](model["tasks"], key), "标识与现有任务冲突")
            obj["origin"] = {**observed, "recordedAt": now()}
            model["requirements"].append(obj)
        else:
            require(all(earlier.get("origin", {}).get(k) == v for k, v in observed.items()), "需求已存在，请用原标识补充")
        return {"id": key, "kind": "requirement", "receipt": receipt}
    if command == "link":
        task = by_id(model["tasks"], args.task)
        require(("intent" in task) == (args.data is not None), "历史任务沿用原决定，新版任务请明确确认变更后的范围")
        require(args.data is not None or args.baseline or args.requirement or args.feature or args.new_requirement,
                "请指定新关联的固定版本或当时的系统基线")
        observed = {}
    else:
        observed = {"title": args.title, **observation(args, flow.project)}
        task = {"id": args.key or new_id("task", [observed, args.requirement, args.new_requirement]),
                **observed, "recordedAt": now(), "contexts": [], "results": []}
        item_id(task["id"])
        require(not life["find"](model["requirements"], task["id"]), "标识与现有需求冲突")
    prior = life["owner"](model, task)
    choice = args.requirement or []
    require(len(choice) <= 1 and not (choice and args.new_requirement), "请确认单一需求归属")
    owner = None
    base = 0
    if args.new_requirement:
        key = new_id("requirement", [task["id"], args.new_requirement])
        owner = life["find"](model["requirements"], key)
        if not owner:
            owner = {"id": key, "title": args.new_requirement, "versions": [], "drafts": [], "references": []}
            model["requirements"].append(owner)
    elif choice:
        key, sep, raw = choice[0].rpartition("@")
        require(sep and raw.isdecimal(), "请指定已核对的需求标识@正式修订，尚无正式版用 @0")
        owner = by_id(model["requirements"], key)
        base = int(raw)
        require(base == len(owner["versions"]), "需求修订冲突，请核对当前版本")
    elif prior is not task:
        owner = prior
        base = len(owner["versions"])
    if prior is not task:
        require(prior is owner, "已关联任务不能脱离或改换原需求，请按范围另行拆分")
    params = {**observed, "requirement": owner["id"] if owner else None, "base": base,
              "new": args.new_requirement, "baseline": args.baseline, "features": args.feature}
    hint = ("新建" if args.new_requirement else "补充") + (life["display"](owner["title"]) + " " + owner["id"]
            + " 正式版" + str(base)) if owner else "独立任务"
    extra = {}
    correcting = False
    if base == 0:
        args = deepcopy(args)
        args.requirement = None
    if args.data is not None:
        updated = deepcopy(task)
        add_context(updated, args)
        data = {"terms": args.data, "association": hint, "context": len(updated["contexts"]), "base": base, "protocol": 32,
                "requirement": params["requirement"], "previous": task.get("intent")}
        if command == "link":
            old = life["intents"]()["recorded"](model, task, task["intent"])
            if data["base"] == old["base"] and data["requirement"] == old["requirement"]:
                data["association"] = old["association"]
            same_context = all(data[k] == old[k] for k in ("context", "base", "requirement"))
            if same_context and data["terms"] == old["terms"]:
                receipt, question = life["intents"]()["resume"](flow, task, old)
                return {"id": task["id"], "kind": "task", "context": len(task["contexts"]) or None,
                        "requirement": params["requirement"], "receipt": receipt, "question": question}
            correcting = same_context and all(data["terms"].get(k) == old["terms"][k] for k in ("scope", "environment"))
        if "delta" in args.data:
            life["intents"]()["validate"](args.data)
            require(command == "link", "差异复核须用 link 接续原方案或交付")
            previous, data["planKey"] = life["intents"]()["delta_basis"](updated, data)
            require(previous == life["delivered"](task) and previous["revision"] == len(task["drafts"]),
                    "请按最新方案或交付接续")
            if previous.get("delivery"):
                flow.finish(task, previous["round"])
            else:
                flow.round(task, previous["round"])
                flow.planning(task, previous, "start")
                if "cases" in previous:
                    flow.planning(task, previous, "cases")
        receipt, question = life["intents"]()["decide"](flow, updated, data)
        extra = {"question": question}
    else:
        receipt = flow.decision(command, task, str(base), 0, params, hint, {"sha256": digest(params)})
    if command == "link" and receipt["id"] in flow.replayed:
        return {"id": task["id"], "kind": "task", "context": receipt.get("context"),
                "requirement": params["requirement"], "receipt": receipt}
    if command == "link":
        require(not task.get("deferred", {}).get("checkpoint"), "请先恢复延期任务，核对原候选和缺陷")
        outstanding = [b for b in task.get("bugs", []) if b["status"] != "closed"]
        if args.data is not None and outstanding and not any(b["status"] == "fixing" for b in outstanding):
            require(same_context and data["terms"]["environment"] == old["terms"]["environment"],
                    "未完缺陷须保留原归属、基线和环境")
            require(all(b["scope"] in data["terms"]["scope"] for b in outstanding),
                    "未完缺陷的受影响端不可移除，请先修复或保留缺陷延期")
            life["protect_round"](task, flow.project, preserve_open=True)
        elif correcting:
            life["protect_correction"](flow, prior, task)
        else:
            life["protect_round"](task, flow.project)
    if command == "open":
        earlier = life["find"](model["tasks"], task["id"])
        if earlier:
            require(("intent" in earlier) == (args.data is not None)
                    and (args.data is None or earlier["intent"] == receipt["id"]),
                    "不能覆盖原任务的授权，请按原决定续接或只确认差异")
            require(all(r["id"] == receipt["id"] for r in model["receipts"]
                        if r["action"] == "open" and r["object"] == task["id"]),
                    "相同任务的初始登记内容冲突，变更依据请用 link")
            require(all(earlier.get(k) == v for k, v in observed.items()) and earlier.get("requirement") == params["requirement"],
                    "任务已有不同来源或归属，请查重")
            return {"id": earlier["id"], "kind": "task", "context": len(earlier["contexts"]) or None,
                    "requirement": params["requirement"], "receipt": receipt}
        model["tasks"].append(task)
    if command == "link" and owner and prior is task:
        refs = [r["id"] for r in model["receipts"] if r["object"] == task["id"] and r["action"] == "task"]
        owner.setdefault("references", []).append({"task": task["id"], "context": len(task["contexts"]),
                                                    "receipts": refs, "adopted": base, "decision": receipt["id"]})
    task["requirement"] = params["requirement"]
    add_context(task, args)
    if args.data is not None:
        rd = life["delivered"](task)
        if "delta" in args.data:
            target = life["intents"]()["delta_target"](task, receipt)
            task["drafts"].append(target)
            extra.update(delta=target["delta"], revision=target["revision"], version=life["target_version"](task))
        elif (command == "link" and rd and rd.get("stop") == "plan" and rd["intent"] == task["intent"]
              and "rollback" in rd and correcting and data["terms"]["stop"] == "delivery" and not data["terms"].get("review")):
            raise ValueError("简案转开发请列明 delta，经独立差异复核后开工")
        elif (command == "link" and rd and rd.get("stop") == "plan" and rd["intent"] == task["intent"]
              and life["intents"]()["extends_plan"](old, data)):
            # Preserve the original scope of the design and case receipts. Start and
            # every subsequent execution still require the newly verified decision.
            rd.update(planningIntent=rd["intent"], intent=receipt["id"], stop="delivery")
            extra["continuedRound"] = rd["round"]
        task["intent"] = receipt["id"]
        if command == "open" and "expectations" in args.data:
            task["drafts"] = [life["intents"]()["confirmed_target"](task, receipt)]
            extra["confirmed"] = receipt["id"]
    elif command == "link":
        receipt["context"] = len(task["contexts"]) or None
    return {"id": task["id"], "kind": "task", "context": len(task["contexts"]) or None,
            "requirement": params["requirement"], "receipt": receipt, **extra}


def mutate(flow, args):
    if args.command == "upgrade":
        existing = next((r for r in flow.model["receipts"] if r["action"] == "upgrade"), None)
        if existing:
            return {"id": "tasks", "kind": "project", "receipt": existing}
        original = {k: v for k, v in flow.model.items() if k != "receipts"}
        original["schema"] = LEGACY
        version = str(original["revision"])
        proof = {"sha256": digest(original)}
        receipt = flow.decision("upgrade", {"id": "project", "title": "保留原版本和历史"}, version, 0,
                                proof, "当前项目修订" + version, proof)
        return {"id": "tasks", "kind": "project", "receipt": receipt}
    if args.command in ("requirement", "feature"):
        return fact(flow, args)
    if args.command in ("open", "register", "link"):
        return assignment(flow, args)
    if args.command == "result":
        task = by_id(flow.model["tasks"], args.task)
        require(args.context is not None or len(task["contexts"]) <= 1,
                "任务有多个历史上下文，请用 --context 指定本次结果实际采用的编号")
        number = args.context if args.context is not None else (len(task["contexts"]) or None)
        result = {"context": number, **observation(args, flow.project)}
        if args.gap is not None:
            result["gap"] = args.gap
        if not any({k: v for k, v in row.items() if k != "recordedAt"} == result for row in task["results"]):
            task["results"].append({**result, "recordedAt": now()})
        return {"id": task["id"], "kind": "task", "context": number}
    return life["mutate"](flow, args)


def read_model(model_path, page_path, repair=False):
    if model_path.exists():
        model = common["read_json"](model_path)
        validate(model)
        if not repair:
            check_projection(page_path, model)
        return model
    require(not page_path.exists(), f"图页缺少配对模型；请从备份恢复 {model_path} 后运行 check")
    return {"schema": SCHEMA, "revision": 0, "tasks": [], "requirements": [], "features": [], "receipts": []}


def preview_candidates(model):
    return {group: [{"id": x["id"], "title": x["title"],
                     "source": x.get("source") or (x["versions"][-1]["source"] if x.get("versions")
                                                  else x.get("origin", {}).get("source")),
                     "revision": len(x.get("versions", []))}
                    for x in model[group]] for group in ("requirements", "tasks")}


def publish_creation(model_path, page_path, data, page):
    """Commit a create instruction last. Never infer a missed handoff from a stale page."""
    original = model_path.read_bytes()
    common["atomic"](page_path, page)
    try:
        common["atomic"](model_path, data)
    except BaseException:
        # Still holding the writer lock, and no instruction has left execute().
        # A failed write may already have replaced the file. Undo only our own
        # exact bytes. repair can always rebuild the page from the surviving model.
        common["safe_pair"](model_path.parent)
        if model_path.read_bytes() == data:
            common["atomic"](model_path, original)
        raise


def execute(args):
    project = Path(args.project).absolute()
    require(project.is_dir(), "项目目录不存在")
    card = project / ".requirements" / "panorama"
    model_path, page_path = common["safe_pair"](card)
    paths = {"model": str(model_path), "handbook": str(page_path)}
    if args.command == "replay":
        model = read_model(model_path, page_path)
        return life["dispatcher"]()["replay"](project, model, args)
    if args.command in ("resume", "check", "solutions"):
        model = read_model(model_path, page_path)
        if not model["revision"] and args.command != "solutions":
            require(args.command == "resume" and not args.task,
                    "未找到项目任务，可查旧卡 .requirements/{active,archive}/ 或项目阅读器")
            return {"candidates": []}
        if args.command == "solutions":
            require(args.revision is None or args.task, "指定技术方案版次时请同时指定所属对象")
            entries, requests = [], []
            selected = life["subject"](model, args.task) if args.task else None
            items = [life["owner"](model, selected)] if selected else [
                *model["requirements"], *model["tasks"]]
            for item in items:
                editions = item.get("solutions", [])
                requests.extend(life["solutions"]()["pending"](item, args.revision))
                if args.revision is not None:
                    if requests and args.revision == len(editions) + 1:
                        continue
                    editions = [life["solutions"]()["revision"](item, args.revision)]
                for sol in reversed(editions):
                    entries.append({"object": item["id"], "title": item["title"],
                                    **life["solutions"]()["describe"](item, sol, model=model,
                                                                     task=selected if selected and "contexts" in selected else None)})
            return {"solutions": entries, "solutionRequests": requests,
                    "basis": "离线历史，采用或开工前须核对原件、版本和本人决定",
                    **paths, "projectRevision": model["revision"]}
        info = task_resume(model, args.task) if args.command == "resume" else {}
        if "id" in info:
            paths["handbook"] += "#task-" + info["id"]
            if model["schema"] == SCHEMA:
                history = {"basis": "离线历史记录，仅供追溯。当前依据请查看 gate", **summary(model, info["task"])}
                gate = resume_gate(life["Workflow"](model, project, host()), info, history)
                show_dispatches(gate, info["task"])
                # A valid start or a valid candidate is not a verified delivery.
                if history["round"]:
                    gate["deliveryVerified"] = (gate["status"] == "verified" and gate["development"] == "已交付"
                                                and gate["testing"] == "已通过" and not gate.get("inFlight"))
                if history["status"] == "delivered" and history["round"]:
                    history["next"] = "历史交付仅供追溯，当前接续请查看 gate.next"
                info = {"gate": gate, "status": history, **info}
        return {**info, **paths, "projectRevision": model["revision"]}
    preview = getattr(args, "preview", False)
    if hasattr(args, "data") and isinstance(args.data, str):
        args.data = common["parse_json"](sys.stdin.read() if args.data == "-" else args.data)
    if hasattr(args, "round") and args.round is not None:
        require(args.round > 0, "请指定正整数交付轮次")
    if args.command in ("feature", "requirement"):
        require(args.proof and args.quote, "禁止无任务直写正式说明；请走 draft，补录既有事实须有本人决定和 --proof、--quote")
    def apply(model):
        if model["schema"] == LEGACY:
            require(args.command in ("upgrade", "open", "register", "link", "feature", "requirement"),
                    "旧版记录保持只读，请先用 upgrade --preview 核对保存新版的范围")
        if args.command == "upgrade":
            require(model["schema"] == LEGACY or any(r["action"] == "upgrade" for r in model["receipts"]),
                    "已是项目全景新版")
        model["schema"] = SCHEMA
        model.setdefault("receipts", [])
        flow = life["Workflow"](model, project, host(), preview)
        if not preview and args.command not in ("open", "register", "link", "feature", "requirement", "dispatch"):
            flow.host["main_thread"](project)
        try:
            info = mutate(flow, args)
        except (KeyError, IndexError, TypeError, AttributeError, StopIteration) as exc:
            raise ValueError("缺少有效的当前版本或原始记录，请核对登记、回执和阶段：" + str(exc)) from exc
        return info, flow.sentences

    if preview:
        model = read_model(model_path, page_path)
        candidates = preview_candidates(model)
        info, prompts = apply(model)
        info.pop("receipt", None)
        info.pop("receipts", None)
        if args.command == "dispatch":
            info["effect"] = "preview"
        return {"preview": True, "decisions": prompts, "selected": info, "candidates": candidates,
                "projectRevision": model["revision"]}
    if not card.is_dir():
        require(args.command in ("open", "register", "requirement", "feature"), "尚未建立项目全景图，请先确认归属")
        initial = read_model(model_path, page_path)
        apply(initial)
        initial["revision"] = 1
        validate(initial)
        card.mkdir(parents=True, exist_ok=True)
    with common["writer_lock"](card):
        common["safe_pair"](card)
        model = read_model(model_path, page_path, args.command == "repair")
        if args.command == "repair":
            require(model["revision"] > 0 and args.revision == model["revision"], "项目修订冲突")
            common["atomic"](page_path, view()["render"](model).encode())
            return {**paths, "projectRevision": model["revision"]}
        first_write = not model["revision"]
        if first_write:
            require(not any(p.name != ".panorama-write.lock" for p in card.iterdir()), "全景目录已有其他文件，保留原件")
        before = common["canonical"](model)
        info, _ = apply(model)
        if common["canonical"](model) != before:
            model["revision"] += 1
            validate(model)
            page = view()["render"](model).encode()
            data = (json.dumps(model, ensure_ascii=False, separators=(",\n", ": ")) + "\n").encode()
            # The JSON and its authorization receipts commit together. repair always projects that exact revision.
            common["safe_pair"](card)
            if info.get("effect") == "create":
                publish_creation(model_path, page_path, data, page)
            elif first_write:
                require(not any(p.name != ".panorama-write.lock" for p in card.iterdir()), "全景目录已有其他文件，保留原件")
                common["atomic"](model_path, data, create_only=True)
                common["atomic"](page_path, page, create_only=True)
            else:
                common["atomic"](model_path, data)
                common["atomic"](page_path, page)
        kind = info.pop("kind")
        paths["handbook"] += "#tasks" if kind == "project" else "#" + kind + "-" + info["id"]
        if info.get("latestRevision"):
            paths["handbook"] += "@v" + str(info["revision"])
        return {**info, **paths, "projectRevision": model["revision"]}


def cli():
    parser = common["console"]["ConsoleParser"](description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd(), help="项目根目录；本地来源相对于这里")
    cmds = parser.add_subparsers(dest="command", required=True)
    replay = cmds.add_parser("replay", help="按锁定候选和业务契约回读独立实测输入")
    replay.add_argument("task")
    for argument in ("request", "candidate-key", "contract-key"):
        replay.add_argument("--" + argument, required=True)
    for name, usage in (("open", "新开任务卡"), ("resume", "按标识/标题接手；省略条件则列出候选"),
                        ("requirement", "有据补录现行需求"), ("feature", "有据补录现行功能"),
                        ("register", "仅登记待审需求卡，尚未拆分任务"),
                        ("link", "为任务固定当时使用的版本和基线"), ("result", "把结果、证据和遗留关联到当时的上下文"),
                        ("check", "核对 JSON、引用和人读图页"), ("repair", "用指定版次的 JSON 重新生成图页")):
        p = cmds.add_parser(name, help=usage, description=usage)
        if name in ("resume", "link", "result"):
            p.add_argument("task", nargs="?" if name == "resume" else None)
        if name in ("open", "register", "requirement", "feature", "link"):
            p.add_argument("--preview", action="store_true", help="只读列出候选、范围、确认句")
        if name in ("open", "register", "requirement", "feature"):
            p.add_argument("--title", required=True)
        if name in ("open", "register"):
            p.add_argument("--key", help="明确的业务标识；默认按所选来源和对象生成")
        if name in ("open", "register", "requirement", "feature", "result"):
            p.add_argument("--source", required=True, help="原话、外部地址或项目根相对文件")
            p.add_argument("--detail", required=name not in ("open", "register"), help="任务原话、采用的需求条款、实测观察或结果")
        if name in ("requirement", "feature"):
            p.add_argument("--proof", help="既有实现或测试断言的相对路径:行号")
            p.add_argument("--quote", help="当前原件上该行的准确引文")
            identity = p.add_mutually_exclusive_group()
            identity.add_argument("--id", help="已有产品条目标识；新建时由工具生成")
            identity.add_argument("--new", action="store_true", help="明确创建一个独立的同名产品条目")
            p.add_argument("--revision", type=int, help="更新前的条目 latestRevision；回执中 revision 才是本次采用的版本")
        if name == "requirement":
            p.add_argument("--feature", action="append", help="受该版需求影响的功能标识；省略则保留已有关系")
            p.add_argument("--clear-features", action="store_const", const=[], dest="feature",
                           help="明确移除新版需求的所有功能关联")
        if name == "feature":
            for flag in ("environment", "role", "baseline"):
                p.add_argument("--" + flag, required=True)
        if name in ("open", "link"):
            p.add_argument("--data", help="本人确认的业务结果、反例和停止点 JSON，- 表示标准输入")
            p.add_argument("--new-requirement", help="人工确认同时新建的需求名称")
            for flag in ("requirement", "feature"):
                p.add_argument("--" + flag, action="append", help="可重复：固定的标识@修订；省略沿用上一上下文")
            p.add_argument("--baseline", action="append", help="当时的仓库/提交、部署/环境或未知范围，可重复")
        if name == "result":
            p.add_argument("--context", type=int, help="结果所依据的任务上下文编号；有多个时须指定")
            p.add_argument("--gap", help="待验证的范围、未决的问题或下一步")
        if name == "repair":
            p.add_argument("--revision", required=True, type=int)
    p = cmds.add_parser("solutions", help="只读查看技术方案、取舍和重评条件")
    p.add_argument("task", nargs="?", help="需求或任务标识，省略列出全部")
    p.add_argument("--revision", type=int, help="技术方案版次")
    p = cmds.add_parser("upgrade", help="获准后将项目全景保存在新版结构")
    p.add_argument("--preview", action="store_true")
    for name, usage in (("draft", "修订需求或独立目标草案"), ("prepare", "启动经审目标的新交付轮次"),
                        ("submit", "负责人提交本人实现和自测原件"), ("dispatch", "查重、核权并登记原生委派与收讫"), ("approve", "核验授权和工程审核，保留指定人审"),
                        ("revise", "退回用例或方案，重新委派"), ("archive", "核对单独授权并按对象归档"),
                        ("defer", "保留承诺和接续条件，明确延期"), ("reopen", "按新范围恢复延期任务"),
                        ("minor", "记录已授权的局部改字与自检")):
        p = cmds.add_parser(name, help=usage, description=usage)
        p.add_argument("task", help="任务标识；草案、设计及整项操作也可使用需求标识")
        if name in ("prepare", "submit", "dispatch", "approve", "revise", "archive", "defer", "reopen"):
            p.add_argument("--round", type=int, required=name not in ("approve", "archive"), help="交付轮次，架构派单填方案版次")
        if name in ("approve", "archive", "defer", "reopen", "minor", "submit", "dispatch"):
            p.add_argument("--preview", action="store_true", help="只读查看本轮授权句")
        if name in ("draft", "archive", "approve"):
            p.add_argument("--revision", type=int, required=name == "draft", help="目标草案修订，首次为 0。solution 指技术方案版次")
        if name in ("draft", "prepare", "submit", "dispatch", "minor"):
            p.add_argument("--data", required=name != "dispatch", help="结构化 JSON，- 表示标准输入")
        if name == "submit":
            p.add_argument("--bug", help="负责人首次修复的单一已登记缺陷")
        if name == "dispatch":
            p.add_argument("stage", choices=list(life["ROLES"]))
            p.add_argument("--request", required=True, help="本任务内唯一的原请求标识")
            p.add_argument("--action", required=True, choices=("open", "proxy-open", "created", "collect", "blind", "receipt", "ack", "inspect",
                           "unknown", "uncreated", "proxy", "stopped", "retry", "summarize"))
            for key in ("owner", "owner-role", "thread", "previous", "progress"):
                p.add_argument("--" + key)
            p.add_argument("--by", choices=("owner", "main"), default="main")
            p.add_argument("--bug", action="append", help="本批缺陷，可重复")
        if name == "defer":
            p.add_argument("--reason", required=True)
            p.add_argument("--next", required=True)
        if name == "approve":
            p.add_argument("kind", choices=("cases", "start", "both", "solution"))
        if name == "revise":
            p.add_argument("kind", choices=("cases", "plan"))
            p.add_argument("--generation", type=int, default=1, help="退回的原稿次，省略只对应首稿")
        if name == "archive":
            p.add_argument("kind", choices=("prd", "ui", "task", "requirement", "solution"))
            p.add_argument("--when-passed", action="store_true", help="预先确认本轮按已审用例全部实测通过后归档")
    return parser


def main(argv=None):
    args = cli().parse_args(argv)
    try:
        common["console"]["print_json"](execute(args))
        return 0
    except (OSError, ValueError) as error:
        common["print_message"](str(error), sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

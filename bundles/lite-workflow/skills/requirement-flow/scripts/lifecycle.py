"""Current targets, delivery rounds and trusted decisions in a project panorama."""
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import re
from runpy import run_path
from types import SimpleNamespace
from unicodedata import normalize


HERE = Path(__file__).resolve().parent
common = run_path(str(HERE / "panorama.py"))
require = common["require"]
fields = common["fields"]
identifier = common["identifier"]
string = common["string"]
string_list = common["string_list"]
canonical = common["canonical"]
SCHEMA = "project-panorama/2"
# Older project-panorama/2 data can contain limit, budget and retired receipts.
# Preserve them verbatim for history. They can neither block nor authorize work.
TASK_FIELDS = ("requirement", "drafts", "rounds", "dispatches", "bugs", "batches", "limit",
               "deferred", "references", "budget", "minor", "solutions", "intent")
REQ_FIELDS = ("drafts", "references", "dispatches", "origin", "solutions")
SOLUTION = ("architecture", "architecture-review")
ROLES = {"requirements": "lw-pm-review", "archive-prd": "lw-pm-review", "archive-ui": "lw-pm-review",
         "archive-requirement": "lw-pm-review", "cases": "lw-tester", "plan": "lw-developer",
         "design": "lw-test-designer", "pre": "lw-code-reviewer", "post": "lw-code-reviewer",
         "develop": "lw-developer", "integration": "lw-developer", "test": "lw-tester",
         "fix": "lw-bugfix", "pm": "lw-pm", "ui": "lw-ui", **dict.fromkeys(SOLUTION, "lw-architect")}
PRODUCT = ("requirements", "archive-prd", "archive-ui", "archive-requirement")
FEATURE_FIELDS = ("title", "source", "sourceBinding", "detail", "environment", "role", "baseline")
REQUIRED = {"state": ("success", "refusal", "failure", "cancel", "duplicate", "concurrency"),
            "logic": ("trigger", "authority", "write", "readback", "feedback", "recovery")}
LABELS = {"open": "登记任务", "register": "新建需求", "link": "补充关联", "cases": "采用用例",
          "intent": "需求并授权", "renew": "继续原授权",
          "upgrade": "保存项目全景新版结构", "solution": "采用技术方案", "archive-solution": "归档技术方案",
          "start": "按方案开工", "prd": "归档需求说明", "ui": "归档原型", "task": "归档任务",
          "requirement": "归档整项需求", "defer": "延期任务",
          "reopen": "恢复延期任务", "fact": "补录现有事实", "minor": "按现有规则局部改字并自检"}


@lru_cache(maxsize=1)
def verification():
    return run_path(str(HERE / "verification.py"))


@lru_cache(maxsize=1)
def intents():
    return run_path(str(HERE / "intent.py"))


@lru_cache(maxsize=1)
def solutions():
    return run_path(str(HERE / "solutions.py"))


@lru_cache(maxsize=1)
def dispatcher():
    return run_path(str(HERE / "task_dispatch.py"))


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def find(items, key):
    return next((item for item in items if item["id"] == key), None)


def get(items, key):
    item = find(items, key)
    require(item is not None, "没有找到标识：" + str(key))
    return item


def words(values, label):
    string_list(values)
    require(values and len(set(values)) == len(values), label + "需要非空、不重复的列表")
    return values


def text_fields(row, *keys):
    require(isinstance(row, dict), "需要 JSON 对象")
    for key in keys:
        string(row.get(key))


def natural(n, label):
    require(type(n) is int and n >= 0, label + "需要非负整数")
    return n


def owner(model, task):
    if task.get("requirement"):
        return get(model["requirements"], task["requirement"])
    if "contexts" in task:
        links = {r["id"] for c in task["contexts"] for r in c["requirements"]}
        require(len(links) <= 1, "旧任务涉及多张需求；请逐项查明归属后拆分，不能按独立任务执行")
        if links:
            return get(model["requirements"], next(iter(links)))
    return task


def subject(model, key):
    item = find(model["tasks"], key)
    return item if item is not None else get(model["requirements"], key)


def current(item):
    require(item.get("drafts"), "暂停执行；请补充目标、范围和验收条件，再独立审核状态机和前后端逻辑闭环")
    return item["drafts"][-1]


def target_version(item, target=None):
    target = current(item) if target is None else target
    return digest({"object": item["id"], "draft": {k: v for k, v in target.items() if k != "reviews"}})


def ui_review(model, item, target, report=None, *, flow=None):
    """Reuse only coverage. The new UI reviewer must supply every verdict, issue and basis."""
    require(target["revision"] > 1 and target.get("ui") and target.get("prd"), "缺少可复用的已审产品稿")
    prior = item["drafts"][target["revision"] - 2]

    def business(draft):
        # New feature IDs include the draft revision. Existing IDs remain binding.
        data = {k: v for k, v in draft.items() if k not in ("revision", "recordedAt", "reviews", "ui")}
        data["changes"] = [{k: v for k, v in c.items() if k != "id" or c["base"]} for c in draft["changes"]]
        return data

    require(target["ui"] != prior.get("ui") and business(target) == business(prior),
            "业务依据已变，请按新稿完整审核")
    source = latest(prior["reviews"], "requirements")
    require(source and dual(source["report"]) and not reported_conflict(model, item, prior),
            "上一版审核缺失或有冲突，请完整审核")
    version = target_version(item, prior)
    if flow:
        flow.verify_materials(prior, draft=True)
        flow.verify(source, version, "requirements", item)
    else:
        verify_record(model, source, version, "requirements", task=item)
    reference = f'沿用第{prior["revision"]}版独审 {source["request"]}'
    template = {k: {"coverage": dict.fromkeys(keys, reference)} for k, keys in REQUIRED.items()}
    if "goal" in source["report"]:
        goal = source["report"]["goal"]
        require(goal.get("expectations"), "原审核没有逐条业务预期，请重新独审")
        template["goal"] = {"intents": goal["intents"], "expectations": goal["expectations"],
                            "coverage": dict.fromkeys(target["acceptance"], reference)}
    template["uiDelta"] = {"base": digest(source)}
    if report is not None:
        require(set(template) == set(report) and all(isinstance(report[k], dict) and all(
            report[k].get(field) == value for field, value in part.items()) for k, part in template.items()),
            "原型复审引用了不同的产品审核或业务预期，请完整审核")
        require(report["uiDelta"].get("presentationOnly") is True, "请独立确认仅改变表现层，否则完整审核")
    return template


def latest(rows, stage):
    return next((v for v in reversed(rows) if v["stage"] == stage), None)


def delivered(task):
    return task["rounds"][-1] if task.get("rounds") else None


def prior_release(item, task, rd):
    """Find the exact historical delivery. This association alone cannot authorize work."""
    if (not rd or not rd.get("delivery") or rd["object"] != item["id"]
            or rd["context"] != len(task["contexts"]) or rd != delivered(task)
            or not 1 <= rd["revision"] <= len(item.get("drafts", []))):
        return None
    target = item["drafts"][rd["revision"] - 1]
    if target["base"] >= len(item.get("versions", [])) or target_version(item, target) != rd["target"]:
        return None
    version = item["versions"][target["base"]]
    report = version.get("delivery", {})
    entry = {"task": task["id"], "round": rd["round"], "scope": rd["scope"], "delivery": rd["delivery"]}
    if (version["revision"] == target["base"] + 1 and report.get("target") == rd["target"]
            and entry in report.get("tasks", [])):
        return version
    return None


def assessment(outcome, key=None):
    text_fields(outcome, "verdict", "basis")
    require(outcome["verdict"] in ("pass", "fail"), "结论须为 pass 或 fail")
    string_list(outcome.get("issues"))
    if key:
        coverage = outcome.get("coverage")
        fields(coverage, REQUIRED[key], [])
        text_fields(coverage, *REQUIRED[key])
    return outcome["verdict"] == "pass" and not outcome["issues"]


def dual(report):
    require(isinstance(report, dict), "缺少两项独立结论")
    verdicts = {k: assessment(report.get(k), k) for k in REQUIRED}
    if "goal" in report:
        verdicts["goal"] = assessment(report["goal"])
    return all(verdicts.values())


def clean_review(stage, report):
    if stage == "requirements":
        return dual(report)
    return stage in ("architecture-review", "cases", "pre", "post") and not report.get("risks") and assessment(report)


def related_dispatches(model, item):
    # Both the requirement and every linked task can request review of the same draft.
    subjects = [item] if "contexts" in item else [item, *requirements(model, item)]
    for subject_item in subjects:
        yield from subject_item.get("dispatches", {}).values()


def product_stages(legacy):
    # Only for reproducing earlier read-only handbook projections.
    return PRODUCT if not legacy else PRODUCT[1:] if legacy == "lw05" else ()


def pending_reviews(model, item, version, *, legacy=False):
    for row in related_dispatches(model, item):
        if row["state"] == "delivering" and row["stage"] in product_stages(legacy):
            target = row["version"] if row["stage"] == "requirements" else row.get("target", version)
            if target == version:
                yield row["pendingReport"]


def prototype_pending(model, item):
    """A PRD approval cannot cover an in-flight or subsequently submitted design."""
    if any(row["stage"] == "ui" and row["state"] in ("pending", "running", "delivering")
           for row in related_dispatches(model, item)):
        return True
    for draft in reversed(item["drafts"]):
        for record in reversed(draft["reviews"]):
            if record["stage"] == "ui":
                return True
            if draft.get("ui") and record["stage"] == "requirements" and dual(record["report"]):
                return False
    return False


def pending_rule(model, item, *, legacy=False):
    version = target_version(item)
    if any(not dual(report) for report in pending_reviews(model, item, version, legacy=legacy)):
        return True
    for task in model["tasks"]:
        rd = delivered(task)
        if rd and rd["object"] == item["id"] and rd["target"] == version:
            if any(row["round"] == rd["round"] and row["state"] == "delivering"
                   and row.get("pendingReport", {}).get("kind") == "rule"
                   for row in task.get("dispatches", {}).values()):
                return True
    return False


def reported_conflict(model, item, target, *, legacy=False):
    version = target_version(item, target)
    if any(r["stage"] in product_stages(legacy) and not dual(r["report"]) for r in target["reviews"]):
        return True
    return any(
        r["report"].get("kind") == "rule" for task in model["tasks"] for rd in task.get("rounds", [])
        if rd["object"] == item["id"] and rd["target"] == version for r in rd["reviews"])


def rule_conflict(model, item, *, legacy=False):
    return bool(item.get("drafts") and (pending_rule(model, item, legacy=legacy)
                or reported_conflict(model, item, current(item), legacy=legacy)))


def dependencies(model, task, rd):
    """Walk the current dependency graph once, rejecting cycles and stale deliveries."""
    tasks = {t["id"]: t for t in model["tasks"]}
    visited, active = set(), {task["id"]}
    stack = [(task["id"], rd, iter(rd["dependencies"]))]
    while stack:
        key, parent, links = stack[-1]
        other = next(links, None)
        if other is None:
            stack.pop()
            active.remove(key)
            visited.add(key)
            if stack:
                yield tasks[key], parent
            continue
        require(other not in active, "任务循环依赖，请重新核对：" + other)
        source_task = tasks[other]
        dep = delivered(source_task)
        require(dep and dep.get("delivery") and not source_task.get("deferred"), "等待前置任务交付：" + other)
        if "dependencyProof" in parent:
            require(parent["dependencyProof"].get(other) == dep["delivery"]["sha256"],
                    "前置交付已变化，请核对影响并重新验证：" + other)
        if other not in visited:
            active.add(other)
            stack.append((other, dep, iter(dep["dependencies"])))


def historical_repair_summary(task, status):
    """Reconstruct prior handbooks and saved map digests. Never drive dispatch or current hints."""
    remaining = max(0, task.get("limit", 2) - status["used"])
    old = dict(status, remaining=remaining)
    hint = "核对缺陷范围与修复授权"
    if status["next"] == hint and not remaining:
        old["next"] = "修复额度已用尽，保留现场并请本人决定"
    elif status["next"].endswith(hint):
        old["next"] = status["next"][:-len(hint)] + "核对缺陷范围和修复余额"
    return old


def summary(model, task, *, legacy=False, previous_release=False):
    """Offline history only. Never authorizes execution."""
    previous_checks = bool(legacy)
    previous_page = bool(legacy) and legacy not in ("lw03", "lw05")
    previous_rules = bool(legacy) and legacy != "lw05"
    review_mode = legacy
    if legacy in ("lw02", "lw03", "lw05"):
        legacy = False
    try:
        who = owner(model, task)
    except ValueError:
        who = task  # A legacy task can refer to several requirements. Reading its history stays possible.
    rd = delivered(task)
    draft = who["drafts"][-1] if who.get("drafts") else None
    review = latest(draft["reviews"], "requirements") if draft else None
    result = {"id": task["id"], "requirement": who["id"] if who != task else None,
              "target": draft["revision"] if draft else None, "round": rd["round"] if rd else None,
              "used": len(task.get("batches", [])), "scope": rd["scope"] if rd else [],
              "state": "pending", "logic": "pending", "status": "pending", "next": "补充目标和验收条件",
              "development": "未开始", "testing": "未执行", "deployment": "未记录", "acceptance": "未记录"}
    if "intent" in task:
        result["stop"] = get(model["receipts"], task["intent"])["result"]["terms"]["stop"]
    if review:
        for k in REQUIRED:
            result[k] = "pass" if assessment(review["report"][k], k) else "fail"
    direct = draft and "confirmed" in draft and draft["confirmed"] == task.get("intent")
    if draft:
        result["next"] = "按本人确认的正反例准备本轮" if direct else "请独立需求审核员核对状态机和前后端逻辑闭环"
    if rd:
        passed = rd.get("delivery") and (previous_checks or dispatcher()["historical_result"](task, rd))
        if rd.get("candidate"):
            result["development"] = "已有实现"
        elif rd.get("split"):
            result["development"] = "分端待汇总"
        tested = latest(rd["reviews"], "test")
        if tested:
            result["testing"] = "已通过" if passed else "待复验"
            for row in tested["report"].get("milestones", []):
                if previous_page or (rd.get("candidate") and (previous_checks or dispatcher()["milestone_real"](row, rd))
                                     and row.get("candidateKey") == dispatcher()["candidate_key"](task, rd)):
                    result[row["kind"]] = "已通过" if row["verdict"] == "pass" else "未通过"
                else:
                    result[row["kind"]] = "待复验"
        if passed:
            result.update(status="archived" if rd.get("archive") else "delivered", development="已交付",
                          next="本轮已归档" if rd.get("archive") else "可继续迭代或请人工选择归档范围")
            if "intent" in rd and not rd.get("archive"):
                result["next"] = "交付结果、证据和未测项，到此停止。归档或上线须另有授权"
        elif rd.get("delivery"):
            result.update(status="blocked", next="旧交付保留供追溯，请核实原用例、实测和回读后复验")
        elif not previous_checks and not rd.get("candidate") and not rd.get("split") and stale_development(task, rd):
            result.update(status="blocked", development="原稿已失效", next="已收讫原开发交稿，请按新轮次重新核验")
        else:
            blocked = legacy is not True and (failed_check(rd) or bool(plan_blockers(task, rd)))
            hint = next_step(task, rd, legacy=legacy)
            if blocked and not (legacy or previous_release) and hint == "核对缺陷范围与修复授权":
                hint = repeated_failure(rd, {b["id"] for b in task.get("bugs", []) if b["status"] == "open"}) or hint
            result.update(status="blocked" if blocked else "active", next=hint)
    if (task.get("minor") and not rd and not task.get("requirement")
            and ("intent" not in task or task["minor"]["receipt"] == task["intent"])):
        result.update(status="archived" if task["minor"].get("archive") else "delivered",
                      development="已交付", testing="局部自检", next="核对局部自检及归档范围")
        if "intent" in task and not task["minor"].get("archive"):
            result["next"] = "交付勘误和自检结果，未另行授权不归档"
    release = prior_release(who, task, rd) if not legacy else None
    if release and rd["target"] != target_version(who):
        result.update(target=rd["revision"], next=f'已收录在正式第{release["revision"]}版，本轮仅作历史参考')
    elif draft and not direct and "intent" in task and (not review or intents()["reviewed_id"](model, task["intent"], review["report"]) not in
                                        review["report"].get("goal", {}).get("intents", [])):
        result.update(status="blocked", next="请独立核对本人决定、目标达成、状态机及前后端逻辑")
    elif draft and not direct and not (review and dual(review["report"])):
        result.update(status="blocked", next="暂停执行；补齐当前目标的两项独立审核并解决问题")
    elif draft and not previous_checks and prototype_pending(model, who):
        result.update(status="blocked", next="请核收原型并纳入草案，按实际交稿重新独立审核")
    elif draft and (not rd or rd["target"] != target_version(who) or rd.get("intent") != task.get("intent")):
        result.update(status="pending", next="按当前目标准备方案、用例和本轮范围")
        if who.get("solutions"):
            design = solutions()["describe"](who, who["solutions"][-1], model=model, task=task)
            result["next"] = ("技术方案" + design["status"] + "，尚未开工" if design["current"]
                              else "目标已变化，先重新评估原技术方案")
    if not legacy and not release and rule_conflict(model, who, legacy=review_mode):
        result.update(status="blocked", next="业务规则有矛盾，请补正需求、独立复审后再开工")
        if not previous_rules:
            reports = [r["report"] for r in draft["reviews"] if r["stage"] in product_stages(review_mode)]
            if not previous_checks:
                reports.extend(pending_reviews(model, who, target_version(who)))
            for report in reports:
                for k in REQUIRED:
                    if not assessment(report[k], k):
                        result[k] = "fail"
        if pending_rule(model, who, legacy=review_mode):
            result["next"] = "已收到业务规则冲突，请先核对原件收讫再补正需求"
    if not legacy and rd and rd["dependencies"] and result["status"] in ("active", "delivered"):
        try:
            for parent, dep in dependencies(model, task, rd):
                obj = owner(model, parent)
                own_history = not previous_release and rd["object"] == obj["id"]
                prior = not previous_page and (release or own_history) and prior_release(obj, parent, dep)
                basis = obj["drafts"][dep["revision"] - 1] if prior else current(obj)
                review = latest(basis["reviews"], "requirements")
                require(dep["target"] == target_version(obj, basis) and review and dual(review["report"])
                        and (prior or (not rule_conflict(model, obj, legacy=review_mode)
                                       and (previous_checks or not prototype_pending(model, obj))))
                        and dep["adopted"] == adopted(model, parent, released_requirement=obj["id"] if prior else None,
                                                     released_round=dep, legacy=previous_rules,
                                                     previous_release=previous_release),
                        "前置任务需按当前目标重新审核和交付：" + parent["id"])
        except ValueError as exc:
            result.update(status="blocked", next=str(exc))
    if not previous_page and rd:
        waiting = next((r for r in task.get("dispatches", {}).values() if r["round"] == rd["round"]
                        and r["state"] == "delivering" and r["stage"] in CHECKS
                        and r.get("pendingReport", {}).get("verdict") == "fail"), None)
        if waiting:
            result.update(status="blocked", next=f'请核对失败原件 {waiting["id"]} 的收讫，再处理未通过项')
    if not previous_rules and rd and result["status"] == "active":
        for stopped in interrupted_development(task):
            if previous_checks and "next" in stopped:
                continue
            hint = ("按本单已写范围修订方案或另开轮次" if stopped.get("written")
                    else "按原单 stopped --progress 补齐已写范围，未写入也请说明")
            if "next" in stopped:
                hint = f'核对未启动的续单 {stopped["next"]}，按原单已写范围修订方案或另开轮次'
            elif "part" in stopped and not (stopped.get("previous") or stopped.get("replaces")):
                hint = "核实本端已写范围与进展，按原单 retry 接手一次"
            result.update(status="blocked", next=f'开发单 {stopped["id"]} 已停止，请{hint}')
            break
    if task.get("deferred"):
        result.update(status="deferred", next="已延期；按原承诺核对接续条件")
    return result


CHECKS = {"pre": "联调前代码审核", "integration": "联调", "post": "联调后代码审核", "test": "测试"}


def last_stage(rd):
    last = rd["reviews"][-1] if rd["reviews"] else None
    if last and last["request"] == rd.get("correction", {}).get("batch", {}).get("request"):
        return "fix"
    if rd.get("implementation") and (not last or last["stage"] in ("design", "cases")):
        return "develop"
    return last["stage"] if last else None


def failed_check(rd):
    return last_stage(rd) in CHECKS and not assessment(rd["reviews"][-1]["report"])


def repeated_failure(rd, bugs):
    """Compare reviewed bytes and failure evidence, never batch or request counts."""
    if not rd.get("batch") or not failed_check(rd):
        return None
    last = rd["reviews"][-1]
    current = {b["id"]: b["sha256"] for b in last["report"].get("bugs", []) if b["id"] in bugs}
    if not current:
        return None
    expected = {f["source"]: f["sha256"] for f in rd["candidate"]["files"]}
    def matches(submission):
        return {f["source"]: f["sha256"] for f in submission["report"]["files"]} == expected

    same = "implementation" in rd and matches(rd["implementation"])
    for review in rd["reviews"][:-1]:
        if review["stage"] in ("develop", "fix"):
            # Split development is reviewed as one combined submission.
            submission = rd.get("summary", review) if review["stage"] == "develop" else review
            same = matches(submission)
        elif same and review["stage"] == last["stage"]:
            if any(current.get(b["id"]) == b["sha256"] for b in review["report"].get("bugs", [])):
                return f'同一候选和缺陷依据再次失败。请先定位新原因，用 --progress 提交针对 {last["request"]} 的新证据与改进办法'
        if review["request"] == rd.get("correction", {}).get("batch", {}).get("request"):
            same = matches(rd["correction"])
    return None


def criteria_allowed(rd, terms):
    return (terms["counterexamples"] and terms["stop"] == "delivery"
            and ("delta" in rd or terms.get("impact") != "full" and rd.get("impact") == terms.get("impact"))
            and not terms.get("review")
            and not rd.get("tdd") and not rd.get("dependencies")
            and "solution" not in rd and not rd.get("priorFix") and not rd.get("priorDefects"))


def uses_criteria(rd):
    return rd.get("impact") == "query" or rd.get("useCriteria") is True


def planning_stages(rd):
    if rd.get("stop") == "plan" and "rollback" in rd:
        return []
    stages = [] if "steps" in rd else ["plan"]
    if not uses_criteria(rd):
        stages.append("design")
        if rd.get("impact") != "local":
            stages.append("cases")
    return stages


def derived_plan(rd):
    if "rollback" in rd:
        plan = dict(detail=rd["steps"], files=rd["files"], inputs=rd["inputs"], rollback=rd["rollback"],
                    examples=rd["acceptance"])
        return dict(plan, version="steps-" + digest(plan)[:12])
    return dict(version="steps-" + digest(rd["steps"])[:12], detail=rd["steps"])


def plan_sources(project, files):
    reader = common["source_tools"]()[0]
    result = {}
    for ref in files:
        name = project_source_name(project, ref)
        path = reader["local_path"](project, name)
        result[name] = source(project, name)["sourceBinding"]["sha256"] if path.exists() else None
    return result


def delta_scope(task, grant):
    old, _ = intents()["delta_basis"](task, grant)
    changes = grant["terms"]["delta"]
    files = changes.get("files", old.get("files"))
    inputs = changes.get("inputs", [ref["source"] for ref in old.get("inputs", [])])
    if old.get("delivery"):
        originals = [f["source"] for f in old["candidate"]["files"]]
        files = changes.get("files", originals)
        require(not set(changes.get("inputs", [])) & set(files), "新增只读依据不能与写入范围重叠")
        if changes["retained"]:
            inputs = list(dict.fromkeys([*inputs, *originals, *(f["source"] for f in old.get("inputs", []))]))
        inputs = [name for name in inputs if name not in files]
    scope = dict(steps=changes.get("steps", old["plan"]["detail"]), files=files, inputs=inputs,
                 baseline=old["baseline"], integration=old["integration"])
    if "rollback" in changes or "rollback" in old:
        scope["rollback"] = changes.get("rollback", old.get("rollback"))
    return scope


def compact_plan(rd, terms):
    if "rollback" not in rd:
        return False
    text_fields(rd, "steps", "rollback")
    require("intent" in rd and (rd.get("stop") == "plan" or "delta" in rd)
            and terms["counterexamples"] and rd.get("files") and "inputs" in rd
            and not rd.get("tdd") and not rd.get("dependencies") and not rd.get("review")
            and not {"solution", "priorFix", "priorDefects", "split"}.intersection(rd),
            "简案须保留实施范围、正反例、只读依赖和回退方式，不能覆盖指定审核、依赖或修复")
    if rd["stop"] == "plan":
        require("planSources" in rd and not any(rd.get(k) for k in ("reviews", "candidate", "delivery", "cases")),
                "简案只能交付方案，不能开发或另造用例")
    return True


def acceptance_cases(rd, goal):
    detail = "按本人确认的验收条件与反例执行" if goal.get("confirmed") else "按独审核实的验收条件与反例执行"
    kept = goal.get("retainedCases", [])
    reserved = {c["id"] for c in kept}
    cases = []
    i = 0
    for rule in rd["acceptance"]:
        prior = [c for c in kept if c["rule"] == rule]
        if prior:
            cases.extend(prior)
            continue
        i += 1
        while f"R{i}" in reserved:
            i += 1
        cases.append(dict(id=f"R{i}", rule=rule, expected=rd["expectations"][rule],
                          precondition=rule, steps=goal["coverage"][rule], risk=rule))
    return dict(version="criteria-" + digest(goal)[:12], detail=detail, gaps=[], cases=cases)


def impact_review(model, target, rd):
    for review in reversed(target["reviews"]):
        goal = review["report"].get("goal", {})
        if (review["stage"] == "requirements" and dual(review["report"])
                and ("impact" not in rd or goal.get("impact") == rd["impact"]) and rd["intent"] in goal.get("intents", [])
                and (not uses_criteria(rd) or rd.get("cases") == acceptance_cases(
                    rd, intents()["check_goal"](model, review["report"], target, rd["intent"], rd)))):
            return review
    raise ValueError("本轮缺少对应的需求独审或验收依据已变")


def next_step(task, rd, *, legacy=False):
    if plan_blockers(task, rd):
        return "核实实施方案中的阻塞项，修订方案后再确认开工"
    stages = planning_stages(rd)
    for stage, hint in (("plan", "提开发方案"), ("design", "独立设计用例"), ("cases", "请全新测试工程师只读审用例")):
        if stage not in stages:
            continue
        if ((stage in ("plan", "design") and ("plan" if stage == "plan" else "cases") not in rd)
                or not latest(rd["reviews"], stage)):
            return hint
    if legacy == "lw01" and rd["reviews"] and rd["reviews"][-1]["stage"] == "design":
        return "请全新测试工程师只读审用例"
    review = latest(rd["reviews"], "cases")
    if not legacy and "design" in stages:
        scope = scope_key(task, rd)
        author = latest(rd["reviews"], "design")
        if author["version"] != digest([scope, "design", rd["generation"]["design"]]) or author["report"] != rd["cases"]:
            return "独立设计用例"
        if "cases" in stages and review["version"] != digest([scope, author]):
            return "请全新测试工程师只读审用例"
    if "cases" in stages and not assessment(review["report"]):
        return "用例未通过，请修订并独立重审" if "intent" in rd else "用例未通过，请修订、重审后再交人工"
    if rd.get("stop") == "plan":
        if "rollback" in rd:
            return "仅交付方案，到此停止。继续开发须经本人确认和独立差异复核"
        if "expectations" in rd and human_review(rd, "cases") and not checked(rd, "cases"):
            return "等待本人确认测试用例，不授权开工"
        return "仅授权方案和用例，交付后停止"
    missing = [LABELS[k] for k in ("cases", "start") if human_review(rd, k) and k not in rd["approvals"]]
    if missing:
        return "等待本人确认 " + "、".join(missing)
    if not all(checked(rd, k) for k in ("cases", "start")):
        return "核对本轮授权、独立审核和前置交付"
    if rd.get("split") and not rd.get("candidate"):
        requests = dispatcher()["split_requests"](task, rd)
        waiting = []
        for part in rd["split"]["parts"]:
            row = requests.get(part["id"])
            if not row:
                deps = part.get("after", [])
                waiting.append(part["id"] + (" 核对已合入的前置分工 " + "、".join(deps) if deps else " 待实现"))
            elif row.get("stale") or row.get("held"):
                waiting.append(row["id"] + " 已暂停，请按新轮次复核")
            elif row["state"] != "done":
                waiting.append(row["id"] + (" 待收讫" if row["state"] == "delivering" else " 待实现，请查原单"))
        return "、".join(waiting) or f'各项已收齐，请指定开发者 {rd["split"]["lead"]} 核对版本与接口后汇总'
    for bug in task.get("bugs", []):
        if bug["status"] == "fixing":
            return "查原修复批次与实际写入，不重复派发"
        if bug["status"] == "open":
            if bug["round"] < rd["round"] and rd.get("priorDefects"):
                return "沿用原候选，按补正后的规则独立复审并核对原缺陷"
            return "核对缺陷范围与修复授权"
    latest_stage = last_stage(rd)
    if latest_stage == "develop" and dispatcher()["check_order"](rd) == ("test",):
        return "请独立测试"
    if legacy is not True and failed_check(rd):
        report = rd["reviews"][-1]["report"]
        recover = {"environment": "恢复环境后按新交付轮次重新核验", "rule": "补正需求并独立复审",
                   "revision": "修订原件并重新审核", "code": "核对缺陷范围与修复授权"}
        issues = "、".join(report["issues"]) or report["basis"]
        return CHECKS[latest_stage] + "未通过，" + issues + "。请" + recover.get(report.get("kind"), "核实原问题后复验")
    return {"develop": "请独立代码审核", "fix": "修后待复验，先独立复审代码",
            "pre": "安排联调" if rd["integration"] == "required" else "请独立测试",
            "integration": "请独立联调后审核", "post": "请独立测试", "test": "查未通过项"}.get(
                latest_stage, "核实开工授权、依赖和写入范围")


def repair_handoffs(task):
    """Progress belongs to the interrupted writer, even when supplied at takeover."""
    rows = task.get("dispatches", {})
    for writer in rows.values():
        if (writer["stage"] == "fix" and writer.get("batch", {}).get("diagnosis")
                and "previous" not in writer and "replaces" not in writer):
            label = f'第 {writer["round"]} 轮 · 修复单 {writer["id"]} 的新排查依据'
            yield writer["id"], label, writer["batch"]["diagnosis"]
        if writer["stage"] == "fix" and writer.get("recoverySource"):
            label = f'第 {writer["round"]} 轮 · 未启动单 {writer["replaces"]} 的恢复记录，接手单 {writer["id"]}'
            yield writer["id"], label, writer["recoverySource"]
        if writer["stage"] != "fix" or writer["state"] != "failed" or not writer.get("executor"):
            continue
        successor = rows.get(writer.get("next"), {})
        source = writer.get("written") or successor.get("progressSource")
        label = f'第 {writer["round"]} 轮 · 修复单 {writer["id"]} 已中断'
        if successor:
            label += f'，接手单 {successor["id"]}'
        else:
            label += "，请先核对原单终态和最新进展"
        yield writer["id"], label, source


def repair_attempts(task, row):
    """Trace verified non-starts without counting them as writers or repair batches."""
    attempts, seen = [], set()
    while True:
        require(row["id"] not in seen and row["stage"] == "fix" and row["task"] == task["id"],
                "修复请求回环或任务不符")
        attempts.append(row)
        seen.add(row["id"])
        if "replaces" not in row:
            require("recovery" not in row and "recoverySource" not in row, "恢复记录缺少原单")
            return attempts
        old = task["dispatches"].get(row["replaces"])
        require(old and old.get("next") == row["id"] and not old.get("executor")
                and (old["state"] == "uncreated" or (old["state"] == "failed" and old.get("terminal", {}).get("unloaded")))
                and old.get("previous") == row.get("previous")
                and all(row[k] == old[k] for k in ("stage", "task", "role", "version", "batch"))
                and row["progress"] == digest(row["progressSource"]), "未启动修复单与接手请求不符")
        if row["round"] != old["round"]:
            prior = task["dispatches"].get(row.get("previous"))
            require(prior and prior["round"] <= old["round"] < row["round"] <= len(task["rounds"])
                    and task["rounds"][row["round"] - 1].get("priorFix") ==
                    {"round": prior["round"], "request": prior["id"]}, "未启动续单与跨轮原修复批次不符")
        if "previous" in old or "replaces" in old:
            require(row["recovery"] == digest(row["recoverySource"]) and row["recovery"] != old.get("recovery")
                    and ("previous" not in old or row["progressSource"] == old["progressSource"]),
                    "请核对恢复记录和原执行者的已写范围")
        else:
            require("recovery" not in row and "recoverySource" not in row, "恢复记录与原单不符")
        row = old


def repair_tail(task, writer):
    """Only non-writers may follow the current batch executor."""
    row, seen = writer, set()
    while "next" in row:
        seen.add(row["id"])
        require(row["next"] not in seen, "修复续单回环")
        row = task["dispatches"][row["next"]]
        require("executor" not in row and row.get("previous") == writer["id"], "请核对原批次和末次接手单")
    return row


def repair_chain(task, row):
    """Walk back to the first actual writer, even across rounds without a candidate."""
    batch = row["batch"]
    version = digest(batch)
    chain, seen = [], set()
    while True:
        require(row["id"] not in seen and row["stage"] == "fix" and row["task"] == task["id"]
                and row["batch"] == batch and row["version"] == version, "接手续单回环或与原批次不符")
        seen.add(row["id"])
        chain.append(row)
        if "previous" not in row:
            require(row["round"] == batch["round"] and row.get("executor"), "修复批次缺少首位执行者")
            return chain
        prior = task["dispatches"].get(row["previous"])
        first = repair_attempts(task, row)[-1]
        require(prior and prior.get("next") == first["id"]
                and prior["state"] == "failed" and prior.get("executor")
                and prior.get("terminal", {}).get("executor") == prior["executor"]
                and row["progress"] == digest(row["progressSource"])
                and prior.get("written", row["progressSource"]) == row["progressSource"],
                "接手续单与原批次、终态或已写入范围不符")
        if prior["round"] != row["round"]:
            rd = task["rounds"][row["round"] - 1]
            require(1 <= prior["round"] < row["round"] == rd["round"] and prior.get("written")
                    and rd.get("priorFix") == {"round": prior["round"], "request": prior["id"]},
                    "修复续单与新轮次确认的原单及进展不符")
        row = prior


def validate_repairs(task):
    """Every loaded repair and every pending handoff belongs to exactly one linear batch."""
    records = task.get("dispatches", {})
    expected = {key for key, row in records.items()
                if row["stage"] == "fix" and ("executor" in row or "previous" in row)}
    for index, batch in enumerate(task.get("batches", []), 1):
        if batch.get("ownerFix"):
            rd = task["rounds"][batch["round"] - 1]
            fix = rd["correction"]
            require(batch["index"] == index and batch["executor"] == rd["implementation"]["thread"]
                    and all(batch.get(k) == v for k, v in fix["batch"].items())
                    and batch["status"] in ("recheck", "failed", "verified")
                    and batch["fixedAt"] == fix["report"]["fixedAt"], "负责人修复批次与原交稿不符")
            continue
        writer = records.get(batch.get("resumedBy", batch["request"]))
        require(writer and ("resumedBy" in batch) == ("previous" in writer), "请核对原批次和实际执行单")
        # A pending, uncreated or unloaded successor has not taken over the files.
        tail = repair_tail(task, writer)
        chain = repair_chain(task, tail)
        require(batch["index"] == index and chain[-1]["id"] == batch["request"]
                and writer.get("executor") == batch["executor"]
                and all(batch[k] == v for k, v in writer["batch"].items())
                and "next" not in tail and (tail is writer or ("executor" not in tail and tail.get("previous") == writer["id"])),
                "修复批次、执行者或末次续单不符")
        for entry in chain:
            for attempt in repair_attempts(task, entry):
                if "executor" in attempt or "previous" in attempt:
                    require(attempt["id"] in expected, "修复派单重复登记")
                    expected.remove(attempt["id"])
    require(not expected, "修复派单与批次记录不符")


def validate(model):
    """Validate stored history without touching the host or opening attachments."""
    objects = common["object_list"]
    ids = set()
    for receipt in objects(model, "receipts"):
        fields(receipt, ["id", "action", "object", "version", "round", "result", "decision", "recordedAt"],
               ["context"] if receipt.get("action") == "link" else [])
        text_fields(receipt, "id", "object", "version", "recordedAt")
        require(receipt["id"] not in ids and (receipt["action"] in LABELS or receipt["action"] == "budget"),
                "回执重复或操作无效")
        ids.add(receipt["id"])
        natural(receipt["round"], "回执轮次")
        fields(receipt["decision"], ["thread", "turn", "item", "sha256"], [])
        text_fields(receipt["decision"], "thread", "turn", "item", "sha256")
        require(isinstance(receipt["result"], dict), "回执结果无效")

    def check_review(review):
        fields(review, ["request", "task", "stage", "role", "version", "round", "receipt", "report", "recordedAt"], [])
        text_fields(review, "request", "stage", "task", "version", "recordedAt")
        require(review["role"] == ROLES.get(review["stage"]), "审核角色与阶段不符")
        text_fields(review["receipt"], "thread", "parent", "turn", "item", "sha256")
        require(isinstance(review["report"], dict), "回执需要原始结论")
        if review["stage"] in PRODUCT:
            dual(review["report"])
        elif review["stage"] == "plan":
            string_list(review["report"].get("blockers", []))

    for item in [*model["requirements"], *model["tasks"]]:
        for i, target in enumerate(objects(item, "drafts"), 1):
            fields(target, ["revision", "base", "title", "detail", "source", "sourceBinding", "recordedAt",
                            "scope", "acceptance", "changes", "features", "reviews"],
                   ["prd", "ui", "acceptanceScope", "acceptanceTasks", "confirmed", "author", "delta"])
            if "confirmed" in target:
                receipt = get(model["receipts"], target["confirmed"])
                require(receipt["object"] == item["id"] and receipt["action"] == "intent"
                        and target == intents()["confirmed_target"](item, receipt), "直接引用的原话与本人决定不符")
            if "delta" in target:
                receipt = next((r for r in model["receipts"] if r["object"] == item["id"] and r["action"] == "intent"
                                and "planKey" in r["result"] and intents()["delta_target"](item, r)["delta"] == target["delta"]), None)
                require(receipt and {**target, "reviews": []} == intents()["delta_target"](item, receipt),
                        "差异稿与原方案或本人决定不符")
            if "author" in target:
                require(target["author"] == "main", "请核对产品交稿人")
            require(type(target["revision"]) is int and target["revision"] == i, "草案修订不连续")
            text_fields(target, "title", "detail", "source", "recordedAt")
            text_fields(target["sourceBinding"], "status")
            natural(target["base"], "正式版本")
            words(target["scope"], "范围")
            words(target["acceptance"], "验收条件")
            acceptance_scopes(target)
            acceptance_tasks(model, item, target)
            string_list(target["features"])
            for material in ("prd", "ui"):
                if material in target:
                    text_fields(target[material], "version", "source")
                    text_fields(target[material].get("sourceBinding"), "sha256")
            for change in objects(target, "changes"):
                text_fields(change, "id", "title", "source", "detail", "role", "environment", "baseline", "scope")
                natural(change.get("base"), "功能基础版")
                if "task" in change:
                    identifier(change["task"])
            for review in objects(target, "reviews"):
                check_review(review)
                if "goal" in review["report"] and review["stage"] == "requirements":
                    list(intents()["reviewed_tasks"](model, item, target, review["report"]))
        if "solutions" in item:
            solutions()["validate"](model, item, check_review)
        for ref in objects(item, "references"):
            get(model["tasks"], ref.get("task"))
    used = set()
    for task in [*model["requirements"], *model["tasks"]]:
        if task.get("requirement") is not None:
            get(model["requirements"], task["requirement"])
        grants = [r for r in model["receipts"] if r["object"] == task["id"] and r["action"] == "intent"]
        previous = None
        for grant in grants:
            data = intents()["recorded"](model, task, grant["id"])
            require(data["previous"] == previous, "需求变更与上一份本人决定不符")
            previous = grant["id"]
        require(task.get("intent") == previous and ("intent" in task) == bool(grants), "任务缺少当前需求授权")
        if "limit" in task:
            natural(task["limit"], "历史修复设置")
        for name in ("bugs", "batches", "budget"):
            objects(task, name)
        if task.get("deferred"):
            saved = task["deferred"]
            text_fields(saved, "reason", "next", "receipt")
            original = get(model["receipts"], saved["receipt"])
            require(original["action"] == "defer" and original["object"] == task["id"]
                    and original["result"] == {k: v for k, v in saved.items() if k != "receipt"},
                    "延期依据与原决定不符")
            if "checkpoint" in saved:
                require(saved["checkpoint"] == defect_checkpoint(task, delivered(task)),
                        "延期后候选、缺陷或修复进度已变化，请核对原单")
        for bug in task.get("bugs", []):
            text_fields(bug, "id", "title", "status", "owner", "foundAt")
        require(isinstance(task.get("dispatches", {}), dict), "委派记录无效")
        for key, row in task.get("dispatches", {}).items():
            text_fields(row, "id", "task", "stage", "version", "state", "role", "owner", "main", "dispatcher")
            require(row["id"] == key and row["task"] == task["id"] and row["role"] == ROLES.get(row["stage"]),
                    "委派与任务或角色不一致")
            if "executor" in row:
                require(row["executor"] not in used, "不能复用旧执行会话")
                used.add(row["executor"])
            if row["stage"] == "develop":
                rd = task["rounds"][row["round"] - 1]
                require(("part" in row) == ("split" in rd), "同一轮不能混用单人与分端开发")
                if "part" in row:
                    get(rd["split"]["parts"], row["part"])
                    require(row["version"] == digest([row["partBasis"], rd["split"], row["part"]]),
                            "分端版本或原分工有变，请核对原单")
                    prior = row.get("previous") or row.get("replaces")
                    if prior:
                        old = task["dispatches"][prior]
                        require(old.get("next") == key and old.get("part") == row["part"]
                                and not (old.get("previous") or old.get("replaces"))
                                and old["version"] == row["version"] and old["round"] == row["round"]
                                and row["progress"] == digest(row["progressSource"]), "分端接手与原单不符")
        validate_repairs(task)
        for i, rd in enumerate(objects(task, "rounds"), 1):
            require(rd.get("round") == i, "交付轮次不连续")
            require(isinstance(rd.get("tdd", False), bool), "tdd 必须为布尔值")
            require(("intent" in task) == ("intent" in rd), "历史任务不得转换授权")
            require(isinstance(rd.get("approvals"), dict), "缺少独立的人工作用范围")
            if "intent" in rd:
                grant = intents()["recorded"](model, task, rd["intent"])
                if "protocol" in grant and "planningIntent" not in rd:
                    require(rd.get("proofVersion") == 2, "本轮不得降级原件与核验协议")
                if "planningIntent" in rd:
                    require(rd["planningIntent"] and rd["planningIntent"] == intents()["plan_grant"](model, rd["intent"]),
                            "本轮方案与开发授权的范围或依据不同")
                drafts = subject(model, rd["object"]).get("drafts", [])
                require((grant["requirement"] or task["id"]) == rd["object"]
                        and 1 <= natural(rd["revision"], "目标版本") <= len(drafts), "本轮授权归属或目标版本不符")
                target = drafts[rd["revision"] - 1]
                intents()["check_round"](grant, target, rd, task["id"])
                fields(rd.get("checks"), (), ("start", "cases"))
                require(all(human_review(rd, k) for k in rd["approvals"])
                        and all(not human_review(rd, k) and v == engineering_check(task, rd, k)
                                for k, v in rd["checks"].items()), "工程审核与当前版本或本人要求不符")
            else:
                require(not {"checks", "review", "stop", "solutionProof", "impact", "steps", "exploration", "useCriteria", "implementation", "correction"}.intersection(rd),
                        "历史轮次缺少本人决定")
            require(rd.get("proofVersion", 2) == 2, "未知实测原件协议")
            if "queryBase" in rd:
                require(rd.get("impact") == "query" and "confirmed" not in target and rd.get("files")
                        and not rd.get("inputs"), "免审基线须有独立需求审核和明确范围")
                dispatcher()["worktrees"]()["commit"](rd["queryBase"])
            if "queryExemption" in rd:
                require(rd.get("queryBase") and rd["queryExemption"] == digest([rd["queryBase"], rd.get("implementation", {}).get(
                    "report", (latest(rd["reviews"], "develop") or {}).get("report"))]), "免审记录与候选或基线不符")
            if "exploration" in rd:
                require(rd["exploration"] is True and "expectations" in rd, "本轮须核对探索依据")
            compact = compact_plan(rd, grant["terms"] if "intent" in rd else {})
            if not compact and ("steps" in rd or rd.get("impact") in ("query", "local")):
                require((i == 1 or "confirmed" in target or rd.get("useCriteria"))
                        and rd.get("exploration") and rd["stop"] == "delivery" and not rd["review"]
                        and not rd.get("dependencies") and not rd.get("tdd") and rd.get("impact") != "full"
                        and not {"priorFix", "priorDefects", "split"}.intersection(rd), "本轮须保留独立方案和工程审核")
            if "steps" in rd:
                string(rd["steps"])
                require(rd.get("plan") == derived_plan(rd), "本轮实施步骤与开工依据不符")
            if rd.get("impact") in ("query", "local"):
                require(rd["integration"] == "single" and "solution" not in rd and rd.get("expectations"),
                        "涉及技术方案或联调，须完整审核")
                if "confirmed" not in target:
                    impact_review(model, target, rd)
            if "intent" in rd and ("confirmed" in target and not compact or "useCriteria" in rd):
                goal = intents()["goal_for"](model, target, rd["intent"], rd)
                require(uses_criteria(rd) and criteria_allowed(rd, grant["terms"])
                        and not target.get("ui") and not target.get("acceptanceTasks")
                        and (goal.get("useCriteria") or "confirmed" in target or "delta" in rd)
                        and rd.get("cases") == acceptance_cases(rd, goal), "本轮验收条件缺少确认依据或须单独审例")
                if "confirmed" in target:
                    require(rd.get("files") and "steps" in rd, "直接引用原话须提交实施步骤与文件范围")
            if "solution" in rd or "solutionReceipt" in rd or "solutionProof" in rd:
                solutions()["pinned"](subject(model, rd["object"]), rd)
            if "correction" in rd:
                require("implementation" in rd and rd.get("batch") and rd.get("impact") in ("query", "local"),
                        "负责人修复须绑定本人原交稿和缺陷批次")
            if "implementation" in rd:
                saved = rd["implementation"]
                fields(saved, ("thread", "recordedAt", "version", "report"), ())
                text_fields(saved, "thread", "recordedAt", "version")
                require("steps" in rd and rd.get("candidate") and rd.get("files") and "split" not in rd
                        and not any(r["stage"] == "develop" and r["round"] == i for r in task.get("dispatches", {}).values())
                        and saved["version"] == dispatcher()["development_key"](task, rd)
                        and (rd.get("batch") or saved["report"] == rd["candidate"]), "负责人交稿与本轮不符")
                text_fields(saved["report"].get("selfTest"), "source", "sha256")
            if "split" in rd:
                require(dispatcher()["split_plan"](rd, rd["split"]) == rd["split"], "分工与本轮授权不符")
                require(("candidate" in rd) == ("summary" in rd), "分端候选缺少汇总原件")
            if "priorFix" in rd:
                prior = task["dispatches"][rd["priorFix"]["request"]]
                require(1 <= prior["round"] == rd["priorFix"]["round"] < i
                        and prior["stage"] == "fix" and prior["state"] == "failed" and prior.get("written")
                        and prior.get("terminal") and prior.get("executor"),
                        "修复原单缺少已核实的终态或进展")
                verify_carry_scope(task["rounds"][prior["round"] - 1], rd)
            text_fields(rd, "target", "reason", "environment", "integration", "object", "adopted")
            for k in ("scope", "baseline", "acceptance"):
                words(rd.get(k), k)
            string_list(rd.get("dependencies"))
            for material in objects(rd, "inputs"):
                text_fields(material, "source", "sha256")
            for dependency in rd["dependencies"]:
                get(model["tasks"], dependency)
            for review in objects(rd, "reviews"):
                check_review(review)
                if review["stage"] in ("pre", "post"):
                    dispatcher()["review_risks"](rd, review["report"])
            if "plan" in rd:
                require(isinstance(rd["plan"], dict), "实施方案记录无效")
                string_list(rd["plan"].get("blockers", []))
                require(not checked(rd, "start") or not plan_blockers(task, rd),
                        "实施方案仍有阻塞项，开工决定无效")
            require(all(rid in ids for rid in rd["approvals"].values()), "人工决定引用无效")
            if "archive" in rd:
                require(rd["archive"] in ids and rd.get("delivery"), "缺少已交付轮次或任务归档回执")
    for item in model["requirements"]:
        for version in item["versions"]:
            if "delivery" in version:
                check_release_detail(model, release_target(item, version), version)


def display(value):
    # No free text, quotes, URLs or extra lines inside an authorization sentence.
    return re.sub(r"[^\w.·-]+", "", value)[:36] or "所选对象"


def source(project, path, *, bound=True):
    string(path)
    binding = common["source_binder"](project, project)(path)
    require(binding["status"] == "bound" or (not bound and binding["status"] == "text"),
            "请提供可在本项目回读的原件：" + path)
    return {"source": path, "sourceBinding": binding}


def fresh(project, item, *, draft=False):
    old = item["sourceBinding"]
    if old["status"] == "bound" and source(project, item["source"])["sourceBinding"] != old:
        guidance = "请补正草案并重新独立审核" if draft else "请核对文件，恢复记录时的版本后重试"
        raise ValueError(f"原件已变化，{guidance}（{item['source']}）")


def design_blockers(report, earlier):
    """Keep the signed receipt intact. Replaying blocked work cannot authorize it."""
    if report.get("blockers"):
        return report["blockers"]
    for old in earlier:
        if not old.get("blockers"):
            continue
        if old["sha256"] == report["sha256"]:
            return ["原件内容未更新，须在新版中写明阻塞的解决依据"]
        # Normalize paths, anchors and line numbers without reading today's files.
        if project_source_name(None, old["source"]) == project_source_name(None, report["source"]):
            return ["原件沿用了阻塞稿的路径，请保留旧稿并另存新版"]
    return []


def plan_blockers(task, rd):
    if not rd.get("plan"):
        return []
    # revise removes the selection, but leaves the real receipts in order.
    earlier = (review["report"] for previous in task.get("rounds", [])[:rd["round"]]
               if previous["target"] == rd["target"] for review in previous["reviews"] if review["stage"] == "plan")
    return design_blockers(rd["plan"], earlier)


def evidence(project, row):
    text_fields(row, "source", "sha256")
    require(source(project, row["source"])["sourceBinding"]["sha256"] == row["sha256"],
            "原件已变化，请按当前版本复验：" + row["source"])


def project_source_name(project, source):
    """Validate a project-relative reference without opening today's file."""
    href = common["reference_href"](source)
    require(href, "请核对项目内文件路径：" + source)
    name, _, kind = common["source_tools"]()[0]["link_target"](project, "handbook.html", href)
    require(kind != "external", "请核对项目内文件路径：" + source)
    return name


def verification_inputs(project, files, inputs):
    """Pin declared dependencies and transitive static callers, never expand write access."""
    string_list(inputs)
    writes = {project_source_name(project, f) for f in files}
    names = {project_source_name(project, f) for f in inputs}
    require(len(names) == len(inputs) and len(writes) == len(files) and not writes.intersection(names),
            "核验依据不能重复或与本轮写入文件重叠")
    reader = common["source_tools"]()[0]
    for name in writes:
        reader["local_path"](project, name)
    names.update(verification()["callers"](project, writes, reader))
    return [dict(source=name, sha256=source(project, name)["sourceBinding"]["sha256"]) for name in sorted(names)]


def acceptance_scopes(target):
    mapping = target.get("acceptanceScope", {})
    require(isinstance(mapping, dict) and set(mapping) <= set(target["acceptance"]), "必验条件未列入目标")
    for parts in mapping.values():
        require(set(words(parts, "必验范围")) <= set(target["scope"]), "必验范围超出目标")
    return mapping


def acceptance_tasks(model, item, target):
    mapping = target.get("acceptanceTasks", {})
    require(isinstance(mapping, dict) and set(mapping) <= set(target["acceptance"]), "验收归属未列入目标")
    for tasks in mapping.values():
        for key in words(tasks, "验收任务"):
            require("versions" in item and owner(model, get(model["tasks"], key)) is item,
                    "验收任务必须属于同一需求")
    return mapping


def assign_acceptance(model, item, target):
    """Freeze the agreed owners where an endpoint alone cannot distinguish tasks."""
    if "versions" not in item:
        return
    grants = {t["id"]: intents()["recorded"](model, t, t["intent"])
              for t in requirements(model, item) if "intent" in t}
    terms = {key: grant["terms"] for key, grant in grants.items() if grant["base"] == target["base"]}
    mapping = dict(acceptance_tasks(model, item, target))
    for rule in target["acceptance"]:
        parts = set(target.get("acceptanceScope", {}).get(rule, target["scope"]))
        candidates = {key for key, data in terms.items() if parts.intersection(data["scope"])}
        owners = {key for key in candidates if rule in intents()["validate"](terms[key])}
        if rule in mapping:
            require(owners == set(mapping[rule]).intersection(terms), "验收任务与本人确认的条款不符：" + rule)
        elif owners and len(candidates) > 1:
            mapping[rule] = sorted(owners)
        if rule in mapping and set(mapping[rule]) <= terms.keys():
            covered = set().union(*(parts.intersection(terms[key]["scope"]) for key in mapping[rule]))
            require(covered == parts, "验收任务未覆盖适用端：" + rule)
    if mapping:
        target["acceptanceTasks"] = mapping


def task_rules(target, key, scope):
    mapping = acceptance_scopes(target)
    owners = target.get("acceptanceTasks", {})
    return {rule: set(scope).intersection(mapping.get(rule, target["scope"]))
            for rule in target["acceptance"] if rule not in owners or key in owners[rule]}


def stale_development(task, rd):
    """A superseded submission closes the round to revisions, even for a single part."""
    if "split" in rd:
        # Only this generation's writers count. A stale part cannot gain a new peer
        # while the main thread is still recovering the original acknowledgement.
        if "plan" not in rd or "cases" not in rd:
            return False
        return any(row.get("stale") and row["state"] in ("running", "delivering", "done")
                   for row in dispatcher()["split_requests"](task, rd).values())
    return any(row["stage"] == "develop" and row["round"] == rd["round"]
               and row["state"] == "done" and row.get("stale") for row in task.get("dispatches", {}).values())


def interrupted_development(task):
    rd = delivered(task)
    if not rd or rd.get("candidate") or "plan" not in rd or "cases" not in rd:
        return []
    records = task.get("dispatches", {})

    def last_writer(row):
        # An uncreated or unloaded retry uses the one handoff but never takes over the files.
        if "next" not in row:
            return True
        successor = records[row["next"]]
        return successor["state"] in ("uncreated", "failed") and "executor" not in successor

    return [row for row in records.values()
            if row["stage"] == "develop" and row["state"] == "failed" and "executor" in row
            and row["round"] == rd["round"] and last_writer(row)
            and row["version"] == dispatcher()["development_key"](task, rd, row.get("part"))]


def conflicted_candidate(model, item, task):
    """Locate the still-open candidate even if the corrective draft needs another edit."""
    rd = delivered(task)
    if rd and rd.get("priorDefects") and not rd.get("candidate"):
        rd = task["rounds"][rd["priorDefects"]["round"] - 1]
    if rd and rd["object"] == item["id"] and rd.get("candidate"):
        target = item["drafts"][rd["revision"] - 1]
        held = any(r["report"].get("kind") == "code" and task["dispatches"][r["request"]].get("held")
                   for r in rd["reviews"])
        adjusted = "intent" in rd and task["intent"] != rd["intent"]
        if target_version(item, target) == rd["target"] and (held or adjusted or reported_conflict(model, item, target)):
            return rd
    return None


def verify_carry_scope(previous, rd, *, require_change=True):
    keys = ("object", "context", "adopted", "baseline", "environment", "files", "dependencies")
    if require_change or "intent" not in rd or rd["intent"] == previous.get("intent"):
        keys += ("scope", "integration")
    require(all(rd.get(k) == previous.get(k) for k in keys), "须按原范围和原候选核对未修复缺陷")
    if require_change and rd["target"] == previous["target"]:
        before, after = previous.get("dependencyProof", {}), rd.get("dependencyProof", {})
        require(before and set(before) == set(after) == set(rd["dependencies"]) and before != after,
                "同一目标须有已核实的前置交付变化才能跨轮接手")


def interrupted_correction(flow, task, replacement, *, pausing=False):
    """Only a stopped, charged writer can cross a rule correction or a changed prerequisite."""
    dispatch = dispatcher()
    row = dispatch["interrupted_fix"](task, flow=flow)
    if not row:
        return None
    prior = task["rounds"][row["round"] - 1]
    item = owner(flow.model, task)
    target = item["drafts"][prior["revision"] - 1]
    if prior["object"] != item["id"] or prior["target"] != target_version(item, target):
        return None
    if not pausing and not reported_conflict(flow.model, item, target):
        # A dependency change permits a new round, never an unrelated target edit.
        if not replacement or replacement["target"] != prior["target"] or not prior["dependencies"]:
            return None
        proof = dispatch["dependency_proof"](flow.model, prior)
        if proof == prior.get("dependencyProof"):
            return None
        replacement.setdefault("dependencyProof", proof)
        verify_carry_scope(prior, replacement)
        flow.prerequisites(task, replacement)
    batch = task["batches"][-1]
    require(batch.get("resumedBy", batch["request"]) == row["id"]
            and all(batch[k] == v for k, v in row["batch"].items())
            and dispatch["terminal"](flow, row, prior, task) == row["terminal"],
            "修复批次或终态与原单不符")
    if "previous" in row or "replaces" in row:
        dispatch["verify_handoff"](flow, task, row)
    require(row.get("written"), f'请按原修复单 {row["id"]} 用 stopped --progress 核实已写范围')
    dispatch["fix_progress"](flow, task, row, row["written"])
    return row


def protect_round(task, project=None, *, preserve_open=False, correction=None, replacement=None, pausing=False):
    """Do not strand an outstanding review or a charged repair by replacing its scope."""
    active = [row for row in task.get("dispatches", {}).values()
              if row["state"] in ("pending", "running", "delivering")]
    prior = (interrupted_correction(correction, task, replacement, pausing=pausing)
             if correction and task.get("batches") else None)
    fixing = [b.get("resumedBy", b["request"]) for b in task.get("batches", []) if b["status"] == "fixing"]
    bugs = [b for b in task.get("bugs", []) if b["status"] == "fixing"]
    require(not any(r["stage"] == "fix" for r in active)
            and fixing == ([prior["id"]] if prior else [])
            and sorted(b["id"] for b in bugs) == (prior["batch"]["bugs"] if prior else [])
            and (preserve_open or not any(b["status"] == "open" for b in task.get("bugs", []))),
            "有在途修复或未修复缺陷，请先查原单、进展和原批次：" + task["id"])
    if active:
        raise ValueError(f'请先查原单 {task["id"]} / {active[0]["id"]}，核对终态和原件收讫后再变更范围')
    for stopped in interrupted_development(task):
        written = stopped.get("written")
        require(project and stopped.get("terminal") and written,
                f'请按原开发单 {stopped["id"]} 用 stopped --progress 核实已写范围')
        require(written == dispatcher()["development_progress"](project, stopped, delivered(task),
                                                               written.get("source")),
                "原开发单已写范围或进展原件已变化，请核对后再调整")
    return prior


def protect_correction(flow, item, task):
    """Keep outstanding defects attached while the user or product owner corrects a disputed rule."""
    unresolved = any(b["status"] == "open" for b in task.get("bugs", []))
    protect_round(task, flow.project, preserve_open=unresolved and bool(conflicted_candidate(flow.model, item, task)),
                  correction=flow)


def draft(flow, item, args):
    project, model = flow.project, flow.model
    drafts = item.setdefault("drafts", [])
    natural(args.revision, "草案修订")
    data = args.data
    fields(data, ["title", "detail", "source", "scope", "acceptance"],
           ["prd", "ui", "changes", "features", "acceptanceScope", "acceptanceTasks", "author"])
    if "author" in data:
        require(data["author"] == "main" and "intent" in subject(model, args.task),
                "负责人只能在本人已授权的任务中提交产品依据")
    words(data["scope"], "范围")
    words(data["acceptance"], "验收条件")
    acceptance_scopes(data)
    acceptance_tasks(model, item, data)
    candidate = {**data, **source(project, data["source"], bound=False), "base": len(item.get("versions", [])),
                 "revision": args.revision + 1, "reviews": [], "changes": []}
    previous = item["versions"][-1] if item.get("versions") else {}
    candidate.setdefault("features", previous.get("features", []))
    for key in ("prd", "ui"):
        if key in data:
            doc = data[key]
            fields(doc, ["source", "version"], [])
            candidate[key] = {"version": doc["version"], **source(project, doc["source"])}
    for change in common["object_list"](data, "changes"):
        fields(change, ["title", "source", "detail", "role", "environment", "baseline", "scope"],
               ["id", "base", "new", "task"])
        require("versions" in item, "独立任务拟改变正式功能，请先确认归属并关联需求")
        require(change["scope"] in data["scope"], "功能变更超出本期范围")
        if "task" in change:
            identifier(change["task"])
            task = find(model["tasks"], change["task"])
            require(not task or owner(model, task) is item, "功能变更关联了其他需求的任务")
        if "id" in change:
            fid = change["id"]
            identifier(fid)
            feature = find(model["features"], fid)
            require(feature and change.get("base") == len(feature["versions"]), "功能修订冲突：" + fid)
        else:
            require("base" not in change, "新功能不需要基础版次")
            fid = "feature-" + digest([item["id"], args.revision, change])[:12]
            require(change.get("new") is True or not any(x["title"] == change["title"] for x in model["features"]),
                    "已有同名功能，请核对标识和基础版次")
        candidate["changes"].append({**change, "id": fid, "base": change.get("base", 0),
                                     **source(project, change["source"], bound=False)})
    require(len({x["id"] for x in candidate["changes"]}) == len(candidate["changes"]), "同批功能重复")
    for fid in candidate["features"]:
        get(model["features"], fid)
    if args.revision < len(drafts):
        old = drafts[args.revision]
        if "acceptanceTasks" in old:
            candidate.setdefault("acceptanceTasks", old["acceptanceTasks"])
        require(all(old.get(k) == v for k, v in candidate.items() if k != "reviews")
                and all(k in candidate for k in old if k != "recordedAt"), "草案修订冲突，请先回读")
        return old
    require(args.revision == len(drafts), "草案修订冲突，请先回读")
    assign_acceptance(model, item, candidate)
    correcting = rule_conflict(model, item)
    if correcting:
        require(not pending_rule(model, item), "请先核对规则冲突原件收讫，再补正需求")
        require(any(candidate.get(k) != current(item).get(k) for k in
                    ("detail", "source", "sourceBinding", "scope", "acceptance", "acceptanceScope", "acceptanceTasks", "prd",
                     "ui", "features", "changes")), "业务规则有矛盾，请先补正原稿，不能仅换修订号")
    for task in ([item] if "contexts" in item else [item, *requirements(model, item)]):
        protect_correction(flow, item, task)
    candidate["recordedAt"] = now()
    drafts.append(candidate)
    return candidate


def prepare(flow, task, args):
    model = flow.model
    item = owner(model, task)
    target = current(item)
    data = args.data
    if "delta" in target:
        grant = intents()["recorded"](model, task, task["intent"])
        require("delta" in grant["terms"], "请按当前决定复核差异")
        retained = delta_scope(task, grant)
        require(all(data.get(k, v) == v for k, v in retained.items()), "实施范围或步骤变更须纳入差异复核")
        data = {**retained, **data}
    fields(data, ["scope", "baseline", "reason", "environment", "integration"],
           ["dependencies", "acceptance", "files", "inputs", "tdd", "solution", "steps", "rollback"])
    require(isinstance(data.get("tdd", False), bool), "tdd 必须为布尔值")
    for k in ("scope", "baseline"):
        words(data[k], k)
    require(set(data["scope"]) <= set(target["scope"]), "任务超出已审范围")
    mapping = acceptance_scopes(target)
    applicable = [c for c, parts in task_rules(target, task["id"], data["scope"]).items() if parts]
    checks = data.get("acceptance", applicable)
    require(set(words(checks, "验收条件")) <= set(applicable), "验收条件不属于当前目标或端")
    deps = data.get("dependencies", [])
    string_list(deps)
    require(task["id"] not in deps, "任务不能依赖自己")
    string_list(data.get("files", []))
    rd = {**data, "revision": target["revision"], "object": item["id"], "target": target_version(item),
          "adopted": adopted(model, task),
          "context": len(task["contexts"]), "round": args.round, "acceptance": checks, "dependencies": deps}
    rounds = task.setdefault("rounds", [])
    previous = rounds[args.round - 1] if args.round <= len(rounds) else None
    if previous is None or previous.get("proofVersion"):
        rd["proofVersion"] = 2
    if "inputs" in data or ("intent" in task and rd.get("files") and (previous is None or "inputs" in previous)):
        require(rd.get("files"), "核验依据须与本轮可写文件分开列明")
        rd["inputs"] = verification_inputs(flow.project, rd["files"], data.get("inputs", []))
    if "intent" in task:
        terms = intents()["verify"](flow, task)
        rd.update(intent=task["intent"], stop=terms["stop"], review=terms.get("review", []))
        goal = intents()["goal_for"](model, target, rd["intent"])
        expected = goal.get("expectations", {})
        require("expectations" not in terms or expected == terms["expectations"],
                "业务预期与本人决定不符，请只确认发生变化的条款")
        if "delta" in target:
            rd["delta"] = target["delta"]
            old, _ = intents()["delta_basis"](task, grant)
            require(goal.get("delta") == rd["delta"] and expected and ("rollback" in rd or old.get("delivery"))
                    and all(expected.get(rule) == old.get("expectations", {}).get(rule, expected.get(rule))
                            for rule in terms["delta"]["retained"]),
                    "保留样例的业务预期已变，请列入失效样例并重新独立复核")
            for pin in old.get("inputs", []):
                evidence(flow.project, pin)
            if old.get("delivery") and previous is None:
                flow.completed(task, old)
            require(not old.get("planSources") or old["planSources"] == plan_sources(flow.project, old["files"]),
                    "原方案所据实现已变化，不能直接复用")
        if terms["stop"] == "plan" and "steps" in rd:
            require("rollback" in rd and "inputs" in data and rd.get("files"), "请列明文件、只读依赖和回退方式")
            rd["planSources"] = plan_sources(flow.project, rd["files"])
        impact = terms.get("impact")
        if impact == "full" or (impact and expected and goal.get("impact") == impact
                                and (args.round == 1 or "confirmed" in target or goal.get("useCriteria") or "delta" in rd)
                                and not deps and not rd.get("tdd") and "solution" not in rd
                                and rd["integration"] == "single" and len(target["scope"]) == 1
                                and not target.get("ui") and not target.get("acceptanceTasks")):
            rd["impact"] = impact
        if "confirmed" in target:
            require(rd.get("impact") == impact and rd.get("files") and "steps" in rd,
                    "直接引用原话须列明文件与实施步骤，风险扩大须补正目标并独立审核")
        if (("delta" in rd or goal.get("useCriteria") and impact != "local" or "confirmed" in target and impact == "local")
                and not target.get("ui") and not target.get("acceptanceTasks") and criteria_allowed(rd, terms)):
            rd["useCriteria"] = True
        intents()["check_round"](get(model["receipts"], task["intent"])["result"], target, rd, task["id"])
        if expected:
            rd["expectations"] = {rule: expected[rule] for rule in checks}
    if rd.get("impact") == "query" and "confirmed" not in target:
        base = previous.get("queryBase") if previous else verification()["query_base"](flow.project, rd, dispatcher()["worktrees"]()["git"])
        if base:
            rd["queryBase"] = base
    if "steps" in rd and not compact_plan(rd, terms if "intent" in rd else {}):
        string(rd["steps"])
        require("expectations" in rd and rd["stop"] == "delivery" and not rd["review"]
                and rd.get("impact") != "full" and not deps and not rd.get("tdd")
                and (args.round == 1 or "confirmed" in target or rd.get("useCriteria")),
                "合并实施步骤仅限首轮单人开发，指定审核、依赖、TDD 或续接须单独提交方案")
    local_only = ("expectations" in rd and all(len(mapping.get(c, [])) == 1 for c in checks)
                  and {mapping[c][0] for c in checks} == set(rd["scope"]))
    require(rd["integration"] == "required" or
            (rd["integration"] == "single" and (len(rd["scope"]) == 1 or local_only)),
            "多端必须联调并另行复审，除非已确认每条验收仅适用单端且覆盖完整")
    # Omission and explicit opt-out identify the same ordinary round, including on replay.
    if not rd.get("tdd"):
        rd.pop("tdd", None)
    if previous is not None:
        old = previous
        require(old.get("steps") == rd.get("steps") and old.get("solution") == rd.get("solution")
                and old.get("tdd", False) == rd.get("tdd", False)
                and all(old.get(k) == v for k, v in rd.items()), "交付轮次冲突，请回读后开新轮")
        return old
    require(args.round == len(rounds) + 1, "交付轮次冲突，请回读后开新轮")
    require(not task.get("deferred"), "任务已延期，须先重新核对接续范围")
    require("solution" in rd or "solution" not in rd.get("review", []), "本人指定技术方案人审，请先提交方案并核对采用决定")
    if item.get("solutions") or "solution" in rd:
        solutions()["attach"](flow, item, rd)
    # A sibling can discover a rule conflict while this task receives a code defect.
    # Bring only the untouched candidate back for review under fresh rules and approvals.
    issues = [b["id"] for b in task.get("bugs", []) if b["status"] == "open"]
    previous = conflicted_candidate(model, item, task) if issues else None
    if previous:
        # A stale dependency may change without a target revision. Only the original
        # candidate may return for a new review, with fresh approvals and dependencies.
        verify_carry_scope(previous, rd, require_change=False)
        rd["priorDefects"] = {"round": previous["round"], "bugs": sorted(issues),
                              "candidate": dispatcher()["candidate_key"](task, previous)}
    prior = protect_round(task, flow.project, preserve_open="priorDefects" in rd, correction=flow, replacement=rd)
    if prior:
        old = rounds[prior["round"] - 1]
        verify_carry_scope(old, rd)
        rd["priorFix"] = {"round": old["round"], "request": prior["id"]}
    if "acceptanceScope" in target:
        rd["acceptanceScope"] = mapping
    if rd["integration"] == "required" and len(rd["scope"]) > 1:
        rd["linkedOperations"] = True
    if "expectations" in rd:
        rd["exploration"] = True
    if "steps" in rd:
        rd["plan"] = derived_plan(rd)
    if uses_criteria(rd):
        rd["cases"] = acceptance_cases(rd, goal)
    dispatcher()["check_planned_retests"](task, rd)
    rd.update(approvals={}, reviews=[], generation={"plan": 1, "design": 1}, recordedAt=now())
    if "intent" in rd:
        rd["checks"] = {}
    rounds.append(rd)
    return rd


def requirements(model, item):
    return [t for t in model["tasks"] if t.get("requirement") == item["id"]
            or (not t.get("requirement") and any(ref["id"] == item["id"]
                for c in t["contexts"] for ref in c["requirements"]))]


def historical_reference(task, requirement):
    """A completed v1 cross-requirement observation is history, never a current delivery."""
    if any(k in task for k in TASK_FIELDS):
        return False
    links = [(c["revision"], r["id"]) for c in task["contexts"] for r in c["requirements"]]
    if len({key for _, key in links}) < 2:
        return False
    context = max(n for n, key in links if key == requirement)
    result = next((r for r in reversed(task["results"]) if r["context"] == context), None)
    return bool(result and not result.get("gap"))


def feature_matches(feature, change):
    """Compare the version actually produced by merge, even with interleaved roles."""
    index = change["base"]
    return (0 <= index < len(feature["versions"]) and feature["versions"][index]["revision"] == index + 1
            and all(feature["versions"][index][k] == change[k] for k in FEATURE_FIELDS))


def decision_key(action, obj, version, number, binding):
    return digest([action, obj, version, number, binding])


def matches_decision(receipt, rid):
    return receipt["id"] in (rid, rid + "-" + digest(receipt["decision"])[:12])


def retired_settings(receipts):
    """A recorded legacy setting may follow a still valid approval in the same thread."""
    for record in receipts:
        if record["action"] != "budget" or record["round"] != 0:
            continue
        key = decision_key("budget", record["object"], record["version"], 0, record["result"])
        if record["id"] == "receipt-" + key[:24] and str(record["result"].get("to")) == record["version"]:
            yield record["decision"], key[:16]


def release_review(target, report, receipt):
    """The approval binds the complete review, including its originating task and round."""
    version = digest(report)
    matches = [r for r in target["reviews"] if r["stage"] == "archive-requirement"
               and r["version"] == version and r["request"] == receipt["result"].get("review")]
    require(len(matches) == 1, "缺少唯一对应本次交付的整项归档复核")
    review = matches[0]
    key = decision_key("requirement", receipt["object"], str(target["revision"]), 0,
                       {"version": version, "review": review})
    require(matches_decision(receipt, "receipt-" + key[:24]), "整项归档复核与原授权对象或版本不符")
    return review


def release_target(item, version):
    release = version["delivery"]
    target = next((draft for draft in item["drafts"] if draft["base"] + 1 == version["revision"]
                   and target_version(item, draft) == release["target"]), None)
    require(target and release["tasks"], "缺少正式交付对应的目标或任务")
    return target


def checked_release_changes(model, item, version):
    target = release_target(item, version)
    check_release_detail(model, target, version)
    requirement = item["id"]
    delivery = version["delivery"]
    saved = get(model["receipts"], delivery["receipt"])
    report = {k: delivery[k] for k in ("target", "tasks", "deferred")}
    review = release_review(target, report, saved)
    require(saved["action"] == "requirement" and saved["object"] == requirement and saved["round"] == 0
            and saved["version"] == str(target["revision"]) and dual(review["report"])
            and saved["result"] == {**report, "revision": version["revision"], "review": review["request"]}
            and all(version[k] == target[k] for k in ("title", "source", "sourceBinding")),
            "正式收录与本次归档复核、回执不符")
    changes = delivered_changes(target, report)
    require(version["features"] == list(dict.fromkeys(target["features"] + [c["id"] for c in changes])),
            "正式收录与当期功能范围不符")
    for change in changes:
        require(feature_matches(get(model["features"], change["id"]), change),
                "正式功能修订与当期归档不符：" + change["id"])
    return changes


def released_context(model, task, rd, requirement, *, previous_release=False):
    """Only recorded changes in this requirement can account for newer feature versions."""
    item = get(model["requirements"], requirement)
    version = prior_release(item, task, rd)
    require(version, "请核对正式收录版本和原交付")
    base = version["revision"] - 1
    merged = set()
    # Earlier saved projections only accounted for this one release.
    releases = [version] if previous_release else item["versions"][base:]
    for release in releases:
        if "delivery" in release:
            for change in checked_release_changes(model, item, release):
                merged.add((change["id"], change["base"] + 1))
    return base, merged


def adopted(model, task, *, released_requirement=None, released_round=None, legacy=False, previous_release=False):
    base, merged = None, set()
    if released_requirement is not None:
        rd = delivered(task) if released_round is None else released_round
        base, merged = released_context(model, task, rd, released_requirement, previous_release=previous_release)
        if legacy:
            merged = set()  # Reproduce the previous handbook's stricter feature hint, for reading only.
    history = task["contexts"]
    if not history:
        return digest([task["id"], task["detail"]])
    ctx = history[-1]
    originals = []
    for group in ("requirements", "features"):
        for ref in ctx[group]:
            versions = get(model[group], ref["id"])["versions"]
            version = versions[ref["revision"] - 1]
            if group == "features":
                versions = [v for v in versions if v["environment"] == version["environment"] and v["role"] == version["role"]]
                # Never skip an intervening manual edit, even when the newest version was released.
                released = all((ref["id"], v["revision"]) in merged for v in versions[versions.index(version) + 1:])
            else:
                released = ref["id"] == released_requirement and ref["revision"] == base
            require(version == versions[-1] or released,
                    "采用的产品版本已过期，请核对当前差异并重新关联")
            originals.append(version)
    return digest([task["id"], task["detail"], ctx, originals])


def scope_key(task, rd):
    scope = {k: rd[k] for k in ("object", "target", "revision", "context", "adopted", "round", "scope", "baseline",
                               "acceptance", "acceptanceScope", "reason", "environment", "integration",
                               "dependencies", "files", "priorDefects", "priorFix", "tdd", "solution", "solutionReceipt",
                               "intent", "solutionProof", "expectations", "linkedOperations", "steps", "impact", "exploration",
                               "useCriteria", "inputs", "rollback", "planSources", "delta", "queryBase",
                               "proofVersion") if k in rd}
    if "priorFix" in rd and rd["target"] == task["rounds"][rd["priorFix"]["round"] - 1]["target"]:
        # In a same-target takeover this is the changed input that the new approvals must cover.
        scope["dependencyProof"] = rd["dependencyProof"]
    if "planningIntent" in rd:
        scope["intent"] = rd["planningIntent"]
    return scope


def approval_scope(task, rd):
    """Planning can run in parallel. Human decisions must pin every delivered prerequisite."""
    scope = scope_key(task, rd)
    if rd.get("dependencies"):
        proof = rd.get("dependencyProof")
        require(isinstance(proof, dict) and set(proof) == set(rd["dependencies"]),
                "缺少批准时的前置交付摘要，请按当前交付重新核对用例与开工决定")
        scope["dependencyProof"] = proof
    return scope


def approval_binding(task, rd, which, proof, previous=None):
    binding = {"scope": approval_scope(task, rd), "proof": proof,
               "generation": rd["generation"]["design" if which == "cases" else "plan"]}
    if which == "start" and "planningIntent" in rd:
        binding["execution"] = rd["intent"]
    if previous and rd.get("delivery") and rd["dependencies"]:
        # Already delivered legacy rounds bound dependencies at development.
        # Only replay their exact old receipt. Never mint another one this way.
        legacy = {**binding, "scope": scope_key(task, rd)}
        if previous["result"] == {"sha256": digest(legacy)}:
            return legacy
    return binding


def human_review(rd, which):
    return "intent" not in rd or which in rd["review"]


def checked(rd, which):
    return (rd["approvals"] if human_review(rd, which) else rd["checks"]).get(which)


def engineering_check(task, rd, which):
    proof = rd["cases" if which == "cases" else "plan"]
    stages = ("design", "cases") if which == "cases" else ("plan",)
    return digest([approval_binding(task, rd, which, proof), *[latest(rd["reviews"], k) for k in stages]])


def sentence(action, obj, title, version, number, binding, hint):
    fingerprint = decision_key(action, obj, version, number, binding)

    def key(value):
        return display(value) + ("·" + digest(value)[:16] if len(value) > 36 else "")

    label = display(title) + " " + key(obj)
    if number:
        label += " 第" + str(number) + "轮"
    if action in ("open", "link") and len(hint) > 290:
        # Keep previously complete previews unchanged. Shorten only the
        # requirement ID, never the formal revision or the bound identity.
        choice, requirement, revision = hint.split(" ")
        hint = f"{choice} {key(requirement)} {revision}"
    return f"确认{LABELS[action]} {label} {hint[:290]} [{fingerprint[:16]}]", fingerprint


class Workflow:
    def __init__(self, model, project, host, preview=False):
        self.model = model
        self.project = project
        self.host = host
        self.preview = preview
        self.sentences = []
        self.checked = set()
        self.replayed = set()
        self.receiving = None

    def decision(self, action, item, version, number, binding, hint, result, previous=None, *, archived=False,
                 question=None):
        require(not archived or (previous and action in ("requirement", "cases", "start", "solution", "intent", "renew", "defer")),
                "回读历史决定须指定已收录成果的原回执")
        text, key = sentence(action, item["id"], item["title"], version, number, binding, hint)
        if not previous:
            self.sentences.append(text)
        receipts = self.model.setdefault("receipts", [])
        rid = "receipt-" + key[:24]
        old = find(receipts, previous or rid)
        if previous:
            require(old and matches_decision(old, rid),
                    "当前范围或版本有变，请重新核对人工决定")
        if old:
            require(old["result"] == result, "相同对象和授权的成果摘要冲突，请查原回执")
        if self.preview and not previous:
            return {"id": rid, "result": result}
        renew = not previous and action in ("cases", "start", "link", "defer", "renew")
        lookup = {"archived": True} if archived else {}
        if question:
            lookup["question"] = question
        previous_ref = old["decision"] if old and not renew else None
        if previous_ref and not archived:
            history = tuple(retired_settings(receipts))
            if history:
                lookup["retired"] = history
        ref = self.host["require_decision"](self.project, text, previous=previous_ref, **lookup)
        if renew and old and old["decision"] != ref:
            rid += "-" + digest(ref)[:12]
            old = find(receipts, rid)
        if old:
            require(old["decision"] == ref and old["result"] == result and old["action"] == action
                    and old["object"] == item["id"] and old["version"] == version and old["round"] == number,
                    "同一授权的回执与原件不符")
            self.replayed.add(old["id"])
            return old
        receipt = {"id": rid, "action": action, "object": item["id"], "version": version,
                   "round": number, "decision": ref, "result": result,
                   "recordedAt": now()}
        receipts.append(receipt)
        return receipt

    def verify_owner_failure(self, task, before, failure):
        dispatcher()["verify_bug_sources"](self.project, failure["report"], repair_files=before["candidate"]["files"])
        if failure["stage"] == "test":
            dispatcher()["execution_checks"](self, task, before, failure)

    def verify_implementation(self, saved):
        self.host["require_main"](self.project, saved["thread"])
        evidence(self.project, saved["report"]["selfTest"])

    def verify_materials(self, target, *, draft=False):
        fresh(self.project, target, draft=draft)
        for key in ("prd", "ui"):
            if key in target:
                fresh(self.project, target[key], draft=draft)
        for change in target["changes"]:
            fresh(self.project, change, draft=draft)

    def verify_pins(self, task, rd, *, newer_files=None):
        """Return the paths used as replacements, so the caller can verify each writer."""
        for material in rd.get("inputs", []):
            evidence(self.project, material)
        if rd.get("planSources") is not None:
            require(rd["planSources"] == plan_sources(self.project, rd["files"]), "仅授权方案，业务原件已变化")
        if not rd["context"]:
            return set()
        if newer_files is None:
            if self.receiving and self.receiving[0]["task"] == task["id"] and self.receiving[1].action == "created":
                # Creation reports an existing writer. Its file list may first arrive with its receipt.
                return set()
            writes = dispatcher()["pin_writes"](self, task, rd)
            paths = {self.release_path(name)[0]: sha for name, sha in writes.items()}
        else:
            # An archived round has no in-flight writes. Its own authenticated manifest
            # and verified later deliveries of this requirement are the only replacements.
            paths = {self.release_path(f["source"])[0]: f["sha256"] for f in rd["candidate"]["files"]}
            paths.update((path, f["sha256"]) for path, f in newer_files.items())
        used = set()

        def check(record):
            if record["sourceBinding"]["status"] != "bound":
                return
            path = self.release_path(record["source"])[0]
            if path in paths:
                used.add(path)
                if paths[path] is not None:
                    evidence(self.project, {"source": record["source"], "sha256": paths[path]})
                return
            fresh(self.project, record)

        context = task["contexts"][rd["context"] - 1]
        for group in ("requirements", "features"):
            for ref in context[group]:
                version = get(self.model[group], ref["id"])["versions"][ref["revision"] - 1]
                check(version)
                proof = version.get("proof")
                if proof:
                    if "receipt" in proof:
                        used.update(self.verify_pinned_test(proof, paths))
                    else:
                        check(proof)
        return used

    def verify_pinned_test(self, proof, paths):
        """Preserve the log and receipt. Only the writer's own inputs can have changed."""
        receipt = proof["receipt"]
        fresh(self.project, proof)
        fresh(self.project, receipt)
        tests = common["source_tools"]()[1]
        root = self.project.resolve()
        args = SimpleNamespace(project=self.project, receipt=receipt["source"])
        result = tests["check"](args, root)
        reason = "已采用的实测依据已失效，请按当前版本复验：" + receipt["source"]
        require(result["execution"] == "succeeded", reason)
        if not paths:
            require(result["freshness"] == "current", reason)
            return set()
        require(result["freshness"] in ("current", "stale"), reason)
        saved = dispatcher()["original_record"](root, {"source": receipt["source"],
                                                       "sha256": receipt["sourceBinding"]["sha256"]})
        before = saved["inputs_before"]
        roots = tests["valid_snapshot"](root, before)
        excluded = {tests["relative"](root, f["source"]) for f in (receipt, proof)}
        after, marks = tests["snapshot"](root, roots, excluded)
        entries = {f["path"]: f for f in after["files"]}
        allowed = {}
        for name in entries.keys() | {f["path"] for f in before["files"]}:
            # A snapshot uses literal names. Match release_path's device/inode for
            # aliases and the exact name for missing files or distinct hard links.
            identity = marks.get(name, ())[:2]
            path = identity if identity in paths else name
            if path in paths:
                entry = entries.get(name, {})
                require(entry.get("kind") == "file" and paths[path] in (None, entry["sha256"]), reason)
                allowed[name] = path
        require([f for f in before["files"] if f["path"] not in allowed] ==
                [f for f in after["files"] if f["path"] not in allowed], reason)
        fresh(self.project, proof)
        fresh(self.project, receipt)
        return set(allowed.values())

    def verify_target(self, item):
        target = current(item)
        require(target["base"] == len(item.get("versions", [])), "正式需求修订冲突，请补正草案后重新审核")
        self.verify_materials(target, draft=True)
        for change in target["changes"]:
            feat = find(self.model["features"], change["id"])
            require((len(feat["versions"]) if feat else 0) == change["base"],
                    "功能修订冲突：" + change["id"] + "，请整批重新核对")
        return target

    def progress_record(self, progress):
        fresh(self.project, progress)
        return dispatcher()["original_record"](self.project, {"source": progress["source"],
                                                              "sha256": progress["sourceBinding"]["sha256"]})

    def verify(self, record, version, stage, task):
        row = verify_record(self.model, record, version, stage, task=task, live=True)
        key = (record["task"], record["request"], digest(record["report"]))
        if key not in self.checked:
            if stage == "requirements" and "uiDelta" in record["report"]:
                target = next(d for d in task["drafts"] if target_version(task, d) == version)
                ui_review(self.model, task, target, record["report"], flow=self)
            verify_receipt(self, row, record["report"], previous=row["receipt"])
            if "previous" in row or "replaces" in row:
                dispatcher()["verify_handoff"](self, subject(self.model, row["task"]), row)
            dispatcher()["verify_owner_ack"](self, row)
            self.checked.add(key)
        return record["report"]

    def rules(self, item, *, collecting_failure=False, designing=False):
        target = self.verify_target(item)
        require(collecting_failure or not rule_conflict(self.model, item),
                "业务规则有矛盾或尚有未决问题，请补正需求、独立复审后再开工")
        require(collecting_failure or designing or not prototype_pending(self.model, item),
                "请核收原型并纳入草案，按实际交稿重新独立审核")
        if "confirmed" in target:
            require(target["confirmed"] == item.get("intent"), "需求授权有变化，请补正目标并独立复核差异")
            intents()["verify"](self, item)
            return target
        # Failed re-reviews can only be bypassed to settle requests that were already issued.
        review = next((r for r in reversed(target["reviews"]) if r["stage"] == "requirements"
                       and (not collecting_failure or dual(r["report"]))), None)
        scope = target_version(item)
        report = self.verify(review, scope, "requirements", item)
        require(dual(report), "暂停执行；状态机和前后端逻辑闭环必须分别通过且没有未决问题")
        return target

    def round(self, task, number, *, collecting_failure=False):
        rd = delivered(task)
        require(rd and rd["round"] == number, "请核对当前交付轮次")
        item = owner(self.model, task)
        target = self.rules(item, collecting_failure=collecting_failure)
        if "intent" in rd and not collecting_failure:
            require(rd["intent"] == task["intent"], "需求授权已变化，请按新范围准备本轮")
            intents()["goal_for"](self.model, target, rd["intent"], rd)
        require(rd["object"] == item["id"] and rd["target"] == target_version(item)
                and rd["adopted"] == adopted(self.model, task)
                and rd["context"] == len(task["contexts"]), "目标或采用版已变化，请重新核对范围、用例和方案")
        require(not task.get("deferred"), "任务已延期；请重新确认范围")
        self.verify_pins(task, rd)
        if "acceptanceScope" in rd:
            require(rd["acceptanceScope"] == acceptance_scopes(current(item)), "适用端与原审目标不符")
        return rd

    def released_rounds(self, item, *, after=0):
        """Walk the requirement's approved manifests, newest first, even after tasks move on."""
        versions = [v for v in item.get("versions", []) if "delivery" in v]
        receipts = {r["id"] for r in self.model["receipts"]
                    if r["action"] == "requirement" and r["object"] == item["id"]}
        require(receipts == {v["delivery"]["receipt"] for v in versions}, "正式交付与整项归档回执不符")
        if not versions:
            return
        dispatch = dispatcher()
        for version in reversed(versions):
            if version["revision"] <= after:
                break
            release = version["delivery"]
            target = release_target(item, version)
            self.verify_release_decision(item, target, version)
            for entry in release["tasks"]:
                task = get(self.model["tasks"], entry["task"])
                number = entry["round"]
                require(type(number) is int and 1 <= number <= len(task.get("rounds", [])),
                        "缺少原交付轮次：" + task["id"])
                old = task["rounds"][number - 1]
                require(old["object"] == item["id"] and old["target"] == release["target"]
                        and old["revision"] == target["revision"] and old["scope"] == entry["scope"]
                        and old.get("delivery") == entry["delivery"], "正式收录与原交付不符：" + task["id"])
                # Authenticate the file list before filtering it. Live dependency heads
                # and the current on-disk bytes need not equal this historical round.
                dispatch["verify_candidate_receipt"](self, task, old)
                archived = {**task, "bugs": list(dispatch["released_bugs"](task, old))}
                require(old["delivery"]["sha256"] == dispatch["review_chain"](self, archived, old, "delivery"),
                        "原交付摘要不符：" + task["id"])
                files = common["object_list"](old["candidate"], "files")
                require(files and all(dispatch["historical_source"](f) for f in files), "历史候选缺少原始文件摘要")
                yield version, task, old

    def later_files(self, item, revision):
        """Only later formal deliveries of the same requirement can replace historical bytes."""
        files = {}
        for _, _, old in self.released_rounds(item, after=revision):
            for entry in old["candidate"]["files"]:
                files.setdefault(self.release_path(entry["source"])[0], entry)
        return files

    def release_path(self, source):
        """Resolve the same project link as source_binder, retaining raw references for evidence."""
        reader = common["source_tools"]()[0]
        name = project_source_name(self.project, source)
        _, info = reader["checked_path"](self.project, name)
        # Match the normalized name even if a replacement changes the inode between
        # lookups. Hard links overlap for authorization but do not supersede each other.
        if not info or not info.st_ino:
            # Fold only unresolved pairs. A differently cased, existing file may be distinct.
            return name, (name, ("unresolved", normalize("NFC", name.casefold())))
        identity = (info.st_dev, info.st_ino)
        return (name if info.st_nlink > 1 else identity), (name, identity)

    def check_release_before_start(self, task, rd):
        item = owner(self.model, task)
        try:
            history = list(self.released_rounds(item))
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
            raise ValueError(f'开工前无法核实 {item["id"]} 的历史交付，请复查归档版本和原件。{exc}') from exc
        if not history:
            return
        planned = {source: self.release_path(source) for source in rd.get("files", [])}
        allowed = {alias for _, aliases in planned.values() for alias in aliases}
        expected, pins, manifests = {}, {}, {}
        for version, other, old in history:
            files = manifests.setdefault(version["revision"], {})
            if old["context"] and prior_release(item, other, old) is version:
                require(old["adopted"] == adopted(self.model, other, released_requirement=item["id"], released_round=old),
                        "历史采用版已变化，请复核：" + other["id"])
                pins.setdefault(version["revision"], []).append((other, old))
            for f in old["candidate"]["files"]:
                path, aliases = self.release_path(f["source"])
                files[path] = f
                if not allowed or not allowed.isdisjoint(aliases):
                    expected.setdefault(path, f)
        # A replacement can change the inode between two equivalent spellings.
        # Trust even a disjoint result only while the approved paths are stable.
        for source, original in planned.items():
            require(self.release_path(source) == original, "开工前原件已变化，请核实来源、影响及授权范围：" + source)
        if not expected and not pins:
            return

        # No unrelated prerequisite or pending write can replace a release.
        replacements, writers = {}, []
        for other in requirements(self.model, item):
            old = delivered(other)
            if (other is task or other.get("deferred") or not old or not old.get("delivery")
                    or old["object"] != rd["object"] or old["target"] != rd["target"]):
                continue
            files = {self.release_path(f["source"])[0]: f for f in old["candidate"]["files"]}
            overlap = expected.keys() & files.keys()
            if overlap:
                self.finish(other, old["round"])
                expected.update((path, files[path]) for path in overlap)
            elif pins:
                writers.append((other, old, files))
            replacements.update(files)

        for f in expected.values():
            try:
                evidence(self.project, f)
            except (OSError, ValueError) as exc:
                raise ValueError("开工前原件已变化，请核实来源、影响及授权范围：" + f["source"]) from exc
        used = set()
        for revision, files in manifests.items():  # Newest release first.
            for other, old in pins.get(revision, []):
                used.update(self.verify_pins(other, old, newer_files=replacements))
            for path, f in files.items():
                replacements.setdefault(path, f)
        for other, old, files in writers:
            if not used.isdisjoint(files):
                self.finish(other, old["round"])

    def approve(self, task, rd, which, *, recheck=False, archived=False):
        if "intent" in rd:
            intents()["verify"](self, task, rd, archived=archived)
            require(which == "cases" or rd["stop"] == "delivery", "仅授权方案和用例，未授权开发")
        if which == "start" and not recheck:
            self.planning(task, rd, "cases")
        proof = self.planning(task, rd, which)
        slot = checked(rd, which)
        if human_review(rd, which):
            require(not recheck or slot, "尚缺人工决定：" + LABELS[which])
        if (which == "start" and not recheck and not slot
                and not rd.get("priorDefects") and not rd.get("priorFix")):
            if "delta" in rd:
                previous, _ = intents()["delta_basis"](task, intents()["recorded"](self.model, task, rd["intent"]))
                if previous.get("delivery"):
                    self.completed(task, previous)
            self.check_release_before_start(task, rd)
        version = proof["version"]
        scope = "、".join(display(x) for x in rd["scope"])
        hint = f'目标{rd["revision"]} 版{display(version)} {display(rd["environment"])} {scope}'
        if which == "start":
            if "solution" in rd or owner(self.model, task).get("solutions"):
                report = solutions()["verify_plan"](self, task, rd, starting=not recheck)
                if report:
                    hint = f'技术方案{rd["solution"]} 选项{display(report["choice"])} ' + hint
            hint += " 含范围内修复与复验"
        elif rd.get("tdd"):
            hint = self.host["TDD_HINT"].format(len(proof["tdd"])) + hint
        if not human_review(rd, which):
            proof_key = engineering_check(task, rd, which)
            if recheck:
                require(slot == proof_key, "请核对本轮独立审核和前置交付")
            else:
                rd["checks"][which] = proof_key
            return None
        saved = get(self.model["receipts"], slot) if recheck else None
        binding = approval_binding(task, rd, which, proof, saved)
        receipt = self.decision(which, task, version, rd["round"], binding, hint, {"sha256": digest(binding)},
                                previous=slot if recheck else None, archived=archived)
        if not recheck:
            rd["approvals"][which] = receipt["id"]
        return receipt

    def planning(self, task, rd, which):
        if which == "start" and "steps" in rd:
            require(rd.get("plan") == derived_plan(rd) and not plan_blockers(task, rd), "实施步骤变化或仍有阻塞")
            return rd["plan"]
        if which == "cases" and uses_criteria(rd):
            target = subject(self.model, rd["object"])["drafts"][rd["revision"] - 1]
            goal = intents()["goal_for"](self.model, target, rd["intent"], rd)
            require(rd["cases"] == acceptance_cases(rd, goal), "验收与本人决定或独审原件不符")
            dispatcher()["check_planned_retests"](task, rd)
            dispatcher()["business_checks"](rd)
            return rd["cases"]
        name = "design" if which == "cases" else "plan"
        author = latest(rd["reviews"], name)
        scope = scope_key(task, rd)
        report = self.verify(author, digest([scope, name, rd["generation"][name]]), name, task)
        evidence(self.project, report)
        key = "cases" if which == "cases" else "plan"
        require(report == rd.get(key), "拟采用稿与原始交付不符，请查原件")
        if which == "cases":
            dispatcher()["tdd_entries"](report, rd)
            dispatcher()["check_planned_retests"](task, rd)
            if "cases" in planning_stages(rd):
                review = latest(rd["reviews"], "cases")
                verdict = self.verify(review, digest([scope, author]), "cases", task)
                require(assessment(verdict), "用例未独立通过，请修订后重新请审")
            dispatcher()["business_checks"](rd)
        else:
            issues = plan_blockers(task, rd)
            require(not issues, "实施方案仍有阻塞项，请核实后修订方案，再确认开工。" + "、".join(issues))
        return report

    def authorized(self, task, number):
        rd = self.round(task, number)
        for key in ("cases", "start"):
            self.approve(task, rd, key, recheck=True)
        return rd

    def released_dependency(self, rd, other, dep, *, historical=False, newer_files=None):
        """Reuse a verified historical prerequisite without granting it new work."""
        if not historical and dep["object"] != rd["object"]:
            return False
        obj = owner(self.model, other)
        version = prior_release(obj, other, dep)
        if not version:
            return False
        same_release = dep["object"] == rd["object"] and dep["target"] == rd["target"]
        replacements = (newer_files if same_release and newer_files is not None
                        else self.later_files(obj, version["revision"]))
        self.verify_release(obj, other, dep, version, newer_files=replacements)
        return True

    def prerequisites(self, task, rd, *, historical=False, newer_files=None):
        for other, dep in dependencies(self.model, task, rd):
            try:
                if self.released_dependency(rd, other, dep, historical=historical, newer_files=newer_files):
                    continue
                if historical:
                    self.round(other, dep["round"])
                    for key in ("cases", "start"):
                        self.approve(other, dep, key, recheck=True, archived=True)
                else:
                    self.authorized(other, dep["round"])
                self.completed(other, dep)
            except (OSError, ValueError) as exc:
                raise ValueError(f'前置任务 {other["id"]} 暂停，请核实后续接。{exc}') from exc

    def execution(self, task, number):
        rd = self.authorized(task, number)
        self.prerequisites(task, rd)
        return rd

    def completed(self, task, rd, *, newer_files=None):
        require(rd.get("delivery"), "尚未完成本轮测试、必验项或独立复验")
        dispatcher()["verify_delivery"](self, task, rd, newer_files=newer_files)
        require(not any(b["status"] != "closed" for b in task.get("bugs", [])), "还有缺陷未复验")
        return rd

    def finish(self, task, number):
        return self.completed(task, self.execution(task, number))

    def verify_release(self, item, task, rd, version, *, newer_files=None):
        """Verify one historical delivery. The caller walks all its prerequisites once."""
        require(version is prior_release(item, task, rd), "请核对正式收录版本和原交付")
        target = item["drafts"][rd["revision"] - 1]
        self.verify_materials(target)
        require(rd["adopted"] == adopted(self.model, task, released_requirement=item["id"], released_round=rd),
                "历史采用版已变化，请复核：" + task["id"])
        rules = latest(target["reviews"], "requirements")
        require(dual(self.verify(rules, rd["target"], "requirements", item)), "历史需求审核已失效")
        if "intent" in rd:
            rid = intents()["reviewed_id"](self.model, rd["intent"], rules["report"])
            intents()["check_goal"](self.model, rules["report"], target, rid, rd)
        self.verify_release_decision(item, target, version)
        for key in ("cases", "start"):
            self.approve(task, rd, key, recheck=True, archived=True)
        # Preserve the original spelling for the code receipt, including aliases.
        newer_files = newer_files or {}
        replacements = {}
        for f in rd["candidate"]["files"]:
            later = newer_files.get(self.release_path(f["source"])[0])
            if later:
                replacements[f["source"]] = later["sha256"]
        self.completed(task, rd, newer_files=replacements)
        self.verify_pins(task, rd, newer_files=newer_files)

    def verify_release_decision(self, item, target, version):
        release = version["delivery"]
        report = {k: release[k] for k in ("target", "tasks", "deferred")}
        saved = get(self.model["receipts"], release["receipt"])
        review = release_review(target, report, saved)
        require(dual(self.verify(review, digest(report), "archive-requirement", item)), "历史归档复核已失效")
        # A requirement created by open --new-requirement may not have a register origin.
        before = (item["versions"][target["base"] - 1] if target["base"] else
                  item.get("origin", {"title": release.get("approvedTitle", item["title"])}))
        self.decision("requirement", {"id": item["id"], "title": before["title"]}, str(target["revision"]), 0,
                      {"version": digest(report), "review": review}, archive_hint(target, report),
                      {**report, "revision": version["revision"], "review": review["request"]},
                      previous=saved["id"], archived=True)

    def whole(self, item):
        self.rules(item)
        target = current(item)
        accepted, checked, deferred, integrated = [], set(), [], set()
        commitments = {}
        history, verified_files = {}, {}
        for task in requirements(self.model, item):
            if historical_reference(task, item["id"]):
                continue
            if task.get("deferred"):
                saved = task["deferred"]
                require(not any(b["status"] != "closed" for b in task.get("bugs", [])),
                        "延期任务仍有未修复或待复验缺陷，不能整项归档：" + task["id"])
                data = {k: v for k, v in saved.items() if k != "receipt"}
                rd = delivered(task)
                require(rd and not rd.get("delivery") and data["task"] == task["id"]
                        and data["target"] == target_version(item)
                        and all(data[k] == rd[k] for k in ("target", "round", "scope", "acceptance")),
                        "延期依据与本期目标或原承诺不符，请重新确认")
                self.decision("defer", task, saved["target"], saved["round"], data,
                              "、".join(display(s) for s in data["scope"]), data, previous=saved["receipt"])
                deferred.append(saved)
                commitments[task["id"]] = saved["acceptance"]
                continue
            rd = delivered(task)
            require(rd, "仍有未交付任务：" + task["id"])
            prior = prior_release(item, task, rd)
            if prior:
                history.setdefault(prior["revision"], []).append((task, rd, prior))
                continue
            self.finish(task, rd["round"])
            for f in rd["candidate"]["files"]:
                verified_files[self.release_path(f["source"])[0]] = f
            # finish verified the original observations and the subsequent independent review.
            # A declared endpoint can have no applicable cases, so scope alone proves nothing.
            cases = {c["id"]: c["rule"] for c in rd["cases"]["cases"]}
            checked.update((o["scope"], cases[o["case"]]) for o in
                           latest(rd["reviews"], "test")["report"]["observations"] if not o.get("exploratory"))
            if rd["integration"] == "required":
                integrated.update((o["scope"], cases[o["case"]])
                                  for o in latest(rd["reviews"], "integration")["report"]["observations"]
                                  if o["mode"] == "actual" and o["verdict"] == "pass" and not o.get("exploratory"))
            commitments[task["id"]] = rd["acceptance"]
            accepted.append({"task": task["id"], "round": rd["round"], "scope": rd["scope"],
                             "delivery": rd["delivery"]})
        require(accepted, "仅有设计、未拆任务或尚无已交付任务，不能整项归档")
        # A later writer can move on without relinquishing a file it formally replaced.
        # Authenticate those manifests before using them to explain any older pins.
        manifests = {}
        if history:
            for version, _, old in self.released_rounds(item, after=min(history)):
                manifests.setdefault(version["revision"], []).append(old)
        for revision in sorted(history.keys() | manifests.keys(), reverse=True):
            for task, rd, prior in history.get(revision, []):
                self.verify_release(item, task, rd, prior, newer_files=verified_files)
                self.prerequisites(task, rd, historical=True, newer_files=verified_files)
            for old in manifests.get(revision, []):
                for f in old["candidate"]["files"]:
                    verified_files.setdefault(self.release_path(f["source"])[0], f)
        scope = {part for row in accepted for part in row["scope"]}
        outstanding = set(target["scope"]) - scope
        require(outstanding <= {part for d in deferred for part in d["scope"]}, "仍有未交付范围")
        mapping = acceptance_scopes(target)
        if len(scope) > 1:
            if latest(target["reviews"], "requirements")["report"].get("goal", {}).get("expectations"):
                cross = {(part, rule) for part, rule in checked if len(mapping.get(rule, target["scope"])) > 1}
                require(scope <= {p for p, _ in checked} and cross <= integrated,
                        "缺少本期适用端实测或跨端联调、回读和联调后独立审核")
            else:
                require(scope <= {p for p, _ in integrated}, "缺少本期跨端联调、回读和联调后独立审核")
        postponed = {(part, rule) for d in deferred for part in d["scope"] for rule in d["acceptance"]}
        for rule, owners in acceptance_tasks(self.model, item, target).items():
            require(all(rule in commitments.get(key, []) for key in owners), "缺少指定任务的验收或延期依据：" + rule)
        for criterion in target["acceptance"]:
            for part in mapping.get(criterion, target["scope"]):
                require((part, criterion) in checked or (part, criterion) in postponed,
                        "本期缺少必要验收依据：" + criterion + " · " + part)
        report = {"target": target_version(item), "tasks": accepted, "deferred": deferred}
        changes = delivered_changes(target, report)
        if deferred:
            previous = item["versions"][-1]["features"] if item["versions"] else []
            excluded = {c["id"] for c in target["changes"]} - {c["id"] for c in changes}
            require(not (excluded & (set(target["features"]) - set(previous))),
                    "延期的功能不能作为本期新增关联，请核对草案范围")
        return report


def envelope(row, report):
    return {"request": row["id"], "task": row["task"], "stage": row["stage"], "role": row["role"],
            "version": row["version"], "round": row["round"], "report": report}


def verify_record(model, record, version, stage, *, task=None, live=False):
    """Check a stored dispatch and its matching answer. Only a live check authorizes work."""
    require(record and record["version"] == version and record["stage"] == stage,
            "暂停执行；缺少当前版本的独立回执，请重新审核：" + stage)
    source_task = subject(model, record["task"])
    if task is not None:
        scope = owner(model, source_task) if stage in PRODUCT else source_task
        require(scope["id"] == task["id"], "原件归属与本次任务不符")
    row = source_task.get("dispatches", {}).get(record["request"])
    require(row and row["state"] == "done" and row["id"] == record["request"] and row["task"] == record["task"]
            and row["stage"] == stage and version == row["version"] and record["role"] == row["role"] == ROLES[stage]
            and row["round"] == record["round"] and row.get("receipt") == record["receipt"],
            "独立派发或原件收讫未核实")
    receipt = row["receipt"]
    main = row.get("receivedBy", row["main"])
    if row.get("mainOnly"):
        require(row["via"] == "direct" and not row.get("stale") and clean_review(stage, record["report"]),
                "只有直派且无遗留问题的独立审核可由主会话一次核收")
    recipients = {main} if row["owner"] == row["main"] or row.get("mainOnly") else {main, row["owner"]}
    require(isinstance(row.get("acks"), dict)
            and row.get("isolation") in ("fork_turns=none", "fork_context=false", "desktop-new-thread")
            and row.get("executor") == receipt["thread"] and row["dispatcher"] == receipt["parent"]
            and row["executor"] not in (row["owner"], row["main"], main)
            and all(row["acks"].get(who, {}).get("sha256") == receipt["sha256"] for who in recipients),
            "独立执行者、父会话或收讫不符")
    # Old host references hash the original bytes, which may include JSON whitespace.
    if not live or "envelopeSha256" in row:
        require(row.get("envelopeSha256", receipt["sha256"]) == digest(envelope(row, record["report"])),
                "原始结论摘要不符，请回查宿主原件")
    author = dispatcher()["verify_author"](model, source_task, row)
    if not live and stage == "requirements" and author:
        verify_record(model, author, author["version"], "ui", task=source_task)
    if not live and stage == "requirements" and "uiDelta" in record["report"]:
        item = owner(model, source_task)
        target = next(d for d in item["drafts"] if target_version(item, d) == version)
        ui_review(model, item, target, record["report"])
    return row


def request_issued_at(row):
    return next(h["at"] for h in reversed(row["history"]) if h["action"] in ("open", "retry", "proxy"))


def verify_receipt(flow, row, report, previous=None, *, history=False):
    original = envelope(row, report)
    submitted = original
    if row.get("observationFiles"):
        require(row["stage"] in ("integration", "test") and "observationFiles" not in report, "原件索引与实测冲突")
        compact = dict(report)
        compact["observationFiles"] = [{k: obs[k] for k in ("source", "sha256")}
                                       for obs in compact.pop("observations")]
        submitted = envelope(row, compact)
    receipt = flow.host["require_receipt"](flow.project, row["executor"], canonical(submitted),
                                           parent=row["dispatcher"], previous=previous, role=row["role"],
                                           history=history or previous is not None, issued_at=request_issued_at(row))
    if previous and "envelopeSha256" in row:
        require(row["envelopeSha256"] == digest(original), "原始结论摘要不符，请回查宿主原件")
    require(receipt["thread"] == row["executor"] and receipt["parent"] == row["dispatcher"],
            "原件派发关系不符")
    return receipt


def defect_checkpoint(task, rd):
    pending = {b["id"]: b["status"] for b in task.get("bugs", []) if b["status"] != "closed"}
    if pending:
        progress = {k: r["written"] for k, r in task.get("dispatches", {}).items() if r.get("written")}
        return {"bugs": pending, "sha256": digest([rd, task["bugs"], task.get("batches", []), progress])}


def defer(flow, task, args):
    rounds = task.get("rounds", [])
    require(1 <= args.round <= len(rounds) and (task.get("requirement") or "intent" in task),
            "须明确原需求、任务和本轮承诺")
    rd = rounds[args.round - 1]
    if args.command == "defer":
        data = {"task": task["id"], "target": rd["target"], "round": rd["round"], "scope": rd["scope"],
                "acceptance": rd["acceptance"], "reason": args.reason, "next": args.next}
        checkpoint = defect_checkpoint(task, rd)
        if checkpoint:
            data["checkpoint"] = checkpoint
    else:
        data = task.get("deferred")
        if not data or data["round"] != args.round:
            data = next((r["result"] for r in reversed(flow.model["receipts"])
                         if r["action"] == "reopen" and r["object"] == task["id"] and r["round"] == args.round), None)
        require(data and data["target"] == rd["target"], "尚无本轮延期任务")
        if task.get("deferred") and data.get("checkpoint"):
            protect_round(task, flow.project, preserve_open=True, correction=flow, pausing=True)
            original = {k: v for k, v in data.items() if k != "receipt"}
            flow.decision("defer", task, rd["target"], rd["round"], original,
                          "、".join(display(s) for s in rd["scope"]), original,
                          previous=data["receipt"], archived=True)
    receipt = flow.decision(args.command, task, rd["target"], rd["round"], data,
                            "、".join(display(s) for s in rd["scope"]), data)
    if receipt["id"] in flow.replayed:
        return receipt
    require(rd is delivered(task) and not rd.get("delivery"), "须指定尚未交付的当前轮次")
    if args.command == "defer":
        protect_round(task, flow.project, preserve_open="intent" in task or bool(rd.get("candidate")),
                      correction=flow, pausing=True)
        require(rd["target"] == target_version(owner(flow.model, task)), "本轮目标已变化，请核对延期承诺")
        require(not task.get("deferred") or all(task["deferred"].get(k) == v for k, v in data.items()),
                "已登记不同的延期依据")
        task["deferred"] = {**data, "receipt": receipt["id"]}
    else:
        require(data == task.get("deferred"), "本轮已恢复，请查原回执")
        del task["deferred"]
    return receipt


def delivered_changes(target, report):
    accepted = {(t["task"], s) for t in report["tasks"] for s in t["scope"]}
    deferred = {(t["task"], s) for t in report["deferred"] for s in t["scope"]}
    included = []
    for change in target["changes"]:
        part = change["scope"]
        if "task" in change:
            key = (change["task"], part)
            require(key in accepted or key in deferred, "功能变更与本期任务、端不符：" + change["title"])
            apply = key in accepted
        else:
            apply = any(s == part for _, s in accepted)
            require(not apply or not any(s == part for _, s in deferred),
                    "同端部分延期，请在草案 changes 中指定变更所属 task 并重新审核：" + change["title"])
        if apply:
            included.append(change)
    return included


def release_detail(model, target, report):
    if not report["deferred"]:
        return target["detail"]
    delivered_scope, accepted = set(), set()
    for entry in report["tasks"]:
        task = get(model["tasks"], entry["task"])
        number = entry["round"]
        require(type(number) is int and 1 <= number <= len(task["rounds"]), "正式说明缺少原交付轮次")
        rd = task["rounds"][number - 1]
        require(rd["scope"] == entry["scope"] and rd["target"] == report["target"], "正式说明与原交付不符")
        delivered_scope.update(rd["scope"])
        accepted.update(rd["acceptance"])
    return ("本期交付 " + "、".join(sorted(delivered_scope)) + "。验收条件 " + "、".join(sorted(accepted))
            + "。延期任务 " + "、".join(row["task"] for row in report["deferred"])
            + " 仍按原承诺跟踪，完整目标见当时草案。")


def check_release_detail(model, target, version):
    require(version["detail"] == release_detail(model, target, version["delivery"]),
            "正式需求说明与原草案或当期交付不符，请核对原件")


def merge(model, item, report):
    target = current(item)
    available = list(target["features"])
    for change in delivered_changes(target, report):
        feature = find(model["features"], change["id"])
        if feature is None:
            require(not change["base"] and (change.get("new") or
                    not any(f["title"] == change["title"] for f in model["features"])), "功能版本或同名冲突")
            feature = {"id": change["id"], "versions": []}
            model["features"].append(feature)
        version = {k: change[k] for k in FEATURE_FIELDS}
        feature["title"] = version["title"]
        feature["versions"].append({**version, "revision": len(feature["versions"]) + 1, "recordedAt": now()})
        if feature["id"] not in available:
            available.append(feature["id"])
    revision = {k: target[k] for k in ("title", "source", "sourceBinding")}
    revision["detail"] = release_detail(model, target, report)
    if not item["versions"] and "origin" not in item:
        report["approvedTitle"] = item["title"]
    item["title"] = target["title"]
    item["versions"].append({**revision, "revision": len(item["versions"]) + 1, "features": available,
                             "recordedAt": now(), "delivery": report})


def archive_hint(target, report):
    return f'目标{target["revision"]} 任务' + "、".join(display(t["task"]) for t in report["tasks"])


def archive(flow, subject_item, args):
    kind = args.kind
    number = args.round or 0
    item = subject_item if kind == "task" else owner(flow.model, subject_item)
    require((kind == "task") == ("contexts" in item), "归档对象与类型不一致")
    if kind == "task":
        require(number, "任务归档须明确轮次")
        rd = delivered(item)
        if rd and number <= len(item["rounds"]):
            archived = item["rounds"][number - 1]
            if archived.get("archive"):
                saved = get(flow.model["receipts"], archived["archive"])
                require(saved["action"] == "task" and saved["object"] == item["id"] and saved["round"] == number
                        and saved["result"] == {"delivery": archived["delivery"], "whenPassed": args.when_passed},
                        "同一归档轮次的成果摘要或授权条件冲突")
                return saved
        if not rd:
            local = item.get("minor")
            require(local and number == 1 and not args.when_passed, "无本轮交付与验收依据")
            verify_correction(flow, item)
            proof = {k: v for k, v in local.items() if k != "archive"}
            receipt = flow.decision(kind, item, local["version"], number, proof, "局部改字", proof)
            local["archive"] = receipt["id"]
            return receipt
        require(rd["round"] == number, "只能归档当前指定交付轮次")
        if args.when_passed and flow.preview:
            flow.execution(item, number)
        else:
            flow.finish(item, number)
        data = {"scope": approval_scope(item, rd), "approvals": rd["approvals"], "whenPassed": args.when_passed}
        if "checks" in rd:
            data["checks"] = rd["checks"]
        evidence_ref = rd.get("delivery", {})
        if not args.when_passed:
            data["delivery"] = evidence_ref
        hint = "目标" + str(rd["revision"]) + " " + display(rd["environment"]) + " " + "、".join(
            display(s) for s in rd["scope"])
        if args.when_passed:
            hint = "按本轮已审用例全部实测通过后 " + hint
        receipt = flow.decision(kind, item, rd["target"], number, data, hint,
                                {"delivery": evidence_ref, "whenPassed": args.when_passed})
        require(not rd.get("archive") or rd["archive"] == receipt["id"], "该轮已有不同任务归档回执")
        rd["archive"] = receipt["id"]
        return receipt

    require(not number and not args.when_passed, "请按指定设计或需求版本单独核验归档")
    target = current(item)
    require(args.revision == target["revision"], "归档草案修订冲突，请先回读")
    stage = "archive-" + kind
    review = latest(target["reviews"], stage)
    if kind == "requirement":
        if len(item["versions"]) == target["base"] + 1:
            saved = item["versions"][-1].get("delivery")
            require(saved and saved["target"] == target_version(item), "正式需求版本已改变")
            prior = get(flow.model["receipts"], saved["receipt"])
            require(prior["action"] == kind and prior["object"] == item["id"]
                    and prior["version"] == str(target["revision"]), "请核实整项归档回执")
            return prior
        report = flow.whole(item)
        version = digest(report)
        result = {**report, "revision": target["base"] + 1}
        hint = archive_hint(target, report)
    else:
        flow.rules(item)
        require(target.get(kind), "尚无该设计原件")
        version = digest([stage, target_version(item), target[kind]])
        result = {"target": target_version(item), "design": target[kind]}
        hint = f'目标{target["revision"]} 设计{display(target[kind]["version"])}'
    require(dual(flow.verify(review, version, stage, item)), "独立归档复核未通过，请先解决问题")
    result["review"] = review["request"]
    receipt = flow.decision(kind, item, str(target["revision"]), 0, {"version": version, "review": review}, hint, result)
    if kind == "requirement" and not flow.preview:
        merge(flow.model, item, {**report, "receipt": receipt["id"]})
    return receipt


def correction_version(flow, task, data):
    require(not task.get("rounds") and not task.get("drafts"), "已进入正式流程的任务不能改称局部改字")
    item = owner(flow.model, task)
    if item is not task:
        flow.rules(item)
    fields(data, ["source", "line", "before", "after", "evidence"], [])
    text_fields(data, "source", "before", "after")
    old, new = data["before"], data["after"]
    if "intent" in task:
        terms = intents()["verify"](flow, task)
        expected = f'第{data["line"]}行「{old}」改为「{new}」'
        require(item is task and terms["stop"] == "delivery" and not terms.get("review")
                and terms["scope"] == [data["source"]] and terms["acceptance"] == [expected]
                and not terms["counterexamples"], "仅可自检本人明确授权的独立单处勘误，其他改动请走正式审核")
    # Free-form one-character substitutions can change permissions and state.
    require((old, new) in {("以提交", "已提交"), ("以保存", "已保存"), ("帐户", "账户"),
                           ("帐单", "账单"), ("帐号", "账号")},
            "仅可记录已知错别字，规则、权限、状态或其他含义不明的改动请另审")
    bound = source(flow.project, data["source"])
    path = common["source_tools"]()[0]["local_path"](flow.project.resolve(), data["source"])
    require(path.suffix.lower() == ".txt" and task["source"] == data["source"]
            and task["sourceBinding"]["status"] == "bound", "请先登记修改前的纯文案原件，源码变更请另审")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == bound["sourceBinding"]["sha256"], "文案读取期间发生变化")
    lines = raw.decode("utf-8").splitlines(keepends=True)
    line = natural(data["line"], "行号")
    require(0 < line <= len(lines) and lines[line - 1].count(new) == 1, "未查到唯一的文字修正")
    lines[line - 1] = lines[line - 1].replace(new, old)
    require(sha256("".join(lines).encode()).hexdigest() == task["sourceBinding"]["sha256"],
            "与登记原文不符或存在额外改动，须另行审核")
    evidence(flow.project, data["evidence"])
    return digest([data, bound, target_version(item) if item is not task else None])


def verify_correction(flow, task):
    local = task["minor"]
    data = {k: local[k] for k in ("source", "line", "before", "after", "evidence")}
    require(("intent" not in task or local["receipt"] == task["intent"])
            and local["version"] == correction_version(flow, task, data), "文字修正原件或依据已变化")


def minor(flow, task, data):
    """Record a single, explicitly approved copy correction after its self-check."""
    version = correction_version(flow, task, data)
    old, new = data["before"], data["after"]
    receipt = (get(flow.model["receipts"], task["intent"]) if "intent" in task
               else flow.decision("minor", task, version, 1, data, display(old) + "改为" + display(new),
                                  {"sha256": version}))
    require(not task.get("minor") or task["minor"]["version"] == version, "已有不同的局部修正，须重新确认范围")
    if not task.get("minor"):
        task["minor"] = {**data, "version": version, "receipt": receipt["id"], "recordedAt": now()}
    return receipt


def mutate(flow, args):
    task = subject(flow.model, args.task)
    item = owner(flow.model, task)
    command = args.command
    choosing = command in ("approve", "archive") and args.kind == "solution"
    require(choosing or "contexts" in task or command in ("draft", "archive", "dispatch"), "请先确认任务归属并登记")
    info = {"id": task["id"], "kind": "task" if "contexts" in task else "requirement"}
    if choosing:
        info.update(solutions()["decide"](flow, task, args, archive=command == "archive"))
    elif command == "draft":
        require(not task.get("deferred"), "任务已延期")
        if "intent" in task:
            terms = intents()["verify"](flow, task)
            require(task is not item or set(terms["scope"]) == set(args.data["scope"]), "目标超出授权范围")
        target = draft(flow, item, args)
        if "intent" in task:
            intents()["check_target"](terms, target, task["id"])
        if target.get("acceptanceTasks"):
            info["acceptanceTasks"] = target["acceptanceTasks"]
        info.update(organization=item["id"], revision=target["revision"], version=target_version(item))
    elif command == "submit":
        info.update(dispatcher()["submit"](flow, task, args))
    elif command == "prepare":
        if item is task and "intent" in task and not item.get("drafts") and "rollback" in args.data:
            receipt = get(flow.model["receipts"], task["intent"])
            require(receipt["result"]["terms"]["stop"] == "plan", "仅授权方案时可直接准备简案")
            task["drafts"] = [intents()["confirmed_target"](task, receipt)]
        flow.rules(item)
        rd = prepare(flow, task, args)
        if rd.get("stop") == "plan" and "rollback" in rd:
            info.update(status="planned", plan=rd["plan"])
        if uses_criteria(rd):
            info["criteria"] = rd["cases"]["cases"]
        if "inputs" in rd:
            info["inputs"] = [f["source"] for f in rd["inputs"]]
        info.update(round=rd["round"], target=rd["target"], planning=planning_stages(rd),
                    verification=dispatcher()["check_order"](rd))
    elif command == "revise":
        rd = flow.round(task, args.round)
        key = "design" if args.kind == "cases" else "plan"
        require(key in planning_stages(rd), "请保留已核实的步骤与正反例，变更须另开一轮")
        require(1 <= args.generation <= rd["generation"][key], "稿次冲突，请核对原稿次")
        if args.generation == rd["generation"][key]:
            require(not rd.get("candidate") and not stale_development(task, rd), "已有实现，请保留原轮次并开新轮")
            require(args.kind in rd, "尚无待退回的原稿")
            protect_round(task, flow.project, preserve_open="priorDefects" in rd,
                          correction=flow if "priorFix" in rd else None, replacement=rd)
            rd["generation"][key] += 1
            rd["approvals"].pop("cases" if key == "design" else "start", None)
            rd.get("checks", {}).pop("cases" if key == "design" else "start", None)
            del rd[args.kind]
        info.update(generation=args.generation + 1)
    elif command == "approve":
        require(args.round and args.revision is None, "用例或开工须明确轮次，不按技术方案版次授权")
        rd = flow.round(task, args.round)
        flow.prerequisites(task, rd)
        if rd["dependencies"]:
            # Preview uses a disposable model. The actual write recalculates
            # the same key and persists it atomically with the first decision.
            if "dependencyProof" not in rd:
                rd["dependencyProof"] = dispatcher()["dependency_proof"](flow.model, rd)
        keys = ("cases", "start") if args.kind == "both" else (args.kind,)
        info["receipts"] = []
        for k in keys:
            # A technical edit must not ask again for the other, unchanged human checkpoint.
            reuse = "intent" in rd and args.kind == "both" and k in rd["approvals"]
            receipt = flow.approve(task, rd, k, recheck=reuse)
            if receipt:
                info["receipts"].append(receipt)
        if "checks" in rd:
            info["checks"] = rd["checks"]
        if rd.get("tdd") and "cases" in keys:
            info["tdd"] = rd["cases"]["tdd"]
    elif command == "dispatch":
        require("contexts" in task or args.stage in (*PRODUCT, *SOLUTION, "pm", "ui"), "本阶段须登记任务")
        info.update(dispatcher()["dispatch"](flow, task, args))
    elif command == "archive":
        info["receipt"] = archive(flow, task, args)
    elif command in ("defer", "reopen"):
        info["receipt"] = defer(flow, task, args)
    elif command == "minor":
        info["receipt"] = minor(flow, task, args.data)
    else:
        raise ValueError("未知任务操作")
    return info

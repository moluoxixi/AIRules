"""Bind native dispatch events to the adopted scope and verified original answers."""
from copy import copy
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256
from itertools import chain
from pathlib import Path
import re
from runpy import run_path


HERE = Path(__file__).resolve().parent
actions = run_path(str(HERE / "dispatch.py"))
transition = actions["transition"]
assertions = run_path(str(HERE / "atlas_assertion.py"))
life = run_path(str(HERE / "lifecycle.py"))
require, fields, text_fields, words = (life[k] for k in ("require", "fields", "text_fields", "words"))
digest, latest, evidence = (life[k] for k in ("digest", "latest", "evidence"))
assessment, scope_key, identifier = (life[k] for k in ("assessment", "scope_key", "identifier"))
ROLES = life["ROLES"]
AUTHORS = {"architecture-review": ("lw-architect",), "requirements": ("lw-pm", "lw-ui"), "cases": ("lw-test-designer",),
           "pre": ("lw-developer",), "post": ("lw-developer",), "fix": ("lw-tester",)}


def timestamp(value):
    life["string"](value)
    at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(at.utcoffset() is not None, "请记录真实时间及时区")
    return at


def started_at(row):
    """The executor can finish before the main thread records its creation."""
    opened = next((h["at"] for h in reversed(row["history"]) if h["action"] in ("open", "proxy", "retry")), None)
    require(opened, "缺少原单启动时间")
    start = timestamp(opened)
    if "createdAtMs" in row:
        start = max(start, datetime.fromtimestamp(row["createdAtMs"] / 1000, timezone.utc))
    return start


def event_time(row, value, label):
    at = timestamp(value)
    received = next((timestamp(h["at"]) for h in row["history"] if h["action"] == "receipt"), None)
    require(started_at(row) <= at <= datetime.now(timezone.utc) and (not received or at <= received),
            label + "时间须在本次派单执行期间，不能早于启动、晚于收讫或在未来")
    return at


def finding_time(row, report, bug):
    found = event_time(row, bug["foundAt"], "缺陷发现")
    if row["stage"] in ("integration", "test"):
        failures = [o for o in report["observations"] if o["mode"] == "actual"
                    and o["verdict"] == "fail" and o["scope"] == bug["scope"]]
        require(not failures or any(timestamp(o["at"]) <= found for o in failures),
                "缺陷发现时间早于对应端的实测失败")
    return found


def tdd_entries(report, rd, assigned=None):
    """Validate the reviewed checklist before limiting it to a writer's approved scope."""
    if not rd.get("tdd"):
        require("tdd" not in report, "本轮未选择 TDD，请先核对开工方式")
        return []
    entries = report.get("tdd")
    require(isinstance(entries, list) and entries, "TDD 用例须列出公开测试入口及可观察结果")
    rules = {case["id"]: case["rule"] for case in report["cases"]}
    selected = []
    seen = set()
    for entry in entries:
        fields(entry, ["case", "entry", "observe"], ["scope"])
        text_fields(entry, "case", "entry", "observe")
        key = (entry["case"], entry["entry"].strip())
        require(key[0] in rules and key not in seen, "TDD 入口重复或未关联本版用例")
        seen.add(key)
        allowed = set(rd["scope"]).intersection(rd.get("acceptanceScope", {}).get(rules[key[0]], rd["scope"]))
        scope = set(words(entry["scope"], "TDD 适用端")) if "scope" in entry else allowed
        require(scope and scope <= allowed, "TDD 入口超出关联用例的适用端")
        if assigned is None or scope.intersection(assigned):
            selected.append(entry)
    return selected


def dispatched_tdd(rd, row):
    """Use the same approved entries for the outgoing template and the original answer."""
    assigned = None
    if row["stage"] == "develop" and "part" in row:
        assigned = life["get"](rd["split"]["parts"], row["part"])["scope"]
    elif row["stage"] == "fix":
        assigned = row["batch"]["scope"]
    return tdd_entries(rd["cases"], rd, assigned)


def checks(report, rd):
    cases = life["common"]["object_list"](report, "cases")
    seen = set()
    for case in cases:
        text_fields(case, "id", "rule", "precondition", "steps", "expected", "risk")
        require(case["id"] not in seen and case["rule"] in rd["acceptance"], "用例重复或没有对应验收条件")
        assertions["stated"](case["expected"])
        seen.add(case["id"])
    require(set(c["rule"] for c in cases) == set(rd["acceptance"]), "用例未覆盖本轮所有验收条件")
    life["string_list"](report.get("gaps"))
    life["string_list"](report.get("excluded", []))
    tdd_entries(report, rd)


def business_checks(rd):
    """A passing case review cannot override independent business facts."""
    design = rd["cases"]
    if "expectations" in rd or not rd.get("delivery"):
        require(not design["gaps"], "用例仍有影响验收的缺口，请退回修订：" + "、".join(design["gaps"]))
    if "expectations" not in rd:
        return
    for case in design["cases"]:
        expected = rd["expectations"].get(case["rule"])
        require(expected and assertions["matches_detail"](assertions["stated"](expected),
                                                          assertions["stated"](case["expected"])),
                "用例与需求独审的业务预期不符，请退回修订：" + case["id"] + " · " + case["rule"])


def applicable(rd, mapping=None):
    mapping = rd.get("acceptanceScope", {}) if mapping is None else mapping
    return {(case["id"], part) for case in rd["cases"]["cases"] for part in rd["scope"]
            if part in mapping.get(case["rule"], rd["scope"])}


def integration_pairs(rd, pairs):
    """Keep cross-endpoint obligations. A separately required integration still needs evidence."""
    if rd["integration"] != "required":
        return set()
    if "expectations" not in rd:
        return pairs
    parts = {}
    for cid, part in pairs:
        parts.setdefault(cid, set()).add(part)
    return {(cid, part) for cid, part in pairs if len(parts[cid]) > 1} or pairs


def business_contract(rd):
    return {k: rd[k] for k in ("target", "intent", "scope", "baseline", "environment", "acceptance",
                               "acceptanceScope", "expectations", "cases", "inputs", "integration") if k in rd}


def execution_packet(task, rd, row):
    contract = business_contract(rd)
    return dict(candidateKey=candidate_key(task, rd), contractKey=digest(contract), contract=contract,
                candidate=rd["candidate"]["candidate"], files=rd["candidate"]["files"], task=task["id"],
                round=rd["round"], stage=row["stage"], dispatch=row["id"], version=row["version"])


def replay(project, model, args):
    """Return the same execution inputs before and after collection, without consulting a host session."""
    task = life["get"](model["tasks"], args.task)
    row = task.get("dispatches", {}).get(args.request)
    require(row and row["stage"] in ("test", "integration") and row["state"] in ("pending", "running", "delivering", "done")
            and not row.get("stale") and not row.get("held"), "没有可重放的实测单")
    rd = request_round(task, row)
    item = life["owner"](model, task)
    require(rd.get("proofVersion") == 2 and rd.get("candidate") and rd["target"] == life["target_version"](item)
            and task.get("intent") == rd.get("intent") and life["delivered"](task) is rd,
            "实测任务或授权已变，请核对当前候选")
    packet = execution_packet(task, rd, row)
    require(packet["candidateKey"] == args.candidate_key and packet["contractKey"] == args.contract_key,
            "候选或锁定的业务契约摘要不符")
    life["Workflow"](model, project, {}).verify_materials(life["current"](item))
    for pin in rd.get("inputs", []):
        evidence(project, pin)
    code_files(project, rd["candidate"], development_origin(task, rd))
    key = packet["candidateKey"]
    for stage in check_order(rd):
        if stage == row["stage"]:
            break
        prior = latest(rd["reviews"], stage)
        life["verify_record"](model, prior, key, stage, task=task)
        require(assessment(prior["report"]), "前序核验尚未通过")
        key = digest([key, prior])
    require(row["version"] == key, "派单不属于此候选")
    if row["state"] == "done":
        record = latest(rd["reviews"], row["stage"])
        require(record["request"] == row["id"], "请按当前实测原单重放")
        life["verify_record"](model, record, key, row["stage"], task=task)
        real_checks(project, record["report"], rd, row["stage"], task, record)
    return packet


def proof_document(task, rd, review, key, entry):
    binding = {"contractKey": digest(business_contract(rd))} if rd.get("proofVersion") == 2 else {}
    return {**binding, "task": task["id"], "round": rd["round"], "stage": review["stage"],
            "dispatch": review["request"], "version": review["version"],
            "candidate": rd["candidate"]["candidate"], "candidateKey": candidate_key(task, rd),
            "baseline": rd["baseline"], key: {k: v for k, v in entry.items() if k not in ("source", "sha256")}}


def observation_document(task, rd, review, obs):
    return proof_document(task, rd, review, "observation", obs)


def milestone_document(task, rd, review, milestone):
    return proof_document(task, rd, review, "milestone", milestone)


def check_document(task, rd, review, original, expected):
    row = task["dispatches"][review["request"]]
    require(row["stage"] == review["stage"] in ("test", "integration") and row["version"] == review["version"]
            and row["task"] == task["id"] and row["round"] == rd["round"]
            and digest(original) == digest(expected),
            "实测原件与任务、候选、基线、阶段或本次记录不一致")
    return row


def historical_source(record):
    """An offline projection may show the original claim only with a recorded source binding."""
    text_fields(record, "source", "sha256")
    return re.fullmatch("[0-9a-f]{64}", record["sha256"]) is not None


def accepted_business(rd, text):
    """Match a separate acceptance original against every applicable case and endpoint."""
    remaining = applicable(rd)
    if not remaining:
        return False
    expected = {case["id"]: life["canonical"](assertions["stated"](case["expected"]))
                for case in rd["cases"]["cases"]}
    if not text.lstrip().startswith("["):
        if len(remaining) != 1:
            return False
        case, _ = remaining.pop()
        return life["canonical"](assertions["stated"](text)) == expected[case]
    for entry in life["common"]["parse_json"](text):
        fields(entry, ["case", "scope", "actual"], [])
        pair = entry["case"], entry["scope"]
        if pair not in remaining or not isinstance(entry["actual"], dict):
            return False
        if life["canonical"](entry["actual"]) != expected[entry["case"]]:
            return False
        remaining.remove(pair)
    return not remaining


DEPLOYED = assertions["DEPLOYED"]


def milestone_real(milestone, rd=None):
    try:
        text_fields(milestone, "environment", "actual")
        assertions["check_real"](milestone)
        if not historical_source(milestone):
            return False
        actual = milestone["actual"].strip()
        if milestone["verdict"] == "pass":
            if milestone["kind"] == "deployment":
                return bool(DEPLOYED.fullmatch(actual))
            return milestone["kind"] == "acceptance" and rd is not None and accepted_business(rd, actual)
        return (milestone["verdict"] == "fail" and not DEPLOYED.fullmatch(actual)
                and not assertions["transport_only"](actual, deployment=milestone["kind"] == "deployment"))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return False


def milestone_proof(task, rd, review, milestone, original):
    """Deployment or acceptance may precede testing, but never the candidate being tested."""
    text_fields(milestone, "kind", "at", "environment", "actual", "verdict")
    expected = milestone_document(task, rd, review, milestone)
    require(review["stage"] == "test" and milestone["kind"] in ("deployment", "acceptance")
            and milestone["verdict"] in ("pass", "fail") and milestone.get("candidateKey") == expected["candidateKey"],
            "部署和业务验收须绑定本次候选版本")
    check_document(task, rd, review, original, expected)
    require(milestone_real(milestone, rd), "模拟环境或单纯请求结果不能证明实际部署或业务验收。"
            "部署通过须明确记录已部署的事实，例如「已部署 v1」。"
            "业务验收通过须在 actual 分别记录本轮各用例、适用端的实际业务字段，部署记录不能替代")
    at = timestamp(milestone["at"])
    candidate = ((latest(rd["reviews"], "fix") or rd.get("correction")) if rd.get("batch")
                 else rd.get("implementation") or rd.get("summary") or latest(rd["reviews"], "develop"))
    require(candidate and candidate["report"] == rd["candidate"]
            and timestamp(candidate["recordedAt"]) <= at <= datetime.now(timezone.utc)
            and ("recordedAt" not in review or at <= timestamp(review["recordedAt"]))
            and ("fixedAt" not in rd["candidate"] or timestamp(rd["candidate"]["fixedAt"]) <= at),
            "部署或业务验收时间早于当前候选、晚于收讫或在未来")


def observation_proof(task, rd, review, obs, original):
    """The reader and the writer compare the exact same specimen and business values."""
    row = check_document(task, rd, review, original, observation_document(task, rd, review, obs))
    at = timestamp(obs["at"])
    started = next((h["at"] for h in reversed(row["history"]) if h["action"] in ("open", "proxy", "retry")), None)
    require(started and timestamp(started) <= at <= datetime.now(timezone.utc)
            and at.timestamp() * 1000 >= row.get("createdAtMs", 0)
            and ("recordedAt" not in review or at <= timestamp(review["recordedAt"]))
            and ("fixedAt" not in rd["candidate"] or timestamp(rd["candidate"]["fixedAt"]) <= at),
            "实测时间不在本次派单执行期间，不能使用修复前或未来的证据")
    return observed_result(rd, review["stage"], obs)


def observed_result(rd, stage, obs):
    case = life["get"](rd["cases"]["cases"], obs["case"])
    if "exploration" in obs:
        text_fields(obs, "exploration")
    if "exploratory" in obs:
        require(obs["exploratory"] is True and obs.get("exploration") and obs["mode"] == "actual"
                and obs["verdict"] in ("pass", "fail"), "表外探索须说明原条款内的风险并实际执行")
    require((obs.get("exploratory") or obs["expected"] == case["expected"])
            and obs.get("rule", case["rule"]) == case["rule"],
            "未按获准用例执行，请核对原条款和业务预期")
    if obs["mode"] == "actual" and obs["verdict"] in ("pass", "fail"):
        if stage == "integration":
            text_fields(obs, "request", "response", "write", "readback", "feedback")
        return assertions["check_assertion"](obs, obs["verdict"])
    require(obs["verdict"] != "pass", "模拟不能替代真实执行")
    return None


def pending_retests(task, rd):
    delivery = rd.get("delivery", {}).get("test")
    return [bug for bug in task.get("bugs", []) if bug["status"] == "recheck"
            or (delivery and bug.get("verification") == delivery)]


def released_bugs(task, rd):
    """Replay the findings and repairs since the preceding delivery, even after a recurrence."""
    number = rd["round"]
    previous = next((r["round"] for r in reversed(task["rounds"][:number - 1]) if r.get("delivery")), 0)
    for bug in task.get("bugs", []):
        if bug["round"] <= number:
            yield bug
            continue
        findings = [f for f in bug["findings"] if task["dispatches"][f["request"]]["round"] <= number]
        if not findings:
            continue
        last = task["dispatches"][findings[-1]["request"]]["round"]
        if last <= previous:
            continue
        # Reopening replaces the per-bug closure. Its original batch and signed test
        # remain independent records, including a failed batch retested alongside a later fix.
        batch = next((b for b in reversed(task["batches"]) if b["round"] == last and bug["id"] in b["bugs"]), None)
        test = latest(rd["reviews"], "test")
        require(batch and test and test["request"] == rd["delivery"]["test"]
                and (batch["status"] == "failed" or (batch["status"] == "verified"
                     and batch["verification"] == test["request"])), "历史缺陷缺少对应修复批次或逐项复测")
        yield dict(bug, findings=findings, round=last, status="closed", verification=test["request"],
                   verifiedAt=retest_at(test["report"], bug), verificationReceivedAt=test["recordedAt"])


def original_findings(task, rd, bug):
    """A later code review of the same open bug must not erase a concrete failing test."""
    prior = 0
    for previous in task["rounds"][:rd["round"] - 1]:
        if previous.get("delivery"):
            test = latest(previous["reviews"], "test")
            if bug["id"] in test["report"].get("retested", []):
                prior = previous["round"]
    found = False
    for origin in bug["findings"]:
        row = task["dispatches"][origin["request"]]
        if not prior < row["round"] <= rd["round"]:
            continue
        previous = task["rounds"][row["round"] - 1]
        record = next((r for r in previous["reviews"] if r["request"] == origin["request"]), None)
        require(record and record["stage"] == origin["stage"] and record["report"].get("bugs"),
                "跨轮缺陷缺少原始发现")
        found = True
        yield previous, origin, record
    require(found, "跨轮缺陷缺少原始发现")


def check_carry(task, rd, observations=None, stage="test"):
    """Carry unverified repairs across rounds without re-opening past deliveries."""
    if "cases" in rd and observations is None:
        checks(rd["cases"], rd)
    if observations is None and rd.get("delivery"):
        observations = latest(rd["reviews"], stage)["report"]["observations"]
    pending = pending_retests(task, rd)
    pending.extend(b for b in task.get("bugs", []) if b["status"] == "open"
                   and b["id"] in rd.get("priorDefects", {}).get("bugs", []))
    findings = ((bug, previous, record) for bug in pending
                for previous, _, record in original_findings(task, rd, bug))
    for bug, prev, record in findings:
        scope = bug["scope"]
        require(scope in rd["scope"] and (prev["integration"] == "single" or rd["integration"] == "required"),
                "跨轮待复验缺陷须保留受影响端和适用联调：" + bug["id"])
        # Historical reports may have omitted a second affected endpoint from
        # the bug list. The original observations remain authoritative.
        report = record["report"]
        reported = {b["scope"] for b in report["bugs"]}
        failures = [o for o in report.get("observations", []) if o["verdict"] == "fail"
                    and (o["scope"] == scope or o["scope"] not in reported)]
        affected = {(o["case"], o["scope"]) for o in failures}
        if not affected:
            affected = {pair for pair in applicable(prev) if pair[1] == scope}
        for cid, part in affected:
            case = life["get"](prev["cases"]["cases"], cid)
            require(part in rd["scope"] and case["rule"] in rd["acceptance"]
                    and part in rd.get("acceptanceScope", {}).get(case["rule"], rd["scope"]),
                    "跨轮待复验缺陷缺少受影响的验收条件：" + case["rule"])
            if "cases" in rd:
                current = life["find"](rd["cases"]["cases"], cid)
                require(current and all(current[k] == case[k] for k in ("rule", "precondition", "steps", "expected")),
                        "跨轮待复验缺陷缺少原用例、条件、步骤或预期：" + cid)
        if observations is not None:
            for original in failures:
                if (stage == "integration" and record["stage"] == "test"
                        and (original["case"], original["scope"]) not in integration_pairs(rd, applicable(rd))):
                    continue  # A local-only test failure is still mandatory in independent retesting.
                labels = [b["id"] for b in report["bugs"] if b["scope"] == original["scope"]]
                missing = [original["scope"], original["case"]] + (labels if len(labels) == 1 else [])
                require(any(o["mode"] == "actual" and o["verdict"] == "pass"
                            and o.get("exploratory") == original.get("exploratory")
                            and all(o[k] == original[k] for k in ("case", "scope", "input", "expected"))
                            and ("assertion" not in original or digest(o["assertion"]["expected"])
                                 == digest(original["assertion"]["expected"])) for o in observations),
                        "缺少原失败场景对应的实际输入和业务预期复测：" + " / ".join(missing))

    if rd.get("linkedOperations") and observations is not None:
        check_operations(rd, stage, observations)


def check_operations(rd, stage, rows):
    """Link one cross-end operation per run. A tester must obtain fresh observations."""
    parts = {}
    for case, part in applicable(rd):
        parts.setdefault(case, set()).add(part)
    integrated = set()
    if stage == "test":
        previous = latest(rd["reviews"], "integration")
        require(previous, "独立实测前缺少本轮联调")
        integrated = {o.get("operation") for r in rd["reviews"] if r["stage"] == "integration"
                      for o in r["report"].get("observations", []) if isinstance(o.get("operation"), str)}
    runs = {}
    for obs in rows:
        case = obs["case"]
        if len(parts[case]) < 2:
            continue
        operation = obs.get("operation")
        require(isinstance(operation, str) and operation.strip() and operation == operation.strip(),
                "跨端用例须提供可追溯的业务操作标识 operation：" + case)
        if stage == "test":
            require(operation not in integrated, "独立实测不能复用联调的业务操作：" + case)
        payload = (obs["input"], obs["request"] if stage == "integration" else None, obs.get("exploratory"))
        original, scopes = runs.setdefault((case, operation), (payload, set()))
        require(payload == original, "同一业务操作的输入或实际请求不一致：" + case)
        scopes.add(obs["scope"])
    for (case, _), (_, scopes) in runs.items():
        require(scopes == parts[case], "各端须证明同一次业务操作，核对操作标识、业务输入和实际请求：" + case)


def historical_result(task, rd):
    """Offline display may downgrade a legacy claim, never authenticate it."""
    try:
        checks(rd["cases"], rd)
        business_checks(rd)
        allowed = applicable(rd)
        for stage in (("integration", "test") if rd["integration"] == "required" else ("test",)):
            report = latest(rd["reviews"], stage)["report"]
            rows = report["observations"]
            required = integration_pairs(rd, allowed) if stage == "integration" else allowed
            covered = {(o["case"], o["scope"]) for o in rows if not o.get("exploratory")}
            if not required or not assessment(report) or not required <= covered:
                return False
            if not all((o["case"], o["scope"]) in allowed for o in rows):
                return False
            if not all(historical_source(o) and o["verdict"] == "pass" and o["environment"] == rd["environment"]
                       and observed_result(rd, stage, o) for o in rows):
                return False
            if stage == "test":
                check_exploration(rd, report)
                risk_closure(task, rd, latest(rd["reviews"], stage))
            check_carry(task, rd, rows, stage)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        return False
    return True


def original_record(project, row):
    evidence(project, row)
    path = life["common"]["source_tools"]()[0]["local_path"](project.resolve(), row["source"])
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == row["sha256"], "实测原件读取时已变化")
    try:
        return life["common"]["parse_json"](raw.decode("utf-8-sig"))
    except ValueError as exc:
        raise ValueError("实测原件须为本次候选对应的 JSON 记录：" + row["source"]) from exc


def observations_from_files(project, stage, report):
    if not isinstance(report, dict) or "observationFiles" not in report:
        return report
    require(stage in ("integration", "test") and "observations" not in report, "实测回执只能选原件索引或完整观察")
    rows, seen = [], set()
    for ref in life["common"]["object_list"](report, "observationFiles"):
        fields(ref, ("source", "sha256"), ())
        text_fields(ref, "source", "sha256")
        require(ref["sha256"] not in seen, "重复的观察原件")
        seen.add(ref["sha256"])
        raw = original_record(project, ref)
        obs = raw.get("observation") if isinstance(raw, dict) else None
        require(isinstance(obs, dict) and not {"source", "sha256"}.intersection(obs), "请核对观察原件与索引")
        rows.append({**obs, **ref})
    require(rows, "缺少观察原件")
    result = dict(report, observations=rows)
    del result["observationFiles"]
    return result


def pending_note(basis):
    """Catch affirmative omissions locally. A disclaimer cannot excuse the next clause."""
    for clause in re.split(r"[，。；！？,;!?\n]|\.(?=\s|$)|但是?|不过|然而|而|\bbut\b", basis, flags=re.I):
        if re.search(r"范围(?:以|之)?外|不在(?:本次|本轮|核验|授权)*范围|out[ -]of[ -]scope", clause, re.I):
            continue
        for mark in re.finditer(r"待(?:验|实测|核验|下游|联调|复核)|未(?:实测|验证|核实|覆盖|测试)|留待|尚需验证|"
                                r"\b(?:untested|unverified|pending verification|not (?:tested|verified))\b", clause, re.I):
            if not re.search(r"(?:无|没有(?:发现)?|不存在|未发现|未见)(?:任何|其他|新增|剩余|缺证|风险|"
                             r"待验|待验证|未覆盖|未验证|[、或及和与\s])*$|"
                             r"\bno\s+(?:other\s+)?$", clause[:mark.start()], re.I):
                return True
    return False


def review_risks(rd, report, project=None):
    passed = assessment(report)
    if passed and rd.get("proofVersion") == 2:
        require("risks" in report, "前后审须明确列出待验证 risks，无待验风险填空数组")
        require(report.get("untested", []) == [] and not pending_note(report["basis"]),
                "不能用 basis 或未测项代替 risks，已复现的缺陷须判 fail")
    for probe in life["common"]["object_list"](report, "probes"):
        fields(probe, ("source", "sha256", "verdict"), ())
        require(probe["verdict"] in ("pass", "fail") and (not passed or probe["verdict"] == "pass"),
                "复核探针已复现问题，须判 fail")
        if project is not None:
            evidence(project, probe)
    risks = {}
    for risk in life["common"]["object_list"](report, "risks"):
        keys = ("id", "case", "scope", "requires", "reason", "input", "expected")
        fields(risk, keys, ())
        text_fields(risk, *keys)
        identifier(risk["id"])
        require(risk["id"] not in risks and (risk["case"], risk["scope"]) in applicable(rd)
                and risk["requires"] in ("integration", "downstream")
                and (risk["requires"] != "integration" or rd["integration"] == "required"),
                "待验风险须唯一、在授权用例及端内且确需联调或下游环境")
        assertions["stated"](risk["expected"])
        risks[risk["id"]] = risk
    return risks


def pending_risks(rd):
    # A repair or an empty post-review must not silently withdraw a previous obligation.
    risks = {}
    for record in rd["reviews"]:
        if record["stage"] in ("pre", "post"):
            for key, risk in review_risks(rd, record["report"]).items():
                require(risks.setdefault(key, risk) == risk, "待验风险标识已指向不同内容")
    return risks


def blind_envelope(row, report):
    return dict(life["envelope"](row, report), phase="blind")


def verify_blind(flow, task, rd, row, blind):
    report = blind["report"]
    fields(report, ("observationFiles",), ())
    envelope = blind_envelope(row, report)
    receipt = flow.host["require_receipt"](flow.project, row["executor"], life["canonical"](envelope),
                                           parent=row["dispatcher"], previous=blind.get("receipt"), role=row["role"],
                                           history=True, issued_at=life["request_issued_at"](row))
    require(receipt["thread"] == row["executor"] and receipt["parent"] == row["dispatcher"]
            and receipt == blind.get("receipt", receipt), "盲探与当前独验会话不符")
    observations = observations_from_files(flow.project, "test", report)["observations"]
    review = dict(envelope, recordedAt=blind["recordedAt"])
    for obs in observations:
        require((obs.get("case"), obs.get("scope")) in applicable(rd) and obs.get("environment") == rd["environment"]
                and obs.get("mode") == "actual" and obs.get("verdict") == "pass" and obs.get("exploration")
                and obs.get("exploratory") is True
                and not {"riskId", "unlock"}.intersection(obs), "盲探须先提交独立实测原件，复现失败请直接交失败回执")
        observation_proof(task, rd, review, obs, original_record(flow.project, obs))
    return receipt


def unlock_key(row, risks):
    return digest([row["version"], row["executor"], row["blind"], risks])


def accept_blind(flow, task, rd, row, args):
    require(not flow.preview and row and row["stage"] == "test" and row["state"] == "running"
            and not row.get("stale") and args.data is None and args.by == "main"
            and (not args.thread or args.thread == row["executor"]), "盲探仅可核收本次独验会话的原始答复")
    risks = pending_risks(rd)
    require(risks, "本单没有待下发的风险")
    if "blind" not in row:
        result = child(flow, row, row["executor"], history=True, check="require_terminal")
        require(result["status"] == "completed" and not result.get("unresolvedStart"), "盲探未完成")
        answers = [flow.host["_answer_payload"](text) for text in result["answers"]]
        require(len(answers) == 1 and isinstance(answers[0], dict)
                and answers[0] == blind_envelope(row, answers[0].get("report")), "请先提交唯一独立盲探原件")
        blind = dict(report=answers[0]["report"], recordedAt=datetime.now(timezone.utc).isoformat())
        blind["receipt"] = verify_blind(flow, task, rd, row, blind)
        row["blind"] = blind
        row["history"].append(dict(action="blind", at=blind["recordedAt"], main=flow.host["main_thread"](flow.project)))
    else:
        verify_blind(flow, task, rd, row, row["blind"])
    return dict(effect="verify-risks", request=row, targets=[row["executor"]], risks=list(risks.values()),
                unlock=unlock_key(row, risks), template=life["envelope"](row, {}))


def risk_closure(task, rd, review, flow=None):
    report = review["report"]
    if not assessment(report):
        return
    row = task["dispatches"][review["request"]]
    risks = pending_risks(rd)
    closures = [obs for obs in report["observations"] if "riskId" in obs or "unlock" in obs]
    if not risks:
        require(not closures and not row.get("blind"), "未登记的风险关闭记录")
        return
    blind = row.get("blind")
    require(blind and blind["receipt"]["thread"] == row["executor"] and blind["receipt"]["parent"] == row["dispatcher"]
            and [h["at"] for h in row["history"] if h["action"] == "blind"] == [blind["recordedAt"]],
            "待验风险必须先核收独立盲探原件，再解锁逐项实测")
    if row.get("receipt"):
        require(blind["receipt"]["turn"] != row["receipt"]["turn"], "盲探和关闭证据须分两次提交")
    if flow is not None:
        verify_blind(flow, task, rd, row, blind)
    refs = {(r["source"], r["sha256"]) for r in blind["report"]["observationFiles"]}
    originals = [o for o in report["observations"] if (o["source"], o["sha256"]) in refs]
    require(refs and len(refs) == len(originals) and refs == {(o["source"], o["sha256"]) for o in originals}
            and all(o.get("exploration") and o.get("exploratory") is True and not o.get("riskId")
            and timestamp(o["at"]) <= timestamp(blind["recordedAt"]) for o in originals),
            "最终验收须包含已核收的完整盲探原件")
    require(len(closures) == len(risks) and {o.get("riskId") for o in closures} == risks.keys()
            and len({o["source"] for o in closures}) == len(closures), "待验风险未逐项关闭或证据重复")
    for obs in closures:
        risk = risks[obs["riskId"]]
        require(obs.get("unlock") == unlock_key(row, risks) and timestamp(obs["at"]) > timestamp(blind["recordedAt"])
                and obs["mode"] == "actual" and obs["verdict"] == "pass" and obs.get("readback")
                and all(obs[k] == risk[k] for k in ("case", "scope", "input", "expected")),
                "须用解锁后的真实操作与业务回读逐项关闭风险：" + risk["id"])


def check_exploration(rd, report):
    if rd.get("exploration"):
        require(any(o.get("exploration") and o["mode"] == "actual" for o in report["observations"]),
                "请在实际观察原件的 exploration 说明从原话推演并验证的风险")
        require("untested" in report, "请单列范围外未测项 untested，没有时填空数组")
        life["string_list"](report["untested"])
        if "regression" in report:
            text_fields(report, "regression")


def real_checks(project, report, rd, stage, task, review, mapping=None, *, flow=None):
    business_checks(rd)
    observations = life["common"]["object_list"](report, "observations")
    allowed = applicable(rd, mapping)
    required = integration_pairs(rd, allowed) if stage == "integration" else allowed
    seen = set()
    for row in observations:
        text_fields(row, "case", "scope", "environment", "input", "expected", "actual", "verdict", "at", "mode")
        require(row["verdict"] in ("pass", "fail", "untested") and row["mode"] in ("actual", "mock"),
                "实测、模拟、未测须分别记录")
        key = (row["case"], row["scope"])
        require(row["environment"] == rd["environment"] and key in allowed,
                "验证环境、用例或适用端与本轮授权不符")
        if row["verdict"] == "pass":
            require(row["mode"] == "actual", "模拟不能替代真实执行")
            if not row.get("exploratory"):
                seen.add(key)
        observation_proof(task, rd, review, row, original_record(project, row))
    milestones = life["common"]["object_list"](report, "milestones")
    labels = set()
    for row in milestones:
        milestone_proof(task, rd, review, row, original_record(project, row))
        require(row["kind"] not in labels, "部署和业务验收需按本次事实分别登记")
        labels.add(row["kind"])
    if assessment(report):
        require(required and required <= seen
                and all(o["verdict"] == "pass" for o in observations), "未覆盖全部用例、端或仍有失败")
        check_carry(task, rd, observations, stage)
        if stage == "test":
            check_exploration(rd, report)
            risk_closure(task, rd, review, flow)
            require(all(b["status"] in ("closed", "recheck") for b in task.get("bugs", [])), "仍有未修复缺陷")
            defects = pending_retests(task, rd)
            pending = {b["id"] for b in defects}
            if pending or report.get("retested"):
                require({b["scope"] for b in defects} <= {part for _, part in seen}, "原缺陷的受影响端尚未实测")
                text_fields(report, "regression")
                require(pending and set(words(report.get("retested", []), "逐项复测")) == pending,
                        "缺少本轮及此前各批缺陷逐项复测")


def development_origin(task, rd, *, author=False):
    """A resumed repair keeps its author. A fresh submission of the same files keeps only their boundaries."""
    while "priorFix" in rd or (not author and "priorDefects" in rd):
        prior = rd.get("priorFix", rd.get("priorDefects"))
        require(1 <= prior["round"] < rd["round"], "请核对原候选轮次")
        previous = task["rounds"][prior["round"] - 1]
        require(previous["round"] == prior["round"] and previous.get("files") == rd.get("files"),
                "跨轮候选与原批准文件不符")
        rd = previous
    return rd


def code_files(project, report, rd, *, newer_files=None, part=None, historical=False):
    text_fields(report, "candidate", "before", "after", "methods", "interface", "data", "choices")
    files = life["common"]["object_list"](report, "files")
    require(files and (not rd.get("files") or all(f["source"] in rd["files"] for f in files)),
            "改动必须有可回读的文件且在本轮批准范围内")
    require(len({f["source"] for f in files}) == len(files), "同一改动文件重复")
    if part:
        assignment = life["get"](rd["split"]["parts"], part)
        require(sorted(f["source"] for f in files) == assignment["files"],
                "分端交稿必须逐项列出本端文件，不能遗漏或越界")
    elif "split" in rd and not historical:
        # A repair or later delivery can change a digest, never the split file boundaries.
        split_paths(project, rd)
    for f in files:
        if historical:
            # The host answer proves the old claim, never the current contents of this path.
            require(historical_source(f), "历史交稿缺少原始文件摘要")
            life["project_source_name"](project, f["source"])
            continue
        # The original candidate and review chain still bind the archived digest.
        # Only the on-disk check follows a verified later delivery of this path.
        if newer_files and f["source"] in newer_files:
            require(historical_source(f), "历史候选缺少原始文件摘要")
            evidence(project, {"source": f["source"], "sha256": newer_files[f["source"]]})
        else:
            evidence(project, f)
    return {f["source"]: f["sha256"] for f in files}


def execution_checks(flow, task, rd, review):
    item = life["owner"](flow.model, task)
    require(item["id"] == rd["object"] and 1 <= rd["revision"] <= len(item.get("drafts", [])),
            "实测缺少对应的需求目标修订")
    target = item["drafts"][rd["revision"] - 1]
    mapping = life["acceptance_scopes"](target)
    require(life["target_version"](item, target) == rd["target"] and rd.get("acceptanceScope", mapping) == mapping,
            "实测目标或适用端与原稿不符")
    real_checks(flow.project, review["report"], rd, review["stage"], task, review, mapping, flow=flow)


def check_report(flow, row, report, rd, task):
    project = flow.project
    stage = row["stage"]
    require(isinstance(report, dict), "请提供完整的结构化原始结论")
    if stage in life["PRODUCT"]:
        goal = stage == "requirements" and "intent" in task
        fields(report, ["state", "logic"], (["goal"] if goal else []) + (["uiDelta"] if stage == "requirements" else []))
        if "uiDelta" in report:
            item = life["owner"](flow.model, task)
            life["ui_review"](flow.model, item, life["current"](item), report, flow=flow)
        if goal:
            target = life["current"](life["owner"](flow.model, task))
            life["intents"]()["check_goal"](flow.model, report, target, task["intent"], submitting=True)
        life["dual"](report)
    elif stage in life["SOLUTION"]:
        life["solutions"]()["check_report"](stage, report)
        if stage == "architecture":
            life["solutions"]()["check_source"](project, task, report, row["round"])
    elif stage in ("pm", "ui", "plan", "design"):
        text_fields(report, "version", "detail")
        evidence(project, report)
        if stage == "plan":
            life["string_list"](report.get("blockers", []))
        elif stage == "design":
            checks(report, rd)
    elif stage in ("develop", "fix"):
        # A resumed repair can have an older code baseline than the round approving this request.
        approved = request_round(task, row)
        if approved.get("tdd"):
            require(report.get("tdd") == dispatched_tdd(approved, row),
                    "TDD 回执缺少本单清单或与已确认清单不符，请核对派单原件")
        if stage == "develop" and not row.get("stale") and "git" in rd.get("split", {}):
            text_fields(report, "candidate")
            project = check_assignment(flow, task, rd, row, candidate=report["candidate"])
        fingerprint = code_files(project, report, development_origin(task, rd), part=row.get("part"),
                                 historical=stage == "develop" and row.get("stale"))
        if stage == "develop" and "priorDefects" in rd:
            original = task["rounds"][rd["priorDefects"]["round"] - 1]["candidate"]
            require(report["candidate"] == original["candidate"] and report["files"] == original["files"],
                    "规则补正后须先对原候选独立复审，缺陷交修复工程师")
        if stage == "fix":
            text_fields(report, "rootCause", "fixedAt")
            fixed = event_time(row, report["fixedAt"], "修复")
            batch = task["batches"][-1]
            require(fixed >= timestamp(batch["startedAt"]) and all(
                    fixed >= timestamp(life["get"](task["bugs"], key)["findings"][-1]["at"])
                    for key in row["batch"]["bugs"]), "修复时间早于发现或批次启动")
            old = {f["source"]: f["sha256"] for f in rd["candidate"]["files"]}
            require(old.keys() <= fingerprint.keys() and fingerprint != old,
                    "修复未改变当前实现或遗漏原文件，请查明无进展原因")
            check_repair_scope(task, rd, row["batch"], old, fingerprint)
            check_git_candidate(project, task, rd, repair=report["candidate"])
            if "previous" in row:
                prior = task["dispatches"][row["previous"]]
                require(row["progress"] == digest(row["progressSource"]), "接手进展原件与原单不符")
                fix_progress(flow, task, prior, row["progressSource"], submitted=fingerprint)
    else:
        passed = assessment(report)
        if stage in ("pre", "post"):
            known = pending_risks(rd)
            for key, risk in review_risks(rd, report, project).items():
                require(known.get(key, risk) == risk, "待验风险标识重复或内容改变")
        if stage in ("integration", "test"):
            execution_checks(flow, task, rd, life["envelope"](row, report))
        bugs = life["common"]["object_list"](report, "bugs")
        require(not bugs or (not passed and report.get("kind") == "code" and stage in life["CHECKS"]),
                "缺陷尚未清除，不能判通过")
        for bug in bugs:
            text_fields(bug, "id", "title", "foundAt", "scope")
            identifier(bug["id"])
            finding_time(row, report, bug)
            if "owner" in bug:
                life["string"](bug["owner"])
            require(bug["scope"] in rd["scope"], "缺陷范围不在本次授权内")
            evidence(project, bug)
        if not passed:
            require(report["issues"] and report.get("kind") in ("code", "rule", "environment", "revision"),
                    "未过项请写问题与分类")
            require(report["kind"] != "code" or bugs, "代码缺陷需要定位、发现时间和范围")
            if report["kind"] == "code" and stage in ("integration", "test"):
                affected = {o["scope"] for o in report["observations"]
                            if o["mode"] == "actual" and o["verdict"] == "fail"}
                require(affected and affected == {bug["scope"] for bug in bugs},
                        "代码缺陷须逐端对应本次实测失败，不能漏报或改用其他端")
                require(len({bug["id"] for bug in bugs}) == len(bugs), "不同受影响端请分别登记缺陷标识")


def development_key(task, rd, part=None):
    basis = [scope_key(task, rd), rd["plan"], rd["cases"], rd["generation"]]
    if "planningIntent" in rd:
        basis.append(rd["intent"])
    if rd.get("dependencies"):
        basis.append(rd.get("dependencyProof"))
    key = digest(basis)
    return digest([key, rd["split"], part]) if part else key


@lru_cache(maxsize=1)
def worktrees():
    return run_path(str(HERE / "worktrees.py"))


def split_plan(rd, data):
    """Keep a single write owner per file. Git slices may serve the same endpoints."""
    from graphlib import TopologicalSorter, CycleError
    fields(data, ["parts", "lead"], ["git"])
    parts = life["common"]["object_list"](data, "parts")
    require(len(parts) >= 2, "并行开发至少需要两份独立分工")
    require("steps" not in rd and ("cases" in life["planning_stages"](rd)
            or "git" in data and rd.get("useCriteria") and rd["integration"] == "required"),
            "多人开发须另开轮次，独立提交方案并审核用例或核对跨端独审依据")
    plan = {"lead": data["lead"]}
    folders = set()
    branches = set()
    if "git" in data:
        spec = plan["git"] = data["git"]
        fields(spec, ["branch", "base"], [])
        text_fields(spec, "branch", "base")
        worktrees()["commit"](spec["base"])
        branches.add(spec["branch"])
    for part in parts:
        fields(part, ["id", "scope", "files"], ["worktree", "branch", "after"] if "git" in data else [])
        identifier(part["id"])
        if "git" in data:
            text_fields(part, "worktree", "branch")
            require(part["branch"] not in branches and Path(part["worktree"]) not in folders,
                    "不同分工不能共用分支或 worktree")
            branches.add(part["branch"])
            folders.add(Path(part["worktree"]))
            if "after" in part:
                words(part["after"], "前置分工")
    graph = {p["id"]: p.get("after", []) for p in parts}
    require(len(graph) == len(parts), "分工标识不能重复")
    require(all(set(deps) <= graph.keys() for deps in graph.values()), "前置分工不存在")
    try:
        TopologicalSorter(graph).prepare()
    except CycleError:
        raise ValueError("分工不能循环依赖") from None
    life["get"](parts, data["lead"])
    for key in ("scope", "files"):
        assigned = [v for p in parts for v in words(p[key], key)]
        if key == "scope" and "git" in data:
            assigned = set(assigned)
        require(sorted(assigned) == sorted(words(rd.get(key, []), key)),
                "分工须完整覆盖授权，每个文件只能由一人写入")
    plan["parts"] = [{**p, "scope": sorted(p["scope"]), "files": sorted(p["files"]),
                      **({"after": sorted(p["after"])} if "after" in p else {})}
                     for p in sorted(parts, key=lambda p: p["id"])]
    return plan


def check_assignment(flow, task, rd, row, *, candidate=None):
    split = rd["split"]
    part = life["get"](split["parts"], row["part"])
    rows = split_requests(task, rd)
    previous = []
    for key in part.get("after", []):
        prior = rows.get(key)
        require(prior and prior["state"] == "done", "前置分工尚未交稿：" + key)
        report = part_report(task, rd, prior, flow)
        previous.append(report["candidate"])
        for file in report["files"]:
            evidence(flow.project, file)
    return worktrees()["check_writer"](flow.project, split, part, candidate=candidate,
                                       retry=candidate is None and "previous" in row, prerequisites=previous)


def split_paths(project, rd):
    """Distinct spelling must not turn aliases of one file into two write boundaries."""
    reader = life["common"]["source_tools"]()[0]
    seen = set()
    for name in rd["files"]:
        path, stat = reader["checked_path"](project, name)
        require(path.relative_to(project).as_posix() == name and not any(c in name for c in "%?#")
                and life["common"]["reference_href"](name), "分端文件须使用项目内可核对的相对路径")
        identity = (stat.st_dev, stat.st_ino) if stat else name.casefold()
        require(identity not in seen and (not stat or path.is_file()), "分端文件重复、指向同一文件或不是文件")
        seen.add(identity)


def development_open(task, rd, data, row):
    require("implementation" not in rd, "负责人已交稿，不能重复派开发单")
    if data is None or data == {}:
        require("split" not in rd or row, "本轮已分端，请指定 part，不能改为单人")
        return row.get("part") if row else None
    fields(data, ["part"], ["parts", "lead", "git"])
    if set(data) != {"part"}:
        plan = split_plan(rd, {k: v for k, v in data.items() if k != "part"})
        if "split" not in rd:
            require(not any(r["stage"] == "develop" and r["round"] == rd["round"]
                            for r in task["dispatches"].values()), "本轮已按单人开发派单，不能改分端")
            require("priorDefects" not in rd, "补正规则后须沿用原候选复审，不得重做分端开发")
            rd["split"] = plan
        require(plan == rd["split"], "本轮分工及汇总人已固定")
    require("split" in rd and (not row or row.get("part") == data["part"]), "请核对原单及完整分工")
    life["get"](rd["split"]["parts"], data["part"])
    return data["part"]


def split_requests(task, rd):
    """Only the effective writer of this plan generation can contribute a part."""
    rows = {}
    for row in task.get("dispatches", {}).values():
        if (row["stage"] == "develop" and row["round"] == rd["round"] and "next" not in row
                and row["version"] == development_key(task, rd, row.get("part"))):
            require(row["part"] not in rows, "同一分端有多张生效单，请查原单")
            rows[row["part"]] = row
    return rows


def part_report(task, rd, row, flow):
    record = next((r for r in rd["reviews"] if r["request"] == row["id"]), None)
    require(record and not row.get("stale") and not row.get("held"), "分端交稿缺失或已失效")
    if flow:
        flow.verify(record, development_key(task, rd, row["part"]), "develop", task)
        if "previous" in row or "replaces" in row:
            verify_handoff(flow, task, row)
    return record["report"]


def next_merge(flow, task, rd, rows):
    """Rebuild the next merge from signed receipts and current Git history."""
    repo, split = worktrees(), rd["split"]
    head = repo["integration"](flow.project, split)
    for writer in rows:
        if writer["state"] != "done" or writer.get("stale") or writer.get("held"):
            continue
        report = part_report(task, rd, writer, flow)
        tip = report["candidate"]
        if not repo["ancestor"](flow.project, tip, head):
            return {"lead": split["lead"], "branch": split["git"]["branch"], "commit": tip}
        for file in report["files"]:
            evidence(flow.project, file)


def split_delivery(task, rd, flow=None, *, project=None):
    rows = split_requests(task, rd)
    if set(rows) != {p["id"] for p in rd["split"]["parts"]} or any(r["state"] != "done" or r.get("stale") or r.get("held") for r in rows.values()):
        return None
    lead = rows[rd["split"]["lead"]]
    require(len({r["executor"] for r in rows.values()}) == len(rows), "各项须由独立执行者交稿")
    parts, reports = [], {}
    for part in rd["split"]["parts"]:
        key = part["id"]
        row = rows[key]
        report = reports[key] = part_report(task, rd, row, flow)
        require(sorted(f["source"] for f in report["files"]) == part["files"], "分端文件与分工不符")
        parts.append({"id": key, "scope": part["scope"], "request": row["id"], "version": row["version"],
                      "receiptSha256": row["receipt"]["sha256"], "candidate": report["candidate"],
                      "interface": report["interface"], "files": report["files"]})
    # A slash cannot occur in a dispatch ID. The lead's second original cannot
    # conflict with its own implementation receipt or a later review request.
    original = {"request": lead["id"] + "/summary", "summary": {
        "task": task["id"], "round": rd["round"], "lead": lead["part"], "parts": parts}}
    if "git" in rd["split"]:
        # Replays authenticate the saved merge through the original lead receipt, even after cleanup.
        tip = (worktrees()["integrated"](project, rd["split"], parts) if project is not None else
               rd["summary"]["original"]["summary"]["commit"])
        original["summary"]["commit"] = tip
    candidate = {k: "\n".join(f"{p} · {r[k]}" for p, r in reports.items())
                 for k in ("before", "after", "methods", "interface", "data", "choices")}
    candidate.update(candidate=digest(original), files=[f for p in parts for f in p["files"]])
    return lead, original, candidate


def verify_summary(flow, task, rd, *, incoming=None):
    delivery = split_delivery(task, rd, flow, project=flow.project if incoming else None)
    require(delivery, "各项原件未收齐或已失效，不能汇总请审")
    lead, original, candidate = delivery
    saved = rd.get("summary")
    if incoming:
        require(incoming.request == lead["id"] and digest(incoming.data) == digest(original),
                "请用指定汇总人的有效单号，逐项核对双方版本、原件与接口")
        code_files(flow.project, candidate, rd)
    else:
        require(saved and saved["request"] == lead["id"] and saved["report"] == candidate
                and saved["original"] == original, "分端汇总与原始交稿不符")
    receipt = flow.host["require_receipt"](flow.project, lead["executor"], life["canonical"](original),
                                           parent=lead["dispatcher"], role=lead["role"], history=True,
                                           previous=saved["receipt"] if saved else None)
    require(receipt["thread"] == lead["executor"] and receipt["parent"] == lead["dispatcher"],
            "汇总原件来自不同执行者")
    if incoming:
        rd["summary"] = {"request": lead["id"], "receipt": receipt, "original": original,
                         "recordedAt": datetime.now(timezone.utc).isoformat(), "report": candidate}
    return candidate


def dependency_proof(model, rd):
    proof = {}
    for key in rd["dependencies"]:
        task = life["get"](model["tasks"], key)
        latest_round = life["delivered"](task)
        require(latest_round and latest_round.get("delivery") and not task.get("deferred"),
                "前置任务尚未交付：" + key)
        proof[key] = latest_round["delivery"]["sha256"]
    return proof


def verify_dependencies(model, rd):
    require(rd.get("dependencyProof", {}) == dependency_proof(model, rd),
            "前置交付已变化或缺少原版本，请按新轮次重新核验")


def submit(flow, task, args):
    """The main thread can own implementation, never a specialist verdict."""
    rd = life["delivered"](task)
    require(rd and rd["round"] == args.round and life["checked"](rd, "start") and life["checked"](rd, "cases"),
            "请先核准本轮实施步骤和验收依据")
    require("steps" in rd and rd.get("files") and "expectations" in rd and not rd.get("archive")
            and not rd.get("split") and not rd.get("delivery") and (args.bug or not rd.get("batch")),
            "负责人交稿须有已核准的单人实施步骤、文件范围和验收预期")
    require(not any(r["stage"] == "develop" and r["round"] == args.round
                    for r in task.get("dispatches", {}).values()), "本轮已委派开发，请核收原单")
    main = flow.host["main_thread"](flow.project)
    report = args.data
    files = code_files(flow.project, report, rd)
    require(files.keys() == set(rd["files"]), "请逐项交回本轮候选，不能遗漏已登记文件")
    evidence(flow.project, report.get("selfTest"))
    require(life["project_source_name"](flow.project, report["selfTest"]["source"]) not in
            {life["project_source_name"](flow.project, name) for name in files}, "请单独提供负责人自测原件")
    if args.bug:
        submit_correction(task, rd, main, args.bug, report)
    else:
        saved = rd.setdefault("implementation", dict(thread=main, version=development_key(task, rd),
                                                     recordedAt=datetime.now(timezone.utc).isoformat(), report=report))
        require(saved["thread"] == main and saved["report"] == report, "已有不同的负责人交稿，请核对原件并另开一轮")
        rd.setdefault("candidate", report)
        if not rd.get("queryExemption") and not rd["reviews"]:
            record_query_diff(flow, rd)
    # The transaction now has the writer's exact manifest. Only those pins can be
    # replaced. Recheck all authorizations and originals before persisting anything.
    flow.execution(task, args.round)
    life["solutions"]()["check_current"](life["owner"](flow.model, task), rd)
    checked_candidate(flow, task, rd)
    return dict(candidateKey=candidate_key(task, rd), verification=check_order(rd))


def submit_correction(task, rd, main, key, report):
    """A first, bounded correction belongs to the original writer and the signed failure."""
    require(rd.get("implementation", {}).get("thread") == main and rd.get("impact") in ("query", "local"),
            "仅原负责人可修复单端简单缺陷，其他情况请派修复工程师")
    if "correction" in rd:
        fix = rd["correction"]
        require(fix["batch"]["bugs"] == [key] and fix["report"] == report and rd["batch"] == fix["batch"],
                "本轮已修过，请按原缺陷派修复工程师")
        return
    bug = life["get"](task.get("bugs", []), key)
    require(not rd.get("batch") and life["failed_check"](rd) and bug["status"] == "open"
            and bug["round"] == rd["round"] and len(bug["findings"]) == 1
            and not any(r["state"] in ("pending", "running", "delivering") or
                        r["stage"] == "fix" and r["round"] == rd["round"] for r in task["dispatches"].values()),
            "仅可处理当前首次失败的单一缺陷，请先核对在途工作或另派修复工程师")
    failure = rd["reviews"][-1]
    batches = task.setdefault("batches", [])
    batch = dict(ownerFix=True, request=failure["request"], index=len(batches) + 1, round=rd["round"],
                 bugs=[key], scope=[bug["scope"]], files=rd["files"], candidate=candidate_key(task, rd))
    text_fields(report, "rootCause", "fixedAt")
    batches.append(dict(batch, executor=main, status="recheck", rootCause=report["rootCause"], changes=report["after"],
                        startedAt=failure["recordedAt"], fixedAt=report["fixedAt"]))
    bug["status"] = "recheck"
    rd.update(correction=dict(thread=main, batch=batch, recordedAt=datetime.now(timezone.utc).isoformat(), report=report),
              batch=batch, candidate=report)


def candidate_key(task, rd):
    basis = [development_key(task, rd), rd["candidate"], rd.get("batch")]
    if "implementation" in rd:
        basis.append(rd["implementation"])
    if "queryExemption" in rd:
        basis.append(rd["queryExemption"])
    if rd.get("batch") and "correction" in rd:
        basis.append(rd["correction"])
    return digest(basis)


def original_implementation(flow, task, rd):
    if "split" in rd:
        return verify_summary(flow, task, rd)
    if "implementation" in rd:
        saved = rd["implementation"]
        require("steps" in rd and rd.get("files") and saved["version"] == development_key(task, rd)
                and {f["source"] for f in saved["report"]["files"]} == set(rd["files"])
                and not latest(rd["reviews"], "develop"), "负责人交稿与本轮开发依据不一致")
        flow.verify_implementation(saved)
        return saved["report"]
    return flow.verify(latest(rd["reviews"], "develop"), development_key(task, rd), "develop", task)


def verify_candidate_receipt(flow, task, rd):
    """Authenticate the exact implementation as recorded, including its original dependency digest."""
    require(rd.get("candidate"), "尚未交付本轮实现")
    stage = "fix" if rd.get("batch") else "develop"
    row = latest(rd["reviews"], stage)
    require(not row or not task["dispatches"][row["request"]].get("stale"),
            "该候选的原依据已失效，请按新轮次重新核验")
    if stage == "fix":
        verify_repairs(flow, task, rd)
    else:
        require(original_implementation(flow, task, rd) == rd["candidate"], "候选实现与原件不一致")


def verify_repairs(flow, task, rd):
    """Replay each signed change against the actual predecessor, without opening old code paths."""
    if "priorFix" in rd:
        before = repair_baseline(task, rd)
        verify_candidate_receipt(flow, task, before)
    else:
        original = original_implementation(flow, task, rd)
        before = {**rd, "candidate": original, "batch": None}
    origin = development_origin(task, rd)
    if "correction" in rd:
        fix = rd["correction"]
        batch = fix["batch"]
        report = fix["report"]
        require(type(batch["index"]) is int and 1 <= batch["index"] <= len(task["batches"]), "修复批次序号无效")
        index = next((i for i, r in enumerate(rd["reviews"]) if r["request"] == batch["request"]), None)
        require(index is not None, "负责人修复缺少首次失败原件")
        failure = verify_failure(flow, task, before, rd["reviews"][:index + 1], batch, timestamp(report["fixedAt"]))
        charged = task["batches"][batch["index"] - 1]
        require(batch.get("ownerFix") and charged["executor"] == fix["thread"] == rd["implementation"]["thread"]
                and all(charged[k] == v for k, v in batch.items()) and batch["candidate"] == candidate_key(task, before)
                and batch["round"] == rd["round"] and batch["files"] == rd["files"]
                and len(failure["report"]["bugs"]) == len(batch["bugs"]) == 1
                and timestamp(failure["recordedAt"]) <= timestamp(report["fixedAt"]) <= timestamp(fix["recordedAt"])
                and report["selfTest"] != before["candidate"]["selfTest"], "负责人修复与原失败、时间或自测不符")
        flow.verify_owner_failure(task, before, failure)
        flow.verify_implementation(fix)
        initial = {f["source"]: f["sha256"] for f in before["candidate"]["files"]}
        updated = {f["source"]: f["sha256"] for f in report["files"]}
        require(initial.keys() <= updated.keys() and updated != initial, "修复未改变当前实现或遗漏原文件")
        before = {**rd, "candidate": report, "batch": batch}
    files = code_files(flow.project, before["candidate"], origin, historical=True)
    for index, record in enumerate(rd["reviews"]):
        if record["stage"] != "fix":
            continue
        row = task["dispatches"][record["request"]]
        batch = row["batch"]
        require(type(batch["index"]) is int and 1 <= batch["index"] <= len(task["batches"]), "修复批次序号无效")
        charged = task["batches"][batch["index"] - 1]
        first = task["dispatches"][charged["request"]]
        require(all(charged[k] == v for k, v in batch.items())
                and charged.get("resumedBy", first["id"]) == row["id"] and charged["executor"] == row["executor"]
                and first["batch"] == batch and batch["round"] == before["round"]
                and batch["candidate"] == candidate_key(task, before), "修复批次与原候选或交稿不符")
        report = flow.verify(record, digest(batch), "fix", task)
        for writer in life["repair_chain"](task, row):
            verify_attempts(flow, task, writer, originals=False)
        updated = code_files(flow.project, report, origin, historical=True)
        require(files.keys() <= updated.keys() and files != updated, "修复未改变当前实现或遗漏原文件")
        check_repair_scope(task, before, batch, files, updated)
        if "previous" in row:
            prior = task["dispatches"][row["previous"]]
            fix_progress(flow, task, prior, row["progressSource"], submitted=updated, baseline=before)
        history = rd["reviews"][:index] if before["round"] == rd["round"] else before["reviews"]
        verify_repair_events(flow, task, before, history, first, row, charged, report)
        before = {**rd, "candidate": report, "batch": batch}
        files = updated
    require(before["round"] == rd["round"] and before["batch"] == rd["batch"]
            and before["candidate"] == rd["candidate"], "修复交稿与最终候选不符")


def verify_failure(flow, task, before, history, batch, start):
    require(history and history[-1]["stage"] in check_order(before), "修复批次缺少对应的原始发现")
    failure = history[-1]
    if "diagnosis" in batch:
        recovery_record(flow, task["dispatches"][failure["request"]], batch["diagnosis"])
    key = candidate_key(task, before)
    for stage in check_order(before):
        if stage == failure["stage"]:
            break
        prior = latest(history, stage)
        require(assessment(flow.verify(prior, key, stage, task)), "缺陷发现前的审核未通过")
        key = digest([key, prior])
    verdict = flow.verify(failure, key, failure["stage"], task)
    require(verdict.get("kind") == "code" and not assessment(verdict), "修复批次缺少代码缺陷")
    scopes = set()
    for key in batch["bugs"]:
        issue = life["get"](verdict["bugs"], key)
        bug = life["get"](task["bugs"], key)
        found = finding_time(task["dispatches"][failure["request"]], verdict, issue)
        require(found <= start and bug["foundAt"] == bug["findings"][0]["at"]
                and any(f["request"] == failure["request"] and f["at"] == issue["foundAt"]
                        for f in bug["findings"]), "缺陷发现时间与原件或修复启动顺序不符")
        require(issue["scope"] == bug["scope"] and issue["scope"] in before["scope"], "修复缺陷范围与原件不符")
        scopes.add(issue["scope"])
    require(scopes and sorted(scopes) == batch["scope"], "修复批次与缺陷对应端不符")
    return failure


def verify_repair_events(flow, task, before, history, first, row, charged, report):
    start = started_at(first)
    verify_failure(flow, task, before, history, row["batch"], start)
    # Older writers saved the time of recording creation, truncated to the second.
    created = next((timestamp(h["at"]) for h in first["history"] if h["action"] == "created"), None)
    logged = timestamp(charged["startedAt"])
    require(created and logged in (start, created.replace(microsecond=0)), "修复批次启动时间与原单不符")
    fixed = event_time(row, report["fixedAt"], "修复")
    require(fixed >= start and report["fixedAt"] == charged["fixedAt"], "修复时间与原件或启动顺序不符")


def verified_candidate(flow, task, rd):
    verify_candidate_receipt(flow, task, rd)
    verify_dependencies(flow.model, rd)


def check_git_candidate(project, task, rd, *, repair=None):
    origin = development_origin(task, rd, author=True)
    if "git" not in origin.get("split", {}):
        return
    repo = worktrees()
    head = repo["integration"](project, origin["split"])
    expected = rd["candidate"]["candidate"] if rd.get("batch") else origin["summary"]["original"]["summary"]["commit"]
    if repair is not None:
        require(head == repair and head != expected and repo["ancestor"](project, expected, head),
                "修复必须基于原候选，提交到集成分支并交回完整提交号")
    else:
        require(head == expected, "集成提交已变化，请核对原候选并重新审核")


def query_diff(flow, rd):
    return life["verification"]()["safe_query"](flow.project, rd, worktrees()["git"], life["common"]["source_tools"]()[0])


def record_query_diff(flow, rd):
    if rd.get("queryBase") and query_diff(flow, rd):
        rd["queryExemption"] = digest([rd["queryBase"], rd["candidate"]])


def checked_candidate(flow, task, rd, *, newer_files=None):
    verified_candidate(flow, task, rd)
    origin = development_origin(task, rd)
    if origin is not rd and "split" in origin:
        verify_candidate_receipt(flow, task, origin)
    if not rd.get("delivery"):
        check_git_candidate(flow.project, task, rd)
    code_files(flow.project, rd["candidate"], origin, newer_files=newer_files)
    if "queryExemption" in rd and not rd.get("batch") and newer_files is None:
        require(query_diff(flow, rd), "候选实际差异或调用方已变化，请重新核对代码前审")


def verify_carried_repairs(flow, task, rd):
    """Re-read the old receipts, without requiring obsolete source files to be current."""
    checked = {rd["round"]}
    for bug in pending_retests(task, rd):
        for previous, origin, finding in original_findings(task, rd, bug):
            issue = life["get"](flow.verify(finding, finding["version"], origin["stage"], task)["bugs"], bug["id"])
            require(issue["scope"] == bug["scope"] and issue["title"] == bug["title"]
                    and all(issue[k] == origin[k] for k in ("source", "sha256")), "跨轮缺陷与原始记录不符")
            if previous["round"] == rd["round"]:
                continue
            if life["uses_criteria"](previous):
                item = life["subject"](flow.model, previous["object"])
                target = item["drafts"][previous["revision"] - 1]
                if "confirmed" not in target:
                    review = life["impact_review"](flow.model, target, previous)
                    report = flow.verify(review, previous["target"], "requirements", item)
                    life["intents"]()["check_goal"](flow.model, report, target, previous["intent"], previous)
                else:
                    life["intents"]()["goal_for"](flow.model, target, previous["intent"], previous)
            else:
                design = latest(previous["reviews"], "design")
                version = digest([scope_key(task, previous), "design", previous["generation"]["design"]])
                require(flow.verify(design, version, "design", task) == previous["cases"], "跨轮原用例与设计稿不符")
        if bug["round"] == rd["round"]:
            continue
        batch = next((b for b in reversed(task.get("batches", []))
                      if b["round"] == bug["round"] and bug["id"] in b["bugs"]), None)
        require(batch, "跨轮缺陷缺少修复批次")
        if batch.get("ownerFix"):
            verify_repairs(flow, task, task["rounds"][batch["round"] - 1])
            continue
        request = batch.get("resumedBy", batch["request"])
        row = task["dispatches"].get(request)
        repair = row and next((r for r in task["rounds"][row["round"] - 1]["reviews"]
                               if r["request"] == request), None)
        require(row and repair and row.get("batch") and all(batch.get(k) == v for k, v in row["batch"].items())
                and bug["id"] in row["batch"]["bugs"]
                and row["executor"] == batch["executor"], "跨轮修复批次不符")
        if row["round"] not in checked:
            verify_repairs(flow, task, task["rounds"][row["round"] - 1])
            checked.add(row["round"])


def retest_at(report, bug):
    times = [o["at"] for o in report["observations"] if o["scope"] == bug["scope"]]
    require(times, "原缺陷的受影响端尚未实测")
    return max(times, key=timestamp)


def retest_times(task, record, *, historical=False):
    """Legacy verifiedAt stored the acknowledgement. The signed observations date the retest."""
    report = record["report"]
    times = {}

    def check(stored, at):
        received = record["recordedAt"]
        require(stored["verification"] == record["request"]
                and stored.get("verificationReceivedAt", received) == received
                and stored["verifiedAt"] == (at if "verificationReceivedAt" in stored else received),
                "复测时间或收讫与原件不符")

    for key in report.get("retested", []):
        bug = life["get"](task["bugs"], key)
        at = retest_at(report, bug)
        require(event_time(task["dispatches"][record["request"]], at, "复测") >= timestamp(bug["findings"][-1]["at"]),
                "复测时间早于缺陷发现")
        if historical:
            check(bug, at)
        times[key] = at
    for batch in task.get("batches", []):
        if historical and batch.get("verification") == record["request"] and batch["status"] == "verified":
            require(all(key in times and timestamp(times[key]) >= timestamp(batch["fixedAt"]) for key in batch["bugs"]),
                    "复测时间早于修复或缺少对应缺陷")
            check(batch, max((times[key] for key in batch["bugs"]), key=timestamp))
    return times


def check_order(rd):
    if rd.get("stop") == "plan":
        return ()
    if (rd.get("impact") == "query" and not rd.get("batch")
            and (rd.get("queryExemption") or "proofVersion" not in rd and
                 (rd.get("delivery") or latest(rd["reviews"], "test") and not latest(rd["reviews"], "pre")))):
        return ("test",)
    return ("pre", "integration", "post", "test") if rd["integration"] == "required" else ("pre", "test")


def verify_bug_sources(project, report, *, repair_files=()):
    """The authenticated verdict pins each finding, but its attachment can change independently."""
    errors = []
    original = {(f["source"], f["sha256"]) for f in repair_files}
    for bug in life["common"]["object_list"](report, "bugs"):
        # A finding can cite the very file being fixed. Only an exact match
        # to the verified candidate receipt is historical during a charged fix.
        if (bug["source"], bug["sha256"]) in original:
            continue
        try:
            evidence(project, bug)
        except (ValueError, OSError) as exc:
            errors.append(f'缺陷 {bug["id"]} 的依据待复验。{exc}')
    require(not errors, "。".join(errors))


def verified_step(flow, task, rd, stage, key, *, repair_files=()):
    record = latest(rd["reviews"], stage)
    try:
        report = flow.verify(record, key, stage, task)
        for bug in report.get("bugs", []):
            finding_time(task["dispatches"][record["request"]], report, bug)
        verify_bug_sources(flow.project, report, repair_files=repair_files)
        if stage in ("pre", "post"):
            review_risks(rd, report, flow.project)
        if stage in ("integration", "test"):
            execution_checks(flow, task, rd, record)
            if stage == "test" and rd.get("delivery") and report.get("retested"):
                retest_times(task, record, historical=True)
    except (ValueError, OSError) as exc:
        raise ValueError(f'{life["CHECKS"][stage]}依据待核对。{exc}') from exc
    return record, assessment(report)


def previous_steps(flow, task, rd, until, *, newer_files=None):
    checked_candidate(flow, task, rd, newer_files=newer_files)
    return review_chain(flow, task, rd, until)


def review_chain(flow, task, rd, until):
    """Re-read the stage receipts and their attachments for the recorded candidate."""
    if until in ("test", "delivery"):
        verify_carried_repairs(flow, task, rd)
    key = candidate_key(task, rd)
    order = check_order(rd)
    require(until in [*order, "delivery"], "本期未选择此联调范围")
    for stage in order:
        if stage == until:
            break
        record, passed = verified_step(flow, task, rd, stage, key)
        require(passed, "阶段未通过，请处理原问题：" + stage)
        key = digest([key, record])
    return key


def verify_delivery(flow, task, rd, *, newer_files=None):
    require(rd["delivery"]["sha256"] == previous_steps(flow, task, rd, "delivery", newer_files=newer_files),
            "交付摘要不符，请按当前成果复验")


def repair_files(origin, scopes):
    """The candidate must remain complete, but only affected parts can change."""
    return sorted(name for part in origin["split"]["parts"] if scopes.intersection(part["scope"])
                  for name in part["files"])


def check_repair_scope(task, rd, batch, before, after):
    origin = development_origin(task, rd)
    if "split" in origin:
        allowed = repair_files(origin, set(batch["scope"]))
        # Older requests list the full inventory in files. Derive their
        # write boundary from the original split too, never from that list.
        inventory = batch.get("candidateFiles", batch["files"])
        require(sorted(inventory) == sorted(before) and ("candidateFiles" not in batch or batch["files"] == allowed)
                and all(path in allowed or before.get(path) == sha for path, sha in after.items()),
                "修复超出本批缺陷对应端的文件范围，请先补齐跨端缺陷登记")


def fix_batch(flow, task, rd, args, previous=None):
    used = len(task.get("batches", []))
    require(not any(b["status"] == "fixing" for b in task.get("bugs", [])), "请先核对原修复批次及已写范围")
    checked_candidate(flow, task, rd)
    bugs = words(args.bug or (previous or {}).get("bugs"), "待修缺陷")
    selected = []
    for key in bugs:
        bug = life["get"](task.get("bugs", []), key)
        require(bug["status"] == "open" and bug["round"] == rd["round"], "缺陷已在修、待复验或不属本轮")
        origin = bug["findings"][-1]
        review = next(r for r in rd["reviews"] if r["request"] == origin["request"])
        require(not task["dispatches"][origin["request"]].get("stale"),
                "原审核依据已失效，请按新轮次重新核验缺陷")
        require(review["version"] == previous_steps(flow, task, rd, review["stage"]), "须先复核新候选上的缺陷")
        report = flow.verify(review, review["version"], review["stage"], task)
        if review["stage"] in ("test", "integration"):
            execution_checks(flow, task, rd, review)
        finding = life["get"](report["bugs"], key)
        finding_time(task["dispatches"][review["request"]], report, finding)
        require(finding["scope"] == bug["scope"] and finding["title"] == bug["title"]
                and all(finding[k] == origin[k] for k in ("source", "sha256")), "缺陷与原始发现不符")
        evidence(flow.project, finding)
        selected.append(bug["scope"])
    batch = {"index": used + 1, "round": rd["round"], "bugs": sorted(bugs), "scope": sorted(set(selected)),
             "files": rd.get("files", []), "candidate": candidate_key(task, rd)}
    pause = life["repeated_failure"](rd, bugs)
    if pause:
        material = (previous or {}).get("diagnosis")
        if not material:
            require(args.progress, pause)
            material = life["source"](flow.project, args.progress)
        recovery_record(flow, task["dispatches"][rd["reviews"][-1]["request"]], material)
        batch["diagnosis"] = material
    origin = development_origin(task, rd)
    if "split" in origin:
        batch.update(files=repair_files(origin, set(selected)),
                     candidateFiles=sorted(f["source"] for f in rd["candidate"]["files"]))
    return batch


def development_progress(project, row, rd, path):
    """Read back all authorized paths, or a bound inventory when the plan did not enumerate them."""
    paths = set(life["get"](rd["split"]["parts"], row["part"])["files"] if "part" in row else rd.get("files", []))
    result = {}
    workspace = project
    if "part" in row and "git" in rd["split"]:
        workspace = worktrees()["workspace"](project, life["get"](rd["split"]["parts"], row["part"]))
    if path:
        progress = life["source"](project, path)
        snapshot = original_record(project, {"source": path, "sha256": progress["sourceBinding"]["sha256"]})
        fields(snapshot, ["task", "request", "version", "detail", "files"], ["remaining"])
        text_fields(snapshot, "detail")
        require((snapshot["task"], snapshot["request"], snapshot["version"]) ==
                (row["task"], row["id"], row["version"]), "请核对原开发单及版本")
        files = life["common"]["object_list"](snapshot, "files")
        reported = {f["source"] for f in files}
        require(len(reported) == len(files) and (not paths or reported <= paths), "已写范围重复或超出原开发授权")
        for entry in files:
            evidence(workspace, entry)
        paths.update(reported)
        result.update(progress)
    elif not paths:
        return None
    bind = life["common"]["source_binder"](workspace, workspace)
    result["files"] = {name: bind(name) for name in sorted(paths)}
    require(all(f["status"] in ("bound", "missing") for f in result["files"].values()),
            "无法回读原开发单的全部已写范围")
    if path and "part" in row:
        text_fields(snapshot, "remaining")
        require(reported == {name for name, f in result["files"].items() if f["status"] == "bound"},
                "分端进展须逐项列出本端现有文件和摘要")
    return result


def interrupted_fix(task, *, flow=None):
    """Only the latest loaded writer of the open batch can supply its progress."""
    if not task.get("batches"):
        return None
    batch = task["batches"][-1]
    row = task.get("dispatches", {}).get(batch.get("resumedBy", batch["request"]))
    if (batch["status"] == "fixing" and row and row["stage"] == "fix" and row["state"] == "failed"
            and row.get("terminal") and row.get("executor") == batch["executor"]
            and row["terminal"]["executor"] == row["executor"]):
        if "next" in row:
            # An unstarted successor pins the attempt, not a new file inventory.
            if flow is None:
                return None
            tail = life["repair_tail"](task, row)
            if not (tail["state"] == "uncreated" or
                    (tail["state"] == "failed" and tail.get("terminal", {}).get("unloaded"))):
                return None
            verify_handoff(flow, task, tail)
            verify_closed_request(flow, task, tail)
        return row
    return None


def repair_baseline(task, rd):
    """An intermediate handoff may have approvals and progress but no submitted candidate."""
    prior = task["dispatches"][rd["priorFix"]["request"]]
    number = prior["batch"]["round"]
    require(1 <= number <= prior["round"] < rd["round"], "请核对原修复批次及交付轮次")
    return task["rounds"][number - 1]


def check_planned_retests(task, rd):
    """Include the interrupted batch before accepting a new scope, design or approval."""
    if rd.get("priorFix") and not rd.get("candidate"):
        original = task["dispatches"][rd["priorFix"]["request"]]
        bugs = original["batch"]["bugs"]
        task = {**task, "bugs": [dict(b, status="recheck") if b["id"] in bugs else b for b in task["bugs"]]}
    check_carry(task, rd)


def before_repair(task, batch):
    """Find the input to a specific batch even after another repair replaced it."""
    rd = task["rounds"][batch["round"] - 1]
    for review in reversed(rd["reviews"]):
        if review["stage"] == "fix":
            prior = task["dispatches"][review["request"]]["batch"]
            if prior["index"] < batch["index"]:
                return {**rd, "candidate": review["report"], "batch": prior}
        elif review["stage"] == "develop":
            return {**rd, "candidate": rd.get("summary", review)["report"], "batch": None}
    if "implementation" in rd:
        fixed = rd.get("correction")
        if fixed and fixed["batch"]["index"] < batch["index"]:
            return {**rd, "candidate": fixed["report"], "batch": fixed["batch"]}
        return {**rd, "candidate": rd["implementation"]["report"], "batch": None}
    raise ValueError("请核对修复前的交稿原件")


def fix_inventory(flow, task, row, progress, *, baseline, current):
    """Authenticate the recorded inventory even after the next writer has changed the files."""
    original = row["batch"]
    rd = baseline if baseline is not None else task["rounds"][original["round"] - 1]
    require(row["task"] == task["id"] and digest(original) == row["version"]
            and original["candidate"] == candidate_key(task, rd)
            and row.get("written", progress) == progress and progress["sourceBinding"]["status"] == "bound",
            "修复进展与原单或候选不符")
    snapshot = flow.progress_record(progress)
    fields(snapshot, ["task", "request", "version", "files", "detail", "remaining"], [])
    text_fields(snapshot, "detail", "remaining")
    require((snapshot["task"], snapshot["request"], snapshot["version"]) ==
            (task["id"], row["id"], row["version"]), "请核对原修复请求及实际进展")
    files = life["common"]["object_list"](snapshot, "files")
    before = {f["source"]: f["sha256"] for f in rd["candidate"]["files"]}
    after = {f["source"]: f["sha256"] for f in files}
    require(all(historical_source(f) for f in files) and len(after) == len(files)
            and before.keys() <= after.keys() <= before.keys() | set(original["files"])
            and before != after, "进展未覆盖原件、越界或尚无可核实的写入")
    check_repair_scope(task, rd, original, before, after)
    if current:
        origin = development_origin(task, rd)
        if "split" in origin:
            split_paths(flow.project, origin)
        for f in files:
            evidence(flow.project, f)
    return after


def fix_progress(flow, task, row, progress, *, submitted=None, baseline=None, live=True):
    """Check all stopped writers by the paths and digests of their work."""
    # A later writer may edit any authorized path. Preserve every earlier path
    # and forbid returning to an already recorded snapshot of this batch.
    seen = set()
    prior_source = progress
    current = live and submitted is None
    paths = submitted.keys() if submitted is not None else None
    for writer in life["repair_chain"](task, row):
        snapshot = fix_inventory(flow, task, writer, prior_source, baseline=baseline, current=current and writer is row)
        require(paths is None or snapshot.keys() <= paths,
                "接手交稿或中断遗漏已核实的修复进展文件，请核对全部改动")
        key = frozenset(snapshot.items())
        require(key not in seen, "本批修复没有新的可核实进展，请核对已写范围，不能重复派发")
        seen.add(key)
        paths = snapshot.keys()
        prior_source = writer.get("progressSource")
    if current:
        life["fresh"](flow.project, progress)
    return progress


def verify_fix_failure(flow, task, rd, batch):
    """Authenticate the failure without requiring the old implementation to remain on disk."""
    require(life["failed_check"](rd), "请核对原修复批次对应的失败审核")
    if "diagnosis" in batch:
        recovery_record(flow, task["dispatches"][rd["reviews"][-1]["request"]], batch["diagnosis"])
    stage = rd["reviews"][-1]["stage"]
    verified_step(flow, task, rd, stage, review_chain(flow, task, rd, stage), repair_files=rd["candidate"]["files"])


def continued_batch(flow, task, rd, old, progress, *, loaded=None):
    """Keep the original candidate and batch under the current round's approval."""
    batch = task["batches"][-1]
    original = old["batch"]
    previous = task["rounds"][old["round"] - 1]
    baseline = report_round(task, old, previous)
    # While issuing, validate once more before the new writer can touch the files.
    proof, answers = terminal_snapshot(flow, old, previous, task, issuing=loaded is None)
    require(proof == old["terminal"], "原请求状态已变化")
    fixing = [b for b in task["bugs"] if b["status"] == "fixing"]
    require(batch["status"] == "fixing" and batch.get("resumedBy", batch["request"]) == old["id"]
            and old["state"] == "failed" and batch["index"] == len(task["batches"])
            and sorted(b["id"] for b in fixing) == original["bugs"]
            and sorted({b["scope"] for b in fixing}) == original["scope"]
            and all(b["round"] == original["round"] for b in fixing)
            and old["executor"] == batch["executor"] and original["round"] == baseline["round"]
            and all(batch[k] == v for k, v in original.items()), "修复批次或授权不符")
    if previous is not rd:
        require(rd.get("priorFix") == {"round": old["round"], "request": old["id"]}
                and old.get("written") == progress, "跨轮接手须核对补正后的目标、原范围和已写进展")
        life["verify_carry_scope"](previous, rd)
    verify_candidate_receipt(flow, task, baseline)
    if loaded is None or not loaded.get("stale"):
        verify_dependencies(flow.model, rd)
    if loaded is not None:
        # The verified child can write before created is recorded, even on a
        # current prerequisite. Its receipt or stopped progress pins the new bytes.
        fix_progress(flow, task, old, progress, live=False)
    else:
        if "previous" in old or "replaces" in old:
            verify_handoff(flow, task, old)
        fix_progress(flow, task, old, progress)
        verify_fix_failure(flow, task, baseline, original)
        if "next" in old:
            require(task["dispatches"][old["next"]]["priorAnswerHashes"] == answers, "交接中的原回执已变化")
    return original


def verify_takeover(flow, task, rd):
    """Read the same inputs as retry without persisting a new binding or request."""
    old = task["dispatches"][rd["priorFix"]["request"]]
    require(interrupted_fix(task, flow=flow) is old, "请先核对已登记的修复续单：" + old.get("next", old["id"]))
    verify_author(flow.model, task, old)
    verify_owner(flow, old)
    continued_batch(flow, task, rd, old, old["written"])


def recovery_record(flow, old, material):
    """Bind an updated diagnosis or restored environment to the exact prior request."""
    record = flow.progress_record(material)
    fields(record, ["task", "request", "version", "detail"], [])
    text_fields(record, "detail")
    require(all(record[key] == value for key, value in
                (("task", old["task"]), ("request", old["id"]), ("version", old["version"]))),
            "请以原任务、请求号和版本登记实际恢复依据")


def verify_attempts(flow, task, row, *, originals=True):
    for attempt in life["repair_attempts"](task, row):
        if "recovery" in attempt:
            recovery_record(flow, task["dispatches"][attempt["replaces"]], attempt["recoverySource"])
        if originals and ("previous" in attempt or "replaces" in attempt):
            verify_predecessor(flow, task, attempt)


def verify_handoff(flow, task, row):
    """Recheck the closed request and its inventory independently of the current writer's files."""
    if row["stage"] != "fix":
        verify_predecessor(flow, task, row)
        return
    chain = life["repair_chain"](task, row) if "previous" in row else [row]
    if len(chain) > 1 and row["state"] != "done":
        fix_progress(flow, task, chain[1], row["progressSource"], live=False)
    for successor in chain:
        verify_attempts(flow, task, successor)


def verify_predecessor(flow, task, row):
    old = task["dispatches"][row.get("replaces") or row["previous"]]
    require(old.get("next") == row["id"] and row["progress"] == digest(row["progressSource"])
            and all(row[k] == old[k] for k in ("task", "stage", "version", "role")), "接手与原请求不符")
    verify_closed_request(flow, task, old)
    life["fresh"](flow.project, row["progressSource"])


def verify_closed_request(flow, task, old):
    if old["via"] == "proxy":
        # The original owner's failed direct attempt is separate from the proxy's terminal proof.
        verify_owner(flow, old, historical=True)
    if old["state"] == "uncreated":
        require(failure_proof(flow, old) == old["history"][-1]["proof"], "未创建原件发生变化")
    else:
        require(terminal(flow, old, request_round(task, old), task) == old["terminal"], "原请求状态已变化")


def inspect_charged_fix(flow, task, rd):
    """Read-only diagnosis while a charged writer can be changing the failed candidate."""
    batch = task["batches"][-1]
    old = task["dispatches"][batch.get("resumedBy", batch["request"])]
    row = life["repair_tail"](task, old)
    if request_round(task, row) is not rd:
        require(row is not old and rd.get("priorFix", {}).get("request") == old["id"], "修复续单与新轮次不符")
        verify_takeover(flow, task, rd)
        return row
    original = report_round(task, row, rd)
    verify_candidate_receipt(flow, task, original)
    verify_dependencies(flow.model, rd)
    require(batch["index"] == len(task["batches"])
            and batch["candidate"] == candidate_key(task, original),
            "修复批次或原候选不符")
    verify_fix_failure(flow, task, original, row["batch"])
    if "previous" in row or "replaces" in row:
        verify_handoff(flow, task, row)
    if row["state"] == "delivering":
        life["verify_receipt"](flow, row, row["pendingReport"], previous=row["receipt"])
        check_report(flow, row, row["pendingReport"], original, task)
    elif row.get("written"):
        require(interrupted_fix(task) is row and terminal(flow, row, rd, task) == row["terminal"], "修复终态已变化")
        fix_progress(flow, task, row, row["written"])
    return row


def settling(flow, task, args, row):
    """An existing child may finish while a sibling pauses the target. Never issue new work."""
    if (not row or row["id"] != args.request or row["state"] not in ("pending", "running", "delivering")
            or args.action not in ("created", "uncreated", "receipt", "ack", "inspect", "stopped")):
        return False
    item = life["owner"](flow.model, task)
    return (life["rule_conflict"](flow.model, item)
            or (row["stage"] != "ui" and life["prototype_pending"](flow.model, item)))


def request_round(task, row):
    if row["stage"] in (*life["PRODUCT"], *life["SOLUTION"], "pm", "ui"):
        return None
    rd = task["rounds"][row["round"] - 1]
    require(rd["round"] == row["round"], "请核对原单的交付轮次")
    return rd


def report_round(task, row, rd):
    # A carried repair starts from the prior implementation, before the new
    # round has its own candidate. Never create a synthetic development receipt.
    if row["stage"] == "fix" and row["batch"]["round"] != rd["round"]:
        return task["rounds"][row["batch"]["round"] - 1]
    return rd


def written_files(project, row):
    """Development stores its inventory inline. A stopped repair pins the progress document."""
    written = row.get("written", {})
    if "files" in written:
        return [{"source": name, "sha256": binding["sha256"]} for name, binding in written["files"].items()
                if binding["status"] == "bound"]
    if written and row["stage"] == "fix":
        return original_record(project, {"source": written["source"],
                                         "sha256": written["sourceBinding"]["sha256"]})["files"]
    return []


def uncollected_files(flow, row):
    """A follow-up can still be active after an unlisted writer returned the original."""
    actor = child(flow, row, row["executor"], history=True)
    if actor["status"] in ("completed", "failed", "cancelled"):
        answers = child(flow, row, row["executor"], history=True, check="require_terminal")["answers"]
    else:
        reason = "执行者的原始交稿无法核对，请先核实原单再补录现状"
        answers = (item["text"] for _, item in host_items(flow, row["executor"], reason=reason))
    for text in answers:
        value = flow.host["_answer_payload"](text)
        report = value.get("report") if isinstance(value, dict) else None
        if isinstance(report, dict) and value == life["envelope"](row, report):
            for file in life["common"]["object_list"](report, "files"):
                if historical_source(file):
                    yield file


def pin_writes(flow, task, rd):
    """Limit replacement of a pinned input to this generation's actual writers."""
    writes = {}
    head = None

    def submitted(files):
        writes.update((f["source"], f["sha256"]) for f in files)

    carried = rd.get("priorFix") or rd.get("priorDefects")
    if carried and not rd.get("candidate"):
        original = repair_baseline(task, rd) if "priorFix" in rd else task["rounds"][carried["round"] - 1]
        submitted(original["candidate"]["files"])
        if "priorFix" in rd:
            submitted(written_files(flow.project, task["dispatches"][carried["request"]]))
    if rd.get("candidate"):
        submitted(rd["candidate"]["files"])
    for row in task.get("dispatches", {}).values():
        if (row["round"] != rd["round"] or row["stage"] not in ("develop", "fix")
                or "next" in row or row.get("stale") or row["state"] == "uncreated"):
            continue
        if row["stage"] == "develop":
            if (rd.get("candidate") or "plan" not in rd or "cases" not in rd
                    or row["version"] != development_key(task, rd, row.get("part"))):
                continue
            isolated = "git" in rd.get("split", {})
            # check_report verifies the writer's files. Root pins stay original until merge.
            if isolated and row["state"] != "done":
                continue
            if row["state"] == "done":
                report = part_report(task, rd, row, flow)
                if isolated:
                    repo = worktrees()
                    head = head or repo["git"](flow.project, "rev-parse", "HEAD")
                    if not repo["ancestor"](flow.project, report["candidate"], head):
                        continue
                submitted(report["files"])
                continue
        elif row["state"] == "done":
            continue
        if row["state"] == "failed":
            submitted(written_files(flow.project, row))
        elif "pendingReport" in row:
            submitted(row["pendingReport"]["files"])
        elif flow.receiving and flow.receiving[0] is row and flow.receiving[1].action == "receipt":
            # check_report and require_receipt authenticate this exact list before publication.
            submitted(flow.receiving[1].data["files"])
        else:
            plan = life["get"](rd["split"]["parts"], row["part"]) if "part" in row else row.get("batch", rd)
            files = plan.get("files", [])
            if row["stage"] == "fix":
                origin = development_origin(task, rd)
                if "split" in origin:
                    files = repair_files(origin, set(plan["scope"]))
            writes.update(dict.fromkeys(files))
    return writes


def stale_result(flow, task, row, main):
    """A stale result still needs both acknowledgements. It cannot certify current work."""
    if row.get("stale"):
        return True
    item = life["owner"](flow.model, task)
    rd = request_round(task, row)
    if row.get("part") and life["stale_development"](task, rd):
        return True
    if row["stage"] == "pm":
        return row["version"] != digest([item["id"], item.get("detail"), len(item.get("drafts", []))])
    target = life["target_version"](item)
    if rd is not None:
        if rd is not life["delivered"](task) or rd["target"] != target or rd["object"] != item["id"]:
            return True
    elif row["stage"] == "requirements":
        if row["version"] != target:
            return True
    elif row.get("target", target) != target:
        return True
    try:
        flow.verify_target(item)
        if "intent" in task:
            life["intents"]()["verify"](flow, task, rd)
        if rd:
            if rd["adopted"] != life["adopted"](flow.model, task):
                return True
            flow.verify_pins(task, rd)
        if row["stage"] == "architecture-review":
            author = life["solutions"]()["author_for"](task, row["round"])
            life["solutions"]()["check_source"](flow.project, task, author["report"], row["round"])
        if rd and "dependencyProof" in rd:
            # A same-target disagreement pauses both tasks, but does not replace
            # their evidence. Only a changed prerequisite invalidates its old binding.
            for parent, dep in life["dependencies"](flow.model, task, rd):
                if flow.released_dependency(rd, parent, dep):
                    continue
                basis = life["owner"](flow.model, parent)
                flow.verify_pins(parent, dep)
                if (dep["target"] != life["target_version"](basis) or dep["object"] != basis["id"]
                        or dep["adopted"] != life["adopted"](flow.model, parent)):
                    return True
        # A successor must still get fresh approvals to take over a live review.
        if rd and main == row["main"] and row["stage"] in (*life["CHECKS"], "develop", "fix"):
            for key in ("cases", "start"):
                flow.approve(task, rd, key, recheck=True)
    except ValueError:
        return True
    return False


def binding(flow, task, args, row, *, part=None):
    stage = args.stage
    item = life["owner"](flow.model, task)
    if row and args.action in ("stopped", "uncreated"):
        # Establish what happened to this request, even after the live gate closed.
        return row["version"], request_round(task, row)
    if "intent" in task and stage in (*life["PRODUCT"], *life["SOLUTION"], "pm", "ui", "plan", "design", "cases"):
        life["intents"]()["verify"](flow, task)
    if stage in life["SOLUTION"]:
        return life["solutions"]()["binding"](flow, task, stage, args.round,
                                               settling=settling(flow, task, args, row)), None
    if stage == "pm":
        return digest([item["id"], item.get("detail"), len(item.get("drafts", []))]), None
    if stage == "requirements":
        require("confirmed" not in flow.verify_target(item), "需要产品兜底时请先补正目标，再独立复核")
        return life["target_version"](item), None
    if stage == "ui" or stage.startswith("archive-"):
        collecting = settling(flow, task, args, row)
        target = flow.rules(item, collecting_failure=collecting, designing=stage == "ui")
        if stage == "archive-requirement":
            if collecting:
                require(row.get("target", life["target_version"](item)) == life["target_version"](item),
                        "归档复核目标已变化，请核对原单")
                return row["version"], None
            return digest(flow.whole(item)), None
        key = stage.split("-")[-1] if stage != "ui" else "prd"
        require(target.get(key), "缺少待核对的设计原件：" + key)
        return digest([stage, life["target_version"](item), target[key]]), None
    report = row.get("pendingReport", args.data) if row else None
    collecting_failure = bool(row and row["state"] in ("running", "delivering")
                              and args.action in ("receipt", "inspect", "ack")
                              and (stage in life["CHECKS"] or stage == "cases")
                              and isinstance(report, dict) and report.get("verdict") == "fail"
                              and report.get("kind") in ("rule", "code"))
    collecting = collecting_failure or settling(flow, task, args, row)
    rd = flow.round(task, args.round, collecting_failure=collecting)
    require(not rd.get("archive"), "指定轮次已归档，请开新轮")
    scope = scope_key(task, rd)
    if stage in ("plan", "design", "cases"):
        require(stage in life["planning_stages"](rd), "该项已合并，按 prepare 返回的阶段执行")
    if stage in ("plan", "design"):
        return digest([scope, stage, rd["generation"][stage]]), rd
    if stage == "cases":
        check_planned_retests(task, rd)
        author = latest(rd["reviews"], "design")
        report = flow.verify(author, digest([scope, "design", rd["generation"]["design"]]), "design", task)
        evidence(flow.project, report)
        require(report == rd["cases"], "用例与原件不符")
        return digest([scope, author]), rd
    # A held result cannot authorize new work. Verify the original inputs, candidate,
    # host result and both acks without demanding approval to resume a paused target.
    if stage == "fix" and row:
        original = report_round(task, row, rd)
        if row["round"] != rd["round"]:
            writer = row if row.get("executor") else task["dispatches"].get(row.get("previous"))
            require(writer and rd.get("priorFix") == {"round": writer["round"], "request": writer["id"]},
                    "请先核实新轮次与原修复批次的关系")
        require(digest(row["batch"]) == row["version"] and row["batch"]["candidate"] == candidate_key(task, original),
                "请核对原修复批次与候选版本")
    if collecting:
        for key in ("cases", "start"):
            require(life["checked"](rd, key), "请先核对原派单的审批记录")
            flow.planning(task, rd, key)
    else:
        flow.execution(task, args.round)
    check_planned_retests(task, rd)
    if stage == "develop":
        require(not rd.get("batch") and not rd.get("priorFix"), "修复中必须沿用原批次，不得重做开发")
        if args.action in ("open", "proxy-open", "retry", "summarize"):
            require(not life["stale_development"](task, rd), "原开发交稿已失效，请按新轮次重新核验")
        if "priorDefects" in rd:
            prior = rd["priorDefects"]
            old = task["rounds"][prior["round"] - 1]
            require(prior["candidate"] == candidate_key(task, old), "原候选已变化，请核对未修复缺陷")
            # Only the original files are carried. The new approvals pin their own dependencies.
            verify_candidate_receipt(flow, task, old)
            code_files(flow.project, old["candidate"], development_origin(task, old))
        verify_dependencies(flow.model, rd)
        if "split" in rd and args.action in ("open", "retry"):
            split_paths(flow.project, rd)
        return development_key(task, rd, row.get("part") if row else part), rd
    if stage == "fix":
        if row:
            return row["version"], rd
        batch = fix_batch(flow, task, rd, args)
        return digest(batch), rd
    return previous_steps(flow, task, rd, stage), rd


def findings(task, rd, record):
    report = record["report"]
    for bug in report.get("bugs", []):
        bugs = task.setdefault("bugs", [])
        existing = life["find"](bugs, bug["id"])
        if not existing:
            existing = {"id": bug["id"], "scope": bug["scope"], "title": bug["title"], "findings": [],
                        "owner": bug.get("owner") or "未指定", "foundAt": bug["foundAt"]}
            bugs.append(existing)
        require(existing["title"] == bug["title"] and existing["scope"] == bug["scope"],
                "缺陷标识已有不同含义，请先查重")
        existing["findings"].append({"request": record["request"], "stage": record["stage"],
                                     "source": bug["source"], "sha256": bug["sha256"], "at": bug["foundAt"]})
        if existing.get("status") != "fixing":
            existing.update(round=rd["round"], status="open")


def advance(flow, task, row, rd):
    stage = row["stage"]
    record = {"request": row["id"], "recordedAt": datetime.now(timezone.utc).isoformat(),
              "report": row.pop("pendingReport"),
              **{k: row[k] for k in ("task", "stage", "role", "version", "round", "receipt")}}
    report = record["report"]
    if row.get("stale"):
        row["answer"] = report
        if stage == "develop" or stage in life["SOLUTION"]:
            # The original answer is evidence, never a current candidate or design.
            return
        # Preserve failures against their original inputs, never promote a stale pass.
        if stage in life["PRODUCT"]:
            if not life["dual"](report):
                item = life["owner"](flow.model, task)
                version = row["version"] if stage == "requirements" else row.get("target")
                target = next((d for d in item["drafts"] if life["target_version"](item, d) == version), None)
                if target:
                    target["reviews"].append(record)
            return
        if stage != "fix" and report.get("verdict") != "fail":
            return
    if stage in life["SOLUTION"]:
        life["solutions"]()["record"](task, row, record)
        return
    if stage == "pm":
        row["answer"] = report
        return
    if rd is None:
        target = life["current"](life["owner"](flow.model, task))
        target["reviews"].append(record)
        return
    rd["reviews"].append(record)
    if stage in ("design", "plan"):
        rd["cases" if stage == "design" else "plan"] = report
    elif stage in ("develop", "fix"):
        if stage == "develop" and "part" in row:
            return
        if stage == "fix":
            batch = task["batches"][-1]
            require(batch.get("resumedBy", batch["request"]) == row["id"], "修复批次不一致")
            rd["batch"] = row["batch"]
            batch.update(status="recheck", rootCause=report["rootCause"], changes=report["after"],
                         executor=row["executor"], fixedAt=report["fixedAt"])
            for key in batch["bugs"]:
                life["get"](task["bugs"], key)["status"] = "recheck"
        rd["candidate"] = report
        if stage == "develop":
            record_query_diff(flow, rd)
    elif stage in life["CHECKS"]:
        findings(task, rd, record)
        if rd.get("batch") and not assessment(report):
            task["batches"][-1].update(status="failed", verification=record["request"],
                                      verificationReceivedAt=record["recordedAt"])
        if stage == "test" and assessment(report) and not row.get("held"):
            finalized = previous_steps(flow, task, rd, "delivery")
            rd["delivery"] = {"sha256": finalized, "candidate": rd["candidate"]["candidate"],
                              "at": record["recordedAt"], "test": record["request"]}
            if report.get("retested"):
                verified = retest_times(task, record)
                receipt = dict(verification=record["request"], verificationReceivedAt=record["recordedAt"])
                for key, at in verified.items():
                    bug = life["get"](task["bugs"], key)
                    bug.update(status="closed", verifiedAt=at, **receipt)
                for batch in task["batches"]:
                    require(row["executor"] != batch["executor"], "不能自行复测")
                    if batch["status"] == "recheck" and set(batch["bugs"]) <= verified.keys():
                        require(all(timestamp(verified[k]) >= timestamp(batch["fixedAt"]) for k in batch["bugs"]),
                                "复测时间早于修复")
                        at = max((verified[k] for k in batch["bugs"]), key=timestamp)
                        batch.update(status="verified", verifiedAt=at, **receipt)


def host_items(flow, thread, *, reason="发起人收讫的终态或两处原件不一致，请查原单，暂不补传"):
    with flow.host["session"](flow.project) as call:
        latest = flow.host["_latest_turn"](call, thread, reason)
        # Only final answers on confirmed terminal turns can attest delivery or receipt.
        answers = flow.host["_final_answers"](call, thread, latest, reason, allow_active=True)
    for turn, (_, item) in answers.items():
        if item:
            yield turn, item


def creation_marker(row):
    marker = "LW-REQUEST " + row["id"] + " " + row["version"]
    return marker, "lw_" + sha256(marker.encode()).hexdigest()[:16]


def failure_proof(flow, row, *, restricted=False, since=None):
    token, name = creation_marker(row)
    proof = None
    with flow.host["session"](flow.project) as call:
        events = flow.host["_activities"](call, row["dispatcher"])
        earliest = next((timestamp(h["at"]).timestamp() for h in row.get("history", ())
                         if h["action"] in ("open", "retry")), timestamp(since).timestamp() if since else 0)
        flow.host["_check_unmarked"](call, flow.project, row["dispatcher"], events,
                                     (row["id"], row["version"]), earliest=earliest,
                                     include_prior=restricted and bool(row.get("restriction")))
    for (turn, item_id), item in events.items():
        require(all(item.get(k) is None or isinstance(item[k], str) for k in ("agentPath", "prompt")),
                "创建或启动事件不完整，请查原单")
        named = (item.get("agentPath") or "").rsplit("/", 1)[-1] == name
        markers = [line for line in (item.get("prompt") or "").splitlines() if line.startswith("LW-REQUEST ")]
        if not named and token not in markers:
            continue
        # A native start can appear before or after a failed tool call, on a different page.
        require(item["type"] == "collabAgentToolCall" and item.get("tool") == "spawnAgent"
                and item.get("senderThreadId") == row["dispatcher"] and markers == [token]
                and item.get("status") == "failed" and item.get("receiverThreadIds") == []
                and item.get("agentsStates") == {}, "原派发未确定失败或发现同单启动事件，请查原单")
        proof = turn + "/" + item_id
    require(proof or restricted, "尚无可复核的未创建证据，请查原请求，不能代派")
    return proof


def child(flow, row, thread, *, history, check="require_child"):
    started = life["request_issued_at"](row)
    options = {"settling": True} if check == "require_child" else {}
    return flow.host[check](flow.project, thread, parent=row["dispatcher"], role=row["role"], request=row["id"],
                            version=row["version"], since=started, history=history or "ownerParent" in row, **options)


def terminal(flow, row, rd, task, thread=None):
    return terminal_snapshot(flow, row, rd, task, thread)[0]


def terminal_snapshot(flow, row, rd, task, thread=None, *, issuing=False):
    """Validate the host originals live, and judge a draft only while it can still be received."""
    unloaded = "executor" not in row
    actor = row.get("executor") or row.get("terminal", {}).get("executor") or thread
    require(actor and (not thread or actor == thread), "请给出原请求实际创建的独立会话标识")
    check = child(flow, row, actor, history=True, check="require_unloaded" if unloaded else "require_terminal")
    require(not issuing or not check.get("unresolvedStart"),
            "原派发者有待查的启动事件，请在原会话核实首轮及执行者归属，暂停重派。")
    require(check["status"] in ("failed", "completed", "cancelled"), "终态不明，请查原请求")
    require(unloaded or isinstance(check.get("answers"), list), "未核实两处回执，请查原请求")
    # Keep the original host identity/status proof compatible with earlier records.
    summary = {k: v for k, v in check.items() if k not in ("answers", "unresolvedStart")}
    if unloaded and "answers" in summary.get("unloaded", {}):
        # Older unloaded proofs included any original answers in this nested digest.
        if digest(summary) != row.get("terminal", {}).get("proof"):
            summary["unloaded"] = {k: v for k, v in summary["unloaded"].items() if k != "answers"}
    proof = {"executor": actor, "status": check["status"], "proof": digest(summary)}
    if unloaded:
        proof["unloaded"] = True
    answers = list(chain(check.get("unloaded", {}).get("answers", ()), check.get("answers", ())))
    require(all(isinstance(text, str) for text in answers), "宿主原件无法核对")
    hashes = {sha256(text.encode()).hexdigest() for text in answers}
    stopped = set(row.get("stoppedAnswerHashes", ()))
    require(stopped <= hashes, "原请求停止时的回执已变化")
    if "next" in row and not issuing:
        successor = task["dispatches"][row["next"]]
        require(successor.get("replaces" if unloaded else "previous") == row["id"]
                and all(successor[k] == row[k] for k in ("task", "stage", "version", "role"))
                and (successor["round"] == row["round"] or row["stage"] == "fix")
                and successor.get("batch") == row.get("batch") and row["state"] == "failed",
                "续单与已停止的原单不符")
        # A committed retry owns all subsequent work. Read late answers for
        # evidence only. Never judge the old draft against the new writer's files.
        require(stopped <= set(successor.get("priorAnswerHashes", ())) <= hashes, "交接时的原回执已变化")
        return proof, sorted(hashes)
    for text in answers:
        value = flow.host["_answer_payload"](text)
        if isinstance(value, dict) and value == life["envelope"](row, value.get("report")):
            try:
                full = observations_from_files(flow.project, row["stage"], value["report"])
                check_report(flow, row, full, report_round(task, row, rd), task)
            except (ValueError, TypeError, KeyError):
                continue
            raise ValueError("已有匹配原始回执，须先按原请求核对，不得重派")
    return proof, sorted(hashes)


def owner_ack(flow, row):
    proof = {"request": row["id"], "received": row["receipt"]["sha256"]}
    saved = row["acks"].get(row["owner"])
    found = None
    for turn, item in host_items(flow, row["owner"]):
        actual = flow.host["_answer_payload"](item["text"])
        if actual is None or actual.get("request") != row["id"] or "received" not in actual:
            continue
        require(actual == proof, "发起人同单收讫指纹不符，请核对原件，暂不补传")
        ref = turn + "/" + item["id"]
        # Newest first. Duplicate deliveries cannot replace a recorded reference.
        if saved is None or saved.get("proof") == ref:
            found = ref
    require(saved is None or (found and saved.get("sha256") == proof["received"]),
            "发起人原收讫证据已失效，请回查")
    return found


def ui_author(model, task, row):
    """Find the submitted prototype as it stood when this review was requested."""
    item = life["owner"](model, task)
    target = next((draft for draft in item.get("drafts", [])
                   if life["target_version"](item, draft) == row["version"]), None)
    require(target, "原型审核目标与本次版本不一致")
    ui = target.get("ui")
    if not ui:
        return None
    submissions = []
    for draft in item["drafts"][:target["revision"]]:
        for record in draft["reviews"]:
            if draft is target and (record["task"], record["request"]) == (task["id"], row["id"]):
                break
            if record["stage"] == "ui":
                submissions.append((draft, record))
    if not submissions:
        return None  # Existing material supplied with a PRD, without an LW design dispatch.
    basis, author = next(((d, r) for d, r in reversed(submissions) if r["task"] == task["id"]), (None, None))
    require(author and author["round"] == row["round"] and basis.get("prd") and basis["prd"] == target.get("prd")
            and author["version"] == digest(["ui", life["target_version"](item, basis), basis["prd"]])
            and author["role"] == ROLES["ui"], "请核对同任务、本轮原型的实际交付人和已审依据")
    report = author["report"]
    require(report.get("version") == ui["version"] and report.get("source") == ui["source"]
            and report.get("sha256") == ui["sourceBinding"]["sha256"],
            "本版原型与实际交稿的版本、路径或摘要不符，请重新交稿后请审")
    return author


def author_record(model, task, row):
    stage = row["stage"]
    if stage == "architecture-review":
        return life["solutions"]()["author_for"](task, row["round"])
    if stage == "requirements":
        return ui_author(model, task, row)
    if stage not in ("cases", "pre", "post", "fix"):
        return None
    rd = request_round(task, row)
    if stage == "fix" and "previous" in row:
        rd = report_round(task, row, rd)
    reviews = rd["reviews"]
    # Historical review ownership must follow the draft at that time.
    index = next((i for i, r in enumerate(reviews) if r["request"] == row["id"]), len(reviews))
    previous = reviews[:index]
    if stage == "fix":
        source = previous[-1]
        return source if source["stage"] == "test" else None
    if stage == "pre" and rd.get("priorFix"):
        rd = development_origin(task, rd, author=True)
        previous = rd["reviews"]
    if stage == "pre" and "implementation" in rd:
        return None
    if stage == "pre" and "split" in rd:
        lead = rd.get("summary", {}).get("request")
        author = next((r for r in previous if r["request"] == lead and r["stage"] == "develop"), None)
        require(author and task["dispatches"][lead]["part"] == rd["split"]["lead"],
                "须由收齐全部版本的指定汇总人请审")
        return author
    author = latest(previous, {"cases": "design", "pre": "develop", "post": "integration"}[stage])
    require(author, "未查到本阶段的实际交付人")
    return author


def verify_author(model, task, row):
    stage = row["stage"]
    author = author_record(model, task, row)
    if stage == "requirements" and not author:
        item = life["owner"](model, task)
        target = next(d for d in item["drafts"] if life["target_version"](item, d) == row["version"])
        if target.get("author") != "main":
            require(row["owner"] != row["main"] and row.get("ownerRole") == "lw-pm",
                    "未查到本任务原型的实际交付人，请先核收设计稿原件")
        else:
            require(row["owner"] == row["main"], "须由交稿的负责人请审")
    elif author:
        require(row["owner"] != row["main"] and row.get("ownerRole") in AUTHORS[stage], "须由本阶段实际发起人请审")
        require(row["ownerRole"] == author["role"] and row["owner"] == author["receipt"]["thread"]
                and row.get("ownerParent", row["main"]) == author["receipt"]["parent"],
                "发起人与本阶段实际交付人不一致")
    else:
        require(row["owner"] == row["main"], "本阶段须由主会话发起")
    if row["via"] == "direct":
        require(row["dispatcher"] == row["owner"], "直派与原发起人不符")
    else:
        require(row["via"] == "proxy" and (row.get("restriction") or row.get("previous") or row.get("replaces")
                or any(h["action"] == "uncreated" and h.get("proof") for h in row["history"])),
                "缺少实际请审人无法直派的依据")
    return author


def refusal(row):
    return life["canonical"]({"request": row["id"], "stage": row["stage"], "version": row["version"],
                              "task": row["task"], "round": row["round"], "delegation": "unavailable"})


def verify_owner(flow, row, *, historical=False):
    if row["owner"] == row["main"]:
        return
    parent = row.get("ownerParent", row["main"])
    role = row["ownerRole"]
    if role == "lw-ui" and row["stage"] == "requirements":
        task = life["subject"](flow.model, row["task"])
        author = ui_author(flow.model, task, row)
        require(author, "缺少本版原型的交稿原件")
        report = flow.verify(author, author["version"], "ui", task)
        if not historical:
            evidence(flow.project, report)
        child(flow, task["dispatches"][author["request"]], row["owner"], history=True)
    else:
        flow.host["require_child"](flow.project, row["owner"], parent=parent, role=role, history=True)
    if row.get("restriction"):
        flow.host["require_receipt"](flow.project, row["owner"], refusal(row), parent=parent,
                                     role=role, previous=row["restriction"], history=True)
        failure_proof(flow, {**row, "dispatcher": row["owner"]}, restricted=True)
    elif row["via"] == "proxy" and not (row.get("previous") or row.get("replaces")):
        event = next(h for h in row["history"] if h["action"] == "uncreated")
        require(event["dispatcher"] == row["owner"] and
                failure_proof(flow, {**row, "dispatcher": row["owner"]}) == event["proof"],
                "发起人未创建的原件发生变化")


def verify_owner_ack(flow, row, *, historical=False):
    verify_owner(flow, row, historical=historical)
    if row["owner"] != row["main"] and not row.get("mainOnly"):
        require(owner_ack(flow, row) == row["acks"][row["owner"]]["proof"], "发起人收讫原件不符")


def repair_start(flow, task, rd, args, row, *, issuing):
    """One gate for an initial instruction, proxy, replacement and charged continuation."""
    settle_only = not issuing and row.get("stale")
    require(not any(r["id"] != row["id"] and r["stage"] == "fix"
                    and r["state"] in ("pending", "running", "delivering")
                    for r in task["dispatches"].values()), "有在途修复，请回查原单及已写范围")
    if "replaces" in row:
        verify_attempts(flow, task, row)
    if "previous" in row:
        prior = task["dispatches"][row["previous"]]
        batch = continued_batch(flow, task, rd, prior, row["progressSource"], loaded=None if issuing else row)
    elif issuing:
        batch = fix_batch(flow, task, rd, args, row.get("batch"))
    else:
        # The new writer may already have changed files by the time its start is reported.
        batch = row["batch"]
        require(batch["index"] == len(task.get("batches", [])) + 1
                and not any(b["status"] == "fixing" for b in task.get("batches", []))
                and all(life["get"](task["bugs"], k)["status"] == "open" for k in batch["bugs"]),
                "修复批次或缺陷状态冲突")
    require(digest(batch) == row["version"] and row.get("batch", batch) == batch,
            "修复登记范围与实现不一致，请查原批次")
    if settle_only:
        # Keep both decisions, the charged scope and the original implementation
        # pinned. A superseded input cannot erase an already loaded writer.
        for key in ("cases", "start"):
            flow.approve(task, rd, key, recheck=True)
        original = report_round(task, row, rd)
        require(batch["candidate"] == candidate_key(task, original), "请核对原修复批次与候选版本")
        verify_candidate_receipt(flow, task, original)
    else:
        flow.execution(task, rd["round"])
    row["batch"] = batch


def collect(flow, task, args, row):
    """One locked write. Never create a child or acknowledge on behalf of its author."""
    require(row and args.data is None and args.by == "main", "collect 只核收原单，不接受转述或代发起人收讫")
    step = copy(args)
    if row["state"] == "pending":
        require(args.thread and row["stage"] in actions["REVIEWS"], "须先用 created 登记执行者，只有只读审核可合并核收")
        step.action = "created"
        row = dispatch(flow, task, step)["request"]
    require(not args.thread or args.thread == row.get("executor"), "执行会话与原单不符")
    if row["state"] == "running":
        result = child(flow, row, row["executor"], history=True, check="require_terminal")
        require(result["status"] in ("completed", "cancelled", "failed") and not result.get("unresolvedStart"),
                "独立会话未结束或创建仍待核实，请查原单")
        reports = {}
        for text in result["answers"]:
            value = flow.host["_answer_payload"](text)
            if isinstance(value, dict) and value == life["envelope"](row, value.get("report")):
                reports[digest(value)] = value["report"]
        if not reports and row["stage"] == "test" and pending_risks(request_round(task, row)):
            step.action = "blind"
            return dispatch(flow, task, step)
        require(len(reports) == 1, "缺少唯一匹配回执，请查原单，不得重派")
        step.action, step.data = "receipt", next(iter(reports.values()))
        result = dispatch(flow, task, step, collecting=True)
        if result["effect"] != "relay":
            return result
        row = result["request"]
    step.action = "ack" if row["state"] == "delivering" else "inspect"
    step.data = None
    return dispatch(flow, task, step)


def dispatch(flow, task, args, *, collecting=False):
    records = task.setdefault("dispatches", {})
    action = args.action
    stage = args.stage
    identifier(args.request)
    row = records.get(args.request)
    if row:
        require(row["stage"] == stage and row["round"] == args.round, "原委派阶段或轮次不一致")
    if action == "collect":
        return collect(flow, task, args, row)
    role = ROLES[stage]
    main = flow.host["main_thread"](flow.project)
    if action == "blind":
        require(stage == "test" and row and row["state"] == "running", "请先登记本次独验执行者")
        version, rd = binding(flow, task, args, row)
        require(row["version"] == version, "盲探候选已变化")
        return accept_blind(flow, task, rd, row, args)
    if action == "summarize":
        require(stage == "develop" and row and row.get("part") and row["state"] == "done", "请先核收分端开发单")
        rd = request_round(task, row)
        if "summary" in rd:
            require(row["id"] == rd["summary"]["request"] and digest(args.data) == digest(rd["summary"]["original"]),
                    "已有不同的汇总原件，请查原单")
            return {"effect": "ignore", "request": row, "targets": []}
        binding(flow, task, args, row)
        rd["candidate"] = verify_summary(flow, task, rd, incoming=args)
        return {"effect": "advance", "request": row, "targets": [], "candidateKey": candidate_key(task, rd)}
    part = None
    if stage == "develop" and action in ("open", "proxy-open"):
        part = development_open(task, task["rounds"][args.round - 1], args.data, row)
    old = records.get(args.previous) if action == "retry" else None
    if action == "retry":
        require(old and (old.get("terminal") or old["state"] == "uncreated")
                and old["stage"] == stage and (old["round"] == args.round
                                               or (stage == "fix" and old["round"] < args.round)),
                "请先核实同任务、阶段及轮次的旧单已终结")
    origin = old or row
    history = bool(origin and origin["main"] != main)
    if history:
        flow.host["require_main"](flow.project, origin["main"])
        if origin.get("executor") and action not in ("stopped", "retry"):
            child(flow, origin, origin["executor"], history=True)
    lookup = action in ("unknown", "inspect")
    # Creation can be reported after the dependency has already changed. Look up
    # the original executor and settle its receipt, without issuing a new request.
    closing = row and ((action == "created" and row["state"] == "pending"
                        and stage in (*life["CHECKS"], *life["SOLUTION"]))
                       or (action in ("created", "stopped") and stage == "develop"
                           and row["state"] in ("pending", "running", "delivering"))
                       or (action == "created" and stage == "fix" and row["state"] in ("pending", "running"))
                       or (row["state"] in ("running", "delivering") and action in ("receipt", "ack"))
                       or (row["state"] == "delivering" and (action == "inspect"
                                                             or (stage == "develop" and action == "unknown"))))
    if closing and stage in ("develop", "fix") and action in ("created", "receipt"):
        flow.receiving = row, args
    stale = closing and stale_result(flow, task, row, main)
    old_terminal = bool(row and row["state"] == "failed" and action not in ("retry", "open", "proxy-open")
                        and not (action == "stopped" and stage in ("develop", "fix") and args.progress))
    if stale:
        version, rd = row["version"], request_round(task, row)
        if stage == "develop":
            require(version == development_key(task, rd, row.get("part"))
                    and all(life["checked"](rd, k) for k in ("cases", "start")),
                    "请核对原开发单的版本、授权和审核依据")
        # Receipt, terminal lookup and acknowledgement must all judge the same original.
        row.update(held=True, stale=True)
    elif row and (row["state"] == "done" or "next" in row or old_terminal
                or (lookup and row["state"] != "delivering")):
        version, rd = row["version"], None
    else:
        version, rd = binding(flow, task, args, origin, part=part)
    proxy = action == "proxy-open"
    if proxy:
        action = "open"
    extra = {"successor": main} if history else {}
    if origin and "next" not in origin and origin["state"] != "done" and not old_terminal:
        verify_author(flow.model, task, origin)
        verify_owner(flow, origin, historical=stale or action in ("stopped", "uncreated"))
    if action == "open":
        initiator = args.owner or main
        proposed = {"id": args.request, "task": task["id"], "round": args.round, "stage": stage, "version": version,
                    "main": main, "owner": initiator, "ownerRole": args.owner_role, "dispatcher": initiator,
                    "via": "direct"}
        author = author_record(flow.model, task, proposed)
        parent = author["receipt"]["parent"] if author else main
        if parent != main:
            proposed["ownerParent"] = parent
        verify_author(flow.model, task, proposed)
        if initiator == main and stage in ("requirements", "pre"):
            extra["mainAuthor"] = True
        if initiator != main:
            verify_owner(flow, proposed)
        if proxy:
            require(initiator != main, "代派须有原发起人的受限原件")
            extra["restriction"] = flow.host["require_receipt"](flow.project, initiator, refusal(proposed),
                                                                parent=parent, role=args.owner_role, history=parent != main)
            # Preview has no persisted opening. The verified version already
            # had to exist when the owner tried to delegate, before the refusal.
            basis = author if stage == "architecture-review" else rd or life["current"](life["owner"](flow.model, task))
            failure_proof(flow, {**proposed, "restriction": extra["restriction"]},
                          restricted=True, since=basis["recordedAt"])
        extra.update(owner=initiator, main=main, role=role, via="proxy" if proxy else "direct")
        if part:
            extra["part"] = part
    elif action == "retry":
        if old["state"] == "uncreated":
            extra["proof"] = failure_proof(flow, old)
        else:
            original, prior_answers = terminal_snapshot(flow, old, request_round(task, old), task,
                                                       issuing="next" not in old)
            require(original == old["terminal"], "原请求状态已变化")
        progress = life["source"](flow.project, args.progress or old.get("written", {}).get("source"))
        extra.update(previous=args.previous, progress=digest(progress))
        if stage == "develop" and old.get("part"):
            require(args.data is None, "分端接手沿用原分工，不能另传分工")
            if "next" in old:
                require(records[old["next"]]["progressSource"] == progress, "接手进展原件已变化")
            elif old.get("executor"):
                written = development_progress(flow.project, old, rd, progress["source"])
                require(old.get("written") and all(written.get(k) == v for k, v in old["written"].items()),
                        "分端原开发单已写范围或进展原件已变化")
        if stage == "fix":
            require(not args.bug or sorted(args.bug) == old["batch"]["bugs"], "接手不得变更原批次缺陷")
            if not old.get("executor") and ("previous" in old or "replaces" in old):
                recovery_record(flow, old, progress)
                extra["recovery"] = digest(progress)
            if "next" in old:
                successor = records[old["next"]]
                require(successor.get("recoverySource", successor["progressSource"]) == progress,
                        "接手进展原件已变化")
            extra.update(batch=old["batch"], priorFix=(rd or request_round(task, row)).get("priorFix"))
    elif not row:
        raise ValueError("找不到原委派，请先核对请求号")
    elif row["state"] not in ("done", "failed") and "next" not in row:
        if "previous" in row or "replaces" in row:
            verify_handoff(flow, task, row)
        if action == "uncreated":
            extra.update(dispatcher=row["dispatcher"], proof=failure_proof(flow, row))
        elif action == "proxy" and row["state"] == "uncreated":
            require(failure_proof(flow, row) == row["history"][-1]["proof"], "未创建原件发生变化")
        elif action == "created":
            require(args.thread, "请给出原生会话标识")
            verified = child(flow, row, args.thread, history=history)
            extra.update(executor=verified["thread"], parent=verified["parent"], isolation=verified["isolation"])
            if "createdAtMs" in verified:
                extra["createdAtMs"] = verified["createdAtMs"]
        elif action == "stopped":
            original, stopped_answers = terminal_snapshot(flow, row, rd, task, args.thread)
            extra.update(original)
        elif action == "receipt":
            full = observations_from_files(flow.project, stage, args.data)
            if row["state"] == "delivering":
                require(bool(row.get("observationFiles")) == (full is not args.data), "原回执格式已变化")
            if full is not args.data:
                row["observationFiles"] = True
                args = copy(args)
                args.data = full
            check_report(flow, row, args.data, report_round(task, row, rd), task)
            if (collecting and not stale and row["via"] == "direct" and row["owner"] != row["main"]
                    and life["clean_review"](stage, args.data)):
                extra["mainOnly"] = True
            extra.update(receipt=life["verify_receipt"](flow, row, args.data, previous=row.get("receipt"),
                                                        history=history or "ownerParent" in row))
        elif action == "ack":
            require(row.get("receipt") and "pendingReport" in row, "须先查到本单原件方能收讫")
            life["verify_receipt"](flow, row, row["pendingReport"], previous=row["receipt"])
            by = row["owner"] if args.by == "owner" and row["owner"] != row["main"] else main
            extra.update(by=by, sha256=row["receipt"]["sha256"],
                         proof=owner_ack(flow, row) if by != main else row["receipt"]["item"])
            require(extra["proof"], "发起人尚未回传同单原件的收讫证据")
    out = transition(records, task=task["id"], stage=stage, version=version, round_no=args.round,
                     request=args.request, action=action, data={**extra, "at": datetime.now(timezone.utc).isoformat()})
    task["dispatches"] = out.pop("records")
    updated = out["request"]
    # An alias can resolve a restricted original or its active successor.
    if action in ("open", "retry") and out["effect"] in ("lookup", "relay"):
        if not row and updated.get("restriction"):
            verify_owner(flow, updated)
        if "previous" in updated or "replaces" in updated:
            verify_handoff(flow, task, updated)
        if action == "open" and row and "next" in row:
            current, rd = binding(flow, task, args, updated)
            require(current == updated["version"], "续单版本已变化，请核对原单")
    if action == "stopped" and out["effect"] == "blocked":
        updated["stoppedAnswerHashes"] = stopped_answers
    if (action == "stopped" and stage in ("develop", "fix") and updated["state"] == "failed"
            and "executor" in updated and "next" not in updated):
        if row["state"] == "failed" and args.progress:
            if "previous" in row or "replaces" in row:
                verify_handoff(flow, task, row)
            require(terminal(flow, row, rd, task, args.thread) == row["terminal"], "原单终态已变化")
            if "written" not in row:
                updated["history"].append({"action": "stopped", "at": datetime.now(timezone.utc).isoformat(),
                                           "main": main, **row["terminal"]})
        if stage == "fix" and args.progress:
            require(interrupted_fix(task) is updated, "请核对当前中断的修复批次")
            updated["written"] = fix_progress(flow, task, updated, life["source"](flow.project, args.progress))
        if stage == "develop" and (row["state"] != "failed" or args.progress):
            written = development_progress(flow.project, updated, rd, args.progress)
            if written:
                require(all(written.get(k) == v for k, v in row.get("written", {}).items()),
                        "原开发单已有不同的进展原件")
                updated["written"] = written
    if action == "retry" and out["effect"] == "create":
        updated["progressSource"] = progress
        if "recovery" in updated:
            updated["recoverySource"] = progress
            if "previous" in updated:
                updated["progressSource"] = old["progressSource"]
        if old["state"] == "failed":
            updated["priorAnswerHashes"] = prior_answers
        if old["owner"] != old["main"]:
            updated.update(ownerParent=old.get("ownerParent", old["main"]), ownerRole=old.get("ownerRole"))
    if action == "open" and out["effect"] == "create" and args.owner_role:
        updated["ownerRole"] = args.owner_role
        if parent != main:
            updated["ownerParent"] = parent
    if out["effect"] == "create" and stage in life["SOLUTION"]:
        life["solutions"]()["check_open"](task, updated)
    if out["effect"] == "create" and stage in (*life["PRODUCT"], *life["SOLUTION"], "ui"):
        updated["target"] = life["target_version"](life["owner"](flow.model, task))
    if extra.get("restriction") and out["effect"] == "create":
        updated["restriction"] = extra["restriction"]
    if out["effect"] == "create" and stage == "ui":
        item = life["owner"](flow.model, task)
        require(not any(r is not updated and r["stage"] == "ui" and r["state"] in ("pending", "running", "delivering")
                        for r in life["related_dispatches"](flow.model, item)),
                "同一目标已有设计在途，请先结清原单")
    if out["effect"] == "create" and stage == "develop":
        # An existing writer can still settle an older decision. Every new
        # instruction, including a peer or a retry, needs today's edition.
        require(not rd.get("delivery"), "本轮已交付，请另开新轮")
        life["solutions"]()["check_current"](life["owner"](flow.model, task), rd)
        if "git" in rd.get("split", {}):
            check_assignment(flow, task, rd, updated)
    if out["effect"] == "create" and stage == "fix":
        repair_start(flow, task, rd, args, updated, issuing=True)
    if action == "created" and stage == "fix" and row["state"] == "pending":
        repair_start(flow, task, rd, args, updated, issuing=False)
        batch = updated["batch"]
        if "previous" in row:
            task["batches"][-1].update(resumedBy=updated["id"], executor=updated["executor"])
        else:
            task.setdefault("batches", []).append({**batch, "request": updated["id"], "status": "fixing",
                                                  "startedAt": started_at(updated).isoformat(),
                                                  "executor": updated["executor"]})
            for key in batch["bugs"]:
                life["get"](task["bugs"], key)["status"] = "fixing"
    if action == "receipt" and out["effect"] == "relay":
        updated["pendingReport"] = args.data
        updated["envelopeSha256"] = digest(life["envelope"](updated, args.data))
    if out["effect"] == "relay":
        if action not in ("receipt", "ack"):
            life["verify_receipt"](flow, updated, updated["pendingReport"], previous=updated["receipt"])
        if stage == "fix" and action != "receipt":
            original = report_round(task, updated, request_round(task, updated))
            check_report(flow, updated, updated["pendingReport"], original, task)
        if updated["owner"] != updated["main"] and not updated.get("mainOnly"):
            proof = owner_ack(flow, updated)
            if proof and updated["owner"] not in updated["acks"]:
                data = {"at": datetime.now(timezone.utc).isoformat(), "by": updated["owner"],
                        "sha256": updated["receipt"]["sha256"], "proof": proof, "successor": main}
                out = transition(task["dispatches"], task=task["id"], stage=stage, version=version,
                                 round_no=args.round, request=updated["id"], action="ack", data=data)
                task["dispatches"] = out.pop("records")
                updated = out["request"]
    if out["effect"] == "advance":
        verify_author(flow.model, task, updated)
        verify_owner_ack(flow, updated, historical=stale)
        check_report(flow, updated, updated["pendingReport"], report_round(task, updated, rd), task)
        if (rd is not None or stage in life["SOLUTION"]) and settling(flow, task, args, row):
            updated["held"] = True
        advance(flow, task, updated, rd)
        if stale:
            out["effect"] = "blocked"
    if out["effect"] == "create":
        if stage == "develop" and "part" in updated:
            updated["partBasis"] = development_key(task, rd)
        require(not any(other is not task and other.get("dispatches", {}).get(updated["id"], {}).get("version") == version
                        for other in [*flow.model["tasks"], *flow.model["requirements"]]),
                "此请求号和版本已绑定其他任务，请另选新请求号")
        marker, name = creation_marker(updated)
        out.update(template=life["envelope"](updated, {}), marker=marker, taskName=name,
                   launch=dict(fork_turns="none", argv=["python3", "-B", str(flow.host["ROLE_TOOL"]),
                               "--project", str(flow.project.resolve()), "--request", updated["id"],
                               "--version", updated["version"], updated["role"]]))
        if stage == "fix":
            split = development_origin(task, rd, author=True).get("split", {})
            if "git" in split:
                out["integrationBranch"] = split["git"]["branch"]
        if stage == "requirements":
            item = life["owner"](flow.model, task)
            target = life["current"](item)
            if "delta" in target:
                grant = life["intents"]()["recorded"](flow.model, task, task["intent"])
                old, _ = life["intents"]()["delta_basis"](task, grant)
                out.update(delta=target["delta"], previousPlan=old["plan"], previousExpectations=old.get("expectations", {}),
                           proposed=life["delta_scope"](task, grant))
                if old.get("delivery"):
                    keep = grant["terms"]["delta"]["retained"]
                    out.update(previousDelivery=old["delivery"], retainedCases=life["intents"]()["retained_cases"](old, grant["terms"]),
                               reviewRules=[rule for rule in target["acceptance"] if rule not in keep])
            try:
                partial = life["ui_review"](flow.model, item, life["current"](item), flow=flow)
                if ("intent" not in task and "goal" not in partial or
                        task.get("intent") in partial.get("goal", {}).get("intents", [])):
                    out["uiReview"] = partial
            except (ValueError, OSError):
                pass  # Full review remains available if the prior evidence cannot be authenticated.
        if "intent" in task:
            out["intent"] = {"id": task["intent"], "original": task["detail"],
                             **life["get"](flow.model["receipts"], task["intent"])["result"]["terms"]}
        if rd and "expectations" in rd:
            out["expectations"] = rd["expectations"]
            if rd.get("inputs"):
                out["inputs"] = rd["inputs"]
            out.update(planning=life["planning_stages"](rd), verification=check_order(rd))
            if "steps" in rd:
                out["steps"] = rd["steps"]
            if life["uses_criteria"](rd):
                out["criteria"] = rd["cases"]["cases"]
            if stage in ("integration", "post"):
                out["integrationCases"] = sorted(integration_pairs(rd, applicable(rd)))
        if stage == "architecture-review":
            out["solution"] = life["solutions"]()["author_for"](task, args.round)["report"]
        if rd and "solution" in rd:
            selected = life["solutions"]()["pinned"](life["owner"](flow.model, task), rd)
            report = selected["reviews"][0]["report"]
            out["solution"] = {"revision": selected["revision"], **{k: report[k] for k in
                               ("source", "sha256", "choice", "assumptions", "reconsider")}}
        if stage in ("plan", "design") and rd.get("tdd"):
            out["tdd"] = True
        if stage in ("cases", "develop", "fix", "pre", "post") and rd.get("tdd"):
            out["tdd"] = dispatched_tdd(rd, updated)
            if stage in ("develop", "fix"):
                out["template"]["report"]["tdd"] = out["tdd"]
        if stage in ("pre", "post") and rd.get("proofVersion") == 2:
            out["template"]["report"]["risks"] = []
            out["packet"] = execution_packet(task, rd, updated)
        if stage == "test" and pending_risks(rd):
            out["blindTemplate"] = blind_envelope(updated, {"observationFiles": []})
            if "intent" in out:
                out["intent"].pop("delta", None)
            out.pop("steps", None)
        if stage in ("test", "integration"):
            out.update(candidateKey=candidate_key(task, rd))
            if rd.get("proofVersion") == 2:
                out["packet"] = execution_packet(task, rd, updated)
            if stage == "test" and rd.get("exploration"):
                out["exploration"] = True
            if rd.get("linkedOperations"):
                out["linkedOperations"] = True
    if out["effect"] == "relay":
        out.update(ack=life["canonical"]({"request": updated["id"], "received": updated["receipt"]["sha256"]}))
    if stage == "develop" and updated.get("part"):
        rd = request_round(task, updated)
        out["split"] = rd["split"]
        if out["effect"] == "create" and "git" in rd["split"]:
            out["launch"]["worktree"] = life["get"](rd["split"]["parts"], updated["part"])["worktree"]
        if out["effect"] == "advance":
            out["effect"] = "collected"
        if (action in ("inspect", "ack") and updated["state"] == "done" and not rd.get("candidate")
                and "plan" in rd and "cases" in rd):
            if "git" in rd["split"]:
                rows = [updated] if action == "ack" else split_requests(task, rd).values()
                merge = next_merge(flow, task, rd, rows)
                if merge:
                    out["merge"] = merge
                    return out
            delivery = split_delivery(task, rd, project=flow.project)
            if delivery:
                out["summary"] = delivery[1]
    return out

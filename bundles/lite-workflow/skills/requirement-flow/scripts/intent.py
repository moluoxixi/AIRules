"""A user's bounded task decision, separate from the reviews of later engineering work."""
from pathlib import Path
from runpy import run_path


life = run_path(str(Path(__file__).with_name("lifecycle.py")))
require, get, digest = (life[k] for k in ("require", "get", "digest"))
STOPS = {"plan": "仅做方案", "delivery": "开发至交付"}
LABELS = {"goal": "目标是", "scope": "涉及", "environment": "使用环境为", "constraints": "须遵守",
          "proposals": "AI 建议", "acceptance": "验收时检查", "counterexamples": "还要验证", "review": "另请你审核"}
LEGACY_IMPACTS = {"query": "仅单端只读，沿用权限与接口。独审核实后按正反例独立实测，省去用例设计、用例审核和首次代码前审。",
           "local": "单端局部改动，不涉及业务写入、权限、状态、并发或事务变化。独审核实后省去单独的用例审核，保留用例设计、代码前审和独立实测。",
           "full": "保留单独实施方案、用例设计、用例审核、代码审核和独立实测。"}
LEGACY_DIRECT = {"query": "单端只读，权限、状态、调用行为和接口不变。直接按以上正反例实施，不另写产品和用例或做首版代码审核。负责人自测后另请独立测试。",
          "local": "单端局部修正，沿用权限和接口，无业务写入、状态、并发或事务变化。直接按以上正反例实施，不另写产品和用例。负责人自测后另请代码审核和独立测试。"}
IMPACTS = {**LEGACY_IMPACTS, "query": "单端只读。独立需求审核确认后，仍须核对实际改动才能免首次代码前审，保留独立实测。"}
DIRECT = {**LEGACY_DIRECT, "query": "按本人确认的单端只读正反例实施。保留独立代码前审和独立实测。"}
REVIEWS = {"solution": "技术方案", "cases": "测试用例", "start": "开工"}
LIST_NAMES = {"scope": "涉及端", "constraints": "限制", "proposals": "AI 建议",
              "acceptance": "验收条件", "counterexamples": "反例", "review": "额外人审"}


def validate(terms):
    life["fields"](terms, ("goal", "scope", "acceptance", "counterexamples", "environment", "constraints", "stop"),
                   ("proposals", "review", "acceptanceScope", "impact", "expectations", "delta"))
    life["text_fields"](terms, "goal", "environment", "stop")
    require(terms["stop"] in STOPS, "请明确仅做方案 plan 或开发至交付 delivery")
    life["words"](terms["scope"], "授权范围")
    life["words"](terms["acceptance"], "验收条件")
    for k in ("counterexamples", "constraints", "proposals", "review"):
        life["string_list"](terms.get(k, []))
    if "delta" in terms:
        delta = terms["delta"]
        life["fields"](delta, ("decisions", "invalidated", "retained", "risks"), ("steps", "files", "inputs", "rollback"))
        life["words"](delta["decisions"], "变更决定")
        for key in ("invalidated", "risks", "files", "inputs"):
            life["string_list"](delta.get(key, []))
        for key in ("steps", "rollback"):
            if key in delta:
                life["string"](delta[key])
        require(isinstance(delta["retained"], dict) and terms["counterexamples"] and not terms.get("review")
                and terms["stop"] == "delivery" and terms.get("impact") != "full",
                "差异复核须给出保留依据、交付授权和正反例，不能绕过指定审核")
        life["text_fields"](delta["retained"], *delta["retained"])
        require(all(value.isprintable() for value in (*delta["decisions"], *delta["risks"],
                    *delta["invalidated"], *delta["retained"].values())), "差异条款不能夹带控制字符")
    if "impact" in terms:
        require(terms["impact"] in tuple(IMPACTS), "请核对任务影响")
        if terms["impact"] != "full":
            require(len(terms["scope"]) == 1 and terms["counterexamples"] and terms["stop"] == "delivery"
                    and not terms.get("review"), "精简须明确单端、反例和交付授权，保留指定审核")
    values = [terms["goal"], terms["environment"]]
    values.extend(v for k in LABELS if isinstance(terms.get(k), list) for v in terms[k])
    require(all(v.isprintable() for v in values), "确认条款须逐条填写，不能夹带换行或控制字符")
    require(set(terms.get("review", [])) <= REVIEWS.keys(), "额外审核须明确对象")
    results = life["words"](terms["acceptance"] + terms["counterexamples"], "正反例")
    if "expectations" in terms:
        require((terms.get("impact") in DIRECT or terms["stop"] == "plan" and terms["counterexamples"])
                and not terms.get("acceptanceScope") and not terms.get("proposals"),
                "直接引用原话仅限单端、无待决建议且正反例明确的查询或局部修正")
        expected = terms["expectations"]
        life["fields"](expected, results, ())
        life["text_fields"](expected, *results)
        for value in expected.values():
            require(value.isprintable(), "业务预期不能夹带换行或控制字符")
            life["dispatcher"]()["assertions"]["stated"](value)
    life["acceptance_scopes"]({**terms, "acceptance": results})
    return results


def binding(task, data):
    n = data["context"]
    require(life["natural"](n, "确认上下文") <= len(task["contexts"]), "确认上下文不存在")
    ctx = task["contexts"][n - 1] if n else {}
    original = {k: task[k] for k in ("title", "detail", "source", "sourceBinding")}
    return {**data, "original": original, "references": {k: v for k, v in ctx.items() if k != "recordedAt"}}


def question(model, data, refs):
    previous = get(model["receipts"], data["previous"])["result"] if data.get("previous") else {}
    old, terms = previous.get("terms", {}), data["terms"]
    lines = ["仅确认以下变化，其余沿用原决定。"] if old else []
    for key, label in LABELS.items():
        value, before = terms.get(key, []), old.get(key, [])
        if key in ("acceptance", "counterexamples"):
            def examples(source):
                expected = source.get("expectations", {})
                return [rule + (" → " + expected[rule] if rule in expected else "") for rule in source.get(key, [])]
            value, before = examples(terms), examples(old)
        if value == before:
            continue
        if key == "review":
            value = [REVIEWS[k] for k in value]
            before = [REVIEWS[k] for k in before]
        if old and key in LIST_NAMES and set(before) != set(value):
            for change, source, other in (("取消", before, value), ("新增", value, before)):
                changed = [v for v in source if v not in other]
                if changed:
                    lines.append(change + LIST_NAMES[key] + "「" + "」「".join(changed) + "」。")
            continue
        if key == "goal" and not old:
            label = "我理解你的目标是"
        lines.append(label + (value if isinstance(value, str) else "、".join(value)) + "。")
    if terms.get("impact") != old.get("impact") or ("expectations" in terms) != ("expectations" in old):
        choices = DIRECT if "expectations" in terms else IMPACTS
        if "protocol" not in data:
            choices = LEGACY_DIRECT if "expectations" in terms else LEGACY_IMPACTS
        lines.append(choices.get(terms.get("impact"), "按常规工程审核执行。"))
    if data["association"] != previous.get("association") or data["context"] != previous.get("context"):
        lines.append("建议归属为" + data["association"] + "。")
        if refs.get("baseline"):
            lines.append("基线为" + "、".join(refs["baseline"]) + "。")
        if refs.get("features"):
            lines.append("关联功能为" + "、".join(f'{f["id"]}@{f["revision"]}' for f in refs["features"]) + "。")
    if terms.get("acceptanceScope", {}) != old.get("acceptanceScope", {}):
        mapping = terms.get("acceptanceScope", {})
        lines.append("分端验收按" + ("、".join(f'{k}（{"、".join(mapping[k])}）' for k in sorted(mapping))
                                    or "全部端"))
    if "delta" in terms:
        delta = terms["delta"]
        lines.append("变更决定为" + "、".join(delta["decisions"]) + "。")
        for key, label in (("invalidated", "失效样例"), ("retained", "保留样例"), ("risks", "新增风险")):
            if delta[key]:
                lines.append(label + "为" + "、".join(delta[key]) + "。")
    if terms["stop"] != old.get("stop"):
        plan = "只登记、准备方案和用例，停在开发前。" if "protocol" not in data else "只交付方案、正反例、只读依赖和回退方式，停在开发前。"
        lines.append(plan if terms["stop"] == "plan" else "登记后开发、测试并修复范围内问题，交付即停。")
    lines.append("不归档、不上线。你确认以上理解并同意按此执行吗？")
    return "\n".join(lines)


def decide(flow, task, data, *, previous=None, archived=False, renew=None):
    terms = data["terms"]
    validate(terms)
    if "expectations" in terms:
        require(not data.get("requirement") and not data.get("previous"),
                "关联产品或实质变更须独立复核，请将预期交需求审核员，不沿用直接确认")
    if "delta" in terms:
        delta_basis(task, data)
    bound = binding(task, data)
    # A delta can only carry forward terms from an authentic earlier decision.
    if not archived:
        prior = data.get("previous")
        while prior and ("prior", prior) not in flow.checked:
            earlier = recorded(flow.model, task, prior)
            decide(flow, task, earlier, previous=prior, archived=True)
            flow.checked.add(("prior", prior))
            prior = earlier["previous"]
    title = question(flow.model, data, bound["references"])
    scope = "、".join(map(life["display"], terms["scope"]))
    hint = f'{STOPS[terms["stop"]]} {life["display"](terms["environment"])} {scope} {data["association"]}'
    require(len(hint) <= 290, "确认范围过长，请精简端名或归属标识")
    if renew:
        title = (f'仅核对续接权限。{task["title"]} 的目标、验收和限制不变。'
                 f'允许本会话在{terms["environment"]}继续{"、".join(terms["scope"])}的工作，'
                 f'{STOPS[terms["stop"]]}，不归档、不上线。确认继续吗？')
        data = {"intent": renew, "base": data["base"]}
        bound = data
    receipt = flow.decision("renew" if renew else "intent", task, str(data["base"]), 0, bound, hint, data, previous,
                            archived=archived, question=title)
    return receipt, title


def recorded(model, task, rid):
    receipt = get(model["receipts"], rid)
    data = receipt["result"]
    life["fields"](data, ("terms", "association", "context", "requirement", "base", "previous"), ("protocol", "planKey"))
    require(data.get("protocol", 32) == 32 and ("planKey" in data) == ("delta" in data["terms"]), "需求授权协议或方案摘要不符")
    life["natural"](data["base"], "归属版本")
    life["text_fields"](data, "association")
    validate(data["terms"])
    key = life["decision_key"]("intent", task["id"], str(data["base"]), 0, binding(task, data))
    require(receipt["action"] == "intent" and receipt["object"] == task["id"] and receipt["round"] == 0
            and receipt["version"] == str(data["base"]) and rid == "receipt-" + key[:24],
            "需求授权与原任务、范围或版本不符")
    return data


def verify(flow, task, rd=None, *, archived=False):
    rid = rd["intent"] if rd else task["intent"]
    data = recorded(flow.model, task, rid)
    if not archived:
        require(rid == task["intent"] and data["context"] == len(task["contexts"])
                and data["requirement"] == task.get("requirement"), "授权已变化，请复核当前范围")
    key = "intent", rid, archived
    if key not in flow.checked:
        renewal = next((r for r in reversed(flow.model["receipts"]) if r["action"] == "renew"
                        and r["object"] == task["id"] and r["result"].get("intent") == rid), None)
        # A new main thread needs both the old source and its own explicit permission.
        decide(flow, task, data, previous=rid, archived=archived or bool(renewal))
        if renewal:
            decide(flow, task, data, previous=renewal["id"], archived=archived, renew=rid)
        flow.checked.add(key)
    return data["terms"]


def resume(flow, task, data):
    try:
        verify(flow, task)
    except ValueError:
        decide(flow, task, data, previous=task["intent"], archived=True)
        return decide(flow, task, data, renew=task["intent"])
    return get(flow.model["receipts"], task["intent"]), None


def confirmed_target(task, receipt):
    """The original decision is a target, never an invented product review."""
    data = receipt["result"]
    terms = data["terms"]
    require(("expectations" in terms or terms["stop"] == "plan" and terms["counterexamples"])
            and not data["previous"] and not data["requirement"]
            and data["base"] == 0, "仅首次独立任务可直接引用已确认原话")
    return dict(confirmed=receipt["id"], revision=1, base=0, title=task["title"], detail=terms["goal"],
                source=task["source"], sourceBinding=task["sourceBinding"], scope=terms["scope"],
                acceptance=validate(terms), features=[], changes=[], recordedAt=receipt.get("recordedAt"), reviews=[])


def goal_for(model, target, rid, rd=None):
    if "confirmed" in target:
        require(target["confirmed"] == rid, "需求授权有变化，请补正目标并独立复核差异")
        terms = get(model["receipts"], rid)["result"]["terms"]
        if terms["stop"] == "plan":
            return dict(expectations=terms.get("expectations", {}), confirmed=rid)
        if rd is not None:
            require(rd.get("expectations") == terms["expectations"] and rd.get("impact") == terms["impact"],
                    "验收与本人确认的正反例不符")
        return dict(expectations=terms["expectations"], impact=terms["impact"],
                    coverage={rule: rule for rule in target["acceptance"]}, confirmed=rid)
    review = life["latest"](target["reviews"], "requirements")
    require(review, "请独立核对当前产品目标")
    report = review["report"]
    return check_goal(model, report, target, reviewed_id(model, rid, report), rd)


def check_target(terms, target, key):
    scope = set(terms["scope"])
    require(scope <= set(target["scope"]), "目标漏掉已授权端")
    actual = life["task_rules"](target, key, scope)
    expected = {k: set(terms.get("acceptanceScope", {}).get(k, scope)) for k in validate(terms)}
    require({k: v for k, v in actual.items() if v} == expected, "目标验收条件、反例或适用端与本人决定不符")


def delta_basis(task, data):
    old = next((r for r in reversed(task.get("rounds", [])) if r.get("intent") == data["previous"]), None)
    require(old and "plan" in old and not old.get("archive")
            and ((old.get("stop") == "plan" and not old.get("candidate"))
                 or (old.get("stop") == "delivery" and old.get("delivery") and old.get("candidate") and old.get("cases")))
            and not old.get("review") and not old.get("tdd") and not old.get("dependencies")
            and not old.get("solution") and not data["requirement"] and old["object"] == task["id"]
            and old["context"] == data["context"], "差异复核须来自同一独立任务的已交方案或已验交付，不能跳过指定审核或依赖")
    terms = data["terms"]
    delta = terms["delta"]
    invalid, retained = set(delta["invalidated"]), set(delta["retained"])
    require(len(invalid) == len(delta["invalidated"]) and not invalid & retained
            and invalid | retained == set(old["acceptance"]) and retained <= set(validate(terms)),
            "请逐条区分失效样例与保留依据，移除的旧样例不能保留")
    require(old["environment"] == terms["environment"] and old["scope"] == terms["scope"],
            "环境或端变化须重核方案")
    basis = digest([life["scope_key"](task, old), old["plan"], old.get("cases")])
    if old.get("delivery"):
        require(all(set(old.get("acceptanceScope", {}).get(k, old["scope"])) ==
                    set(terms.get("acceptanceScope", {}).get(k, terms["scope"])) for k in retained),
                "适用端变化须列入失效样例")
        basis = digest([basis, old["delivery"]])
    require(data.get("planKey", basis) == basis, "差异复核引用的原方案或样例已变化")
    return old, basis


def delta_target(task, receipt):
    data = receipt["result"]
    old, key = delta_basis(task, data)
    terms = data["terms"]
    original = task["drafts"][old["revision"] - 1]
    require(not original.get("ui") and not original.get("acceptanceTasks") and not original.get("changes"),
            "原型、共享任务或功能变更须另行核对目标")
    target = {k: v for k, v in original.items() if k not in ("confirmed", "acceptanceScope")}
    return dict(target, revision=old["revision"] + 1, detail=terms["goal"], scope=terms["scope"],
                acceptance=validate(terms), recordedAt=receipt.get("recordedAt"), reviews=[], author="main",
                delta=digest([key, receipt["id"], terms["delta"]]),
                **({"acceptanceScope": terms["acceptanceScope"]} if "acceptanceScope" in terms else {}))


def extends_plan(old, data):
    return old["terms"]["stop"] == "plan" and {**data, "protocol": 32} == {
        **old, "protocol": 32, "previous": data["previous"], "terms": {**old["terms"], "stop": "delivery"}}


def plan_grant(model, rid):
    """Only a direct, stop-only extension can keep the planning receipts."""
    data = get(model["receipts"], rid)["result"]
    prior = data["previous"]
    if prior and data["terms"]["stop"] == "delivery":
        old = get(model["receipts"], prior)["result"]
        if extends_plan(old, data):
            return prior


def reviewed_id(model, rid, report):
    reviewed = report.get("goal", {}).get("intents", [])
    if rid not in reviewed:
        prior = plan_grant(model, rid)
        if prior and prior in reviewed:
            return prior
    return rid


def retained_cases(old, terms):
    keep = terms["delta"]["retained"]
    return [case for case in old["cases"]["cases"] if case["rule"] in keep]


def check_goal(model, report, target, rid, rd=None, *, submitting=False):
    goal = report.get("goal")
    require(isinstance(goal, dict) and rid in life["words"](goal.get("intents"), "需求授权"),
            "请独立核对原话、当前需求授权和目标达成情况")
    life["fields"](goal, ("intents", "coverage", "basis", "verdict", "issues"), ("expectations", "impact", "useCriteria", "delta"))
    if "delta" in goal or "delta" in target and life["dual"](report):
        require(target.get("delta") and goal.get("delta") == target["delta"], "请独立核准当前方案差异摘要")
    if "delta" in target:
        receipt = get(model["receipts"], rid)
        task = get(model["tasks"], receipt["object"])
        data = receipt["result"]
        require("planKey" in data and delta_target(task, receipt)["delta"] == target["delta"], "差异稿与授权不符")
        old, _ = delta_basis(task, data)
        if old.get("delivery"):
            # Resolve the signed partial answer for execution without rewriting its original.
            terms = data["terms"]
            prior = get(model["receipts"], data["previous"])["result"]["terms"]
            kept = terms["delta"]["retained"]
            cases = retained_cases(old, terms)
            coverage, expected = goal["coverage"], goal.get("expectations", {})
            require(isinstance(coverage, dict) and isinstance(expected, dict)
                    and all((k in terms["acceptance"]) == (k in prior["acceptance"])
                            and k in old.get("expectations", {})
                            and expected.get(k, old["expectations"][k]) == old["expectations"][k] for k in kept),
                    "保留样例的正反例或预期已变，请列入失效样例")
            goal = dict(goal, retainedCases=cases, coverage={**{c["rule"]: c["steps"] for c in cases}, **coverage})
            if "expectations" in goal or life["dual"](report):
                goal["expectations"] = {**{k: old["expectations"][k] for k in kept}, **expected}
    if "useCriteria" in goal:
        require(goal["useCriteria"] is True and goal.get("expectations") and (goal.get("impact") != "full" or "delta" in target),
                "复用验收条件须逐条核实输入和预期，完整审核须独立设计用例")
    if "impact" in goal:
        require(goal["impact"] in tuple(IMPACTS), "请独立核对任务影响")
    coverage = goal.get("coverage")
    life["fields"](coverage, target["acceptance"], ())
    life["text_fields"](coverage, *target["acceptance"])
    # Pre-0.28 originals carry only a textual review. Never invent missing facts on replay.
    expected = goal.get("expectations", {})
    if "expectations" in goal or (submitting and life["dual"](report)):
        require(isinstance(expected, dict) and set(expected) == set(target["acceptance"]),
                "请需求审核员从原话独立给出每条验收条件及反例的业务预期 expectations")
        life["text_fields"](expected, *target["acceptance"])
        for value in expected.values():
            life["dispatcher"]()["assertions"]["stated"](value)
    if rd is not None:
        if rd.get("impact") in ("query", "local"):
            require(goal.get("impact") == rd["impact"] and expected, "本轮影响或预期未经需求独审核实")
        require(rd.get("expectations", {}) == {r: expected[r] for r in rd["acceptance"] if r in expected},
                "需求审核的业务预期已变化，请重新核对本轮用例")
    return goal


def reviewed_tasks(model, item, target, report):
    for rid in life["words"](report["goal"].get("intents"), "需求授权"):
        check_goal(model, report, target, rid)
        task = get(model["tasks"], get(model["receipts"], rid)["object"])
        data = recorded(model, task, rid)
        require((data["requirement"] or task["id"]) == item["id"] and data["base"] == target["base"],
                "目标审核引用了其他需求或版本的授权")
        yield task, rid


def check_round(data, target, rd, key):
    terms = data["terms"]
    check_target(terms, target, key)
    if "expectations" in terms and "expectations" in rd:
        require(rd["expectations"] == terms["expectations"], "业务预期与本人决定不符")
    if "delta" in terms and "delta" in rd:
        require(rd["delta"] == target.get("delta"), "差异复核不属于当前授权")
    if rd.get("impact") != terms.get("impact"):
        require("impact" not in rd and terms.get("impact") in ("query", "local"), "工程范围超出本人确认的任务影响")
    if rd.get("impact") in ("query", "local"):
        require(len(target["scope"]) == 1 and not target.get("ui") and not target.get("acceptanceTasks"),
                "共享条款、原型或多端目标须保留完整审核")
    require(data["context"] == rd["context"] and data["base"] == target["base"]
            and rd.get("acceptanceScope", target.get("acceptanceScope", {})) == target.get("acceptanceScope", {})
            and set(rd["scope"]) == set(terms["scope"]) and rd["environment"] == terms["environment"]
            and set(rd["acceptance"]) == set(validate(terms))
            and rd.get("review") == terms.get("review", []) and rd.get("stop") == terms["stop"],
            "本轮端、环境、验收或授权范围有变化，请只确认差异")

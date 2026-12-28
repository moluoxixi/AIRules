"""A user's bounded task decision, separate from the reviews of later engineering work."""
from pathlib import Path
from runpy import run_path


life = run_path(str(Path(__file__).with_name("lifecycle.py")))
require, get, digest = (life[k] for k in ("require", "get", "digest"))
STOPS = {"plan": "仅做方案", "delivery": "开发至交付"}
LABELS = {"goal": "目标是", "scope": "涉及", "environment": "使用环境为", "constraints": "须遵守",
          "proposals": "AI 建议", "acceptance": "验收时检查", "counterexamples": "还要验证", "review": "另请你审核"}
REVIEWS = {"solution": "技术方案", "cases": "测试用例", "start": "开工"}
LIST_NAMES = {"scope": "涉及端", "constraints": "限制", "proposals": "AI 建议",
              "acceptance": "验收条件", "counterexamples": "反例", "review": "额外人审"}


def validate(terms):
    life["fields"](terms, ("goal", "scope", "acceptance", "counterexamples", "environment", "constraints", "stop"),
                   ("proposals", "review", "acceptanceScope"))
    life["text_fields"](terms, "goal", "environment", "stop")
    require(terms["stop"] in STOPS, "请明确仅做方案 plan 或开发至交付 delivery")
    life["words"](terms["scope"], "授权范围")
    life["words"](terms["acceptance"], "验收条件")
    for k in ("counterexamples", "constraints", "proposals", "review"):
        life["string_list"](terms.get(k, []))
    values = [terms["goal"], terms["environment"]]
    values.extend(v for k in LABELS if isinstance(terms.get(k), list) for v in terms[k])
    require(all(v.isprintable() for v in values), "确认条款须逐条填写，不能夹带换行或控制字符")
    require(set(terms.get("review", [])) <= REVIEWS.keys(), "额外审核须明确对象")
    results = life["words"](terms["acceptance"] + terms["counterexamples"], "正反例")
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
    if terms["stop"] != old.get("stop"):
        lines.append("只登记、准备方案和用例，停在开发前。" if terms["stop"] == "plan"
                     else "登记后开发、测试并修复范围内问题，交付即停。")
    lines.append("不归档、不上线。你确认以上理解并同意按此执行吗？")
    return "\n".join(lines)


def decide(flow, task, data, *, previous=None, archived=False, renew=None):
    terms = data["terms"]
    validate(terms)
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
    life["fields"](data, ("terms", "association", "context", "requirement", "base", "previous"), ())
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


def check_target(terms, target, key):
    scope = set(terms["scope"])
    require(scope <= set(target["scope"]), "目标漏掉已授权端")
    actual = life["task_rules"](target, key, scope)
    expected = {k: set(terms.get("acceptanceScope", {}).get(k, scope)) for k in validate(terms)}
    require({k: v for k, v in actual.items() if v} == expected, "目标验收条件、反例或适用端与本人决定不符")


def extends_plan(old, data):
    return old["terms"]["stop"] == "plan" and data == {
        **old, "previous": data["previous"], "terms": {**old["terms"], "stop": "delivery"}}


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


def check_goal(report, target, rid, rd=None, *, submitting=False):
    goal = report.get("goal")
    require(isinstance(goal, dict) and rid in life["words"](goal.get("intents"), "需求授权"),
            "请独立核对原话、当前需求授权和目标达成情况")
    life["fields"](goal, ("intents", "coverage", "basis", "verdict", "issues"), ("expectations",))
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
        require(rd.get("expectations", {}) == {r: expected[r] for r in rd["acceptance"] if r in expected},
                "需求审核的业务预期已变化，请重新核对本轮用例")
    return expected


def reviewed_tasks(model, item, target, report):
    for rid in life["words"](report["goal"].get("intents"), "需求授权"):
        check_goal(report, target, rid)
        task = get(model["tasks"], get(model["receipts"], rid)["object"])
        data = recorded(model, task, rid)
        require((data["requirement"] or task["id"]) == item["id"] and data["base"] == target["base"],
                "目标审核引用了其他需求或版本的授权")
        yield task, rid


def check_round(data, target, rd, key):
    terms = data["terms"]
    check_target(terms, target, key)
    require(data["context"] == rd["context"] and data["base"] == target["base"]
            and rd.get("acceptanceScope", target.get("acceptanceScope", {})) == target.get("acceptanceScope", {})
            and set(rd["scope"]) == set(terms["scope"]) and rd["environment"] == terms["environment"]
            and set(rd["acceptance"]) == set(validate(terms))
            and rd.get("review") == terms.get("review", []) and rd.get("stop") == terms["stop"],
            "本轮端、环境、验收或授权范围有变化，请只确认差异")
